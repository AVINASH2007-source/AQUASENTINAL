"""WebSocket streaming and offline batch synchronization endpoints."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import Field

from app.api.contracts import Input
from app.api.security import audit, digest, now, uid, user
from app.realtime.hub import hub

router = APIRouter(tags=["Real-time & offline sync"])


class OfflineReportPayload(Input):
    client_id: str = Field(min_length=8, max_length=64)
    text: str = Field(min_length=1, max_length=2000)
    landmark: str | None = Field(default=None, max_length=200)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    people: int | None = Field(default=None, ge=1, le=100000)
    emergency: bool = False


class OfflineAction(Input):
    client_id: str = Field(min_length=8, max_length=64)
    kind: Literal["submit_report", "team_position"]
    client_timestamp: str
    payload: dict[str, Any]


class OfflineSyncBatch(Input):
    actions: list[OfflineAction] = Field(min_length=1, max_length=50)


def _session_channels(ws: WebSocket) -> tuple[set[str], str | None]:
    channels = {"public"}
    token = ws.cookies.get("vellamai_session")
    if not token:
        return channels, None
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    try:
        with ws.app.state.db.transaction() as q:
            row = q(
                "SELECT a.id,a.role,a.active FROM auth_sessions s "
                "JOIN accounts a ON a.id=s.account_id WHERE s.token_hash=:h",
                h=token_hash,
            ).fetchone()
    except Exception:  # noqa: BLE001
        return channels, None
    if not row or not row["active"]:
        return channels, None
    channels.add(f"user:{row['id']}")
    if row["role"] in {"admin", "officer"}:
        channels.add("staff")
    return channels, row["id"]


@router.get("/realtime/status")
def realtime_status() -> dict[str, Any]:
    return hub.status()


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    channels, account_id = _session_channels(ws)
    await hub.connect(ws, channels)
    await ws.send_json(
        {
            "type": "connection.ready",
            "channels": sorted(channels),
            "authenticated": account_id is not None,
            "timestamp": now(),
        }
    )
    try:
        while True:
            raw = await ws.receive_text()
            if raw == "ping":
                await ws.send_json({"type": "pong", "timestamp": now()})
            else:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(msg, dict) and msg.get("type") == "ping":
                    await ws.send_json({"type": "pong", "timestamp": now()})
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(ws)


@router.post("/offline/sync")
def sync_offline_actions(body: OfflineSyncBatch, request: Request) -> dict[str, Any]:
    """Batch-sync queued offline actions with idempotency and conflict detection."""
    account = user(request, False)
    actor_id = account["id"] if account else None
    results: list[dict[str, Any]] = []

    for action in body.actions:
        if action.kind == "submit_report":
            try:
                parsed = OfflineReportPayload(**{**action.payload, "client_id": action.client_id})
            except Exception as exc:  # noqa: BLE001
                results.append({"client_id": action.client_id, "status": "error", "detail": str(exc)})
                continue

            proof = digest(json.dumps(parsed.model_dump(), sort_keys=True))
            with request.app.state.db.transaction() as q:
                zone = None
                if parsed.lat is not None and parsed.lon is not None:
                    zrow = q(
                        "SELECT id FROM risk_zones WHERE south<=:lat AND north>=:lat AND west<=:lon AND east>=:lon LIMIT 2",
                        lat=parsed.lat,
                        lon=parsed.lon,
                    ).fetchall()
                    if len(zrow) == 1:
                        zone = zrow[0]["id"]
                inserted = q(
                    "INSERT INTO cases(id,client_id,payload_hash,reporter_id,zone_id,description,landmark,lat,lon,people,"
                    "emergency,state,created_at) VALUES(:id,:client,:proof,:actor,:zone,:text,:landmark,:lat,:lon,:people,"
                    ":emergency,'received',:at) ON CONFLICT(client_id) DO NOTHING RETURNING id",
                    id=uid(),
                    client=parsed.client_id,
                    proof=proof,
                    actor=actor_id,
                    zone=zone,
                    text=parsed.text,
                    landmark=parsed.landmark,
                    lat=parsed.lat,
                    lon=parsed.lon,
                    people=parsed.people,
                    emergency=int(parsed.emergency),
                    at=now(),
                ).fetchone()
                if not inserted:
                    old = q(
                        "SELECT id,payload_hash,reporter_id,state,description FROM cases WHERE client_id=:id",
                        id=parsed.client_id,
                    ).fetchone()
                    if old and old["payload_hash"] == proof and old["reporter_id"] == actor_id:
                        results.append({"client_id": action.client_id, "status": "already_synced", "case_id": old["id"]})
                    else:
                        results.append(
                            {
                                "client_id": action.client_id,
                                "status": "conflict",
                                "detail": "Submission key already exists with different payload or owner.",
                                "server_state": old["state"] if old else None,
                            }
                        )
                else:
                    audit(q, actor_id, "case.received.offline_sync", inserted["id"])
                    hub.publish_sync(
                        "incident.created",
                        {"case_id": inserted["id"], "emergency": parsed.emergency, "source": "offline_sync"},
                        channel="staff",
                    )
                    results.append({"client_id": action.client_id, "status": "synced", "case_id": inserted["id"]})

        elif action.kind == "team_position":
            if not account or account["role"] not in {"admin", "officer", "responder"}:
                results.append({"client_id": action.client_id, "status": "error", "detail": "Authentication required"})
                continue
            team_id = str(action.payload.get("team_id", ""))
            lat = action.payload.get("lat")
            lon = action.payload.get("lon")
            if not team_id or lat is None or lon is None:
                results.append({"client_id": action.client_id, "status": "error", "detail": "Missing team_id or coordinates"})
                continue
            with request.app.state.db.transaction() as q:
                existing = q(
                    "SELECT recorded_at FROM team_location_times WHERE team_id=:id",
                    id=team_id,
                ).fetchone()
                if existing and existing["recorded_at"] and existing["recorded_at"] >= action.client_timestamp:
                    results.append(
                        {
                            "client_id": action.client_id,
                            "status": "stale_skipped",
                            "detail": "Server already has a newer team position.",
                        }
                    )
                    continue
                if not q(
                    "UPDATE rescue_teams SET lat=:lat,lon=:lon WHERE id=:id AND active=1 RETURNING id",
                    id=team_id,
                    lat=float(lat),
                    lon=float(lon),
                ).fetchone():
                    results.append({"client_id": action.client_id, "status": "error", "detail": "Team not found"})
                    continue
                q(
                    "INSERT INTO team_location_times(team_id,recorded_at) VALUES(:id,:at) "
                    "ON CONFLICT(team_id) DO UPDATE SET recorded_at=excluded.recorded_at",
                    id=team_id,
                    at=action.client_timestamp,
                )
                audit(q, actor_id, "team.position.offline_sync", team_id)
                hub.publish_sync(
                    "team.position_updated",
                    {"team_id": team_id, "lat": float(lat), "lon": float(lon)},
                    channel="staff",
                )
                results.append({"client_id": action.client_id, "status": "synced", "team_id": team_id})
        else:
            raise HTTPException(422, f"Unsupported action kind: {action.kind}")

    return {"results": results, "server_time": now()}
