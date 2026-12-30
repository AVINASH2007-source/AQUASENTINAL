# VELLAMAI — End-to-End Integration & Testing Report

**Date:** 2026-12-28  
**Environment:** Windows 11 · Python `3.14.6` (`backend/.venv`) · Node.js / Vite `6.4.3` · LangGraph `1.3.6` · FastAPI `0.141.1`  
**Database tested:** SQLite demo adapter (`DB_MODE=demo`, isolated temporary DB per test).  

> [!IMPORTANT]
> Only tests that were **actually executed** in this environment are reported as passed. Live PostgreSQL/PostGIS, live external API providers, and real-device mobile/browser automation were **not** run in this pass and are explicitly listed under *Skipped & Remaining Limitations*.

---

## 1. Executive Summary

| Suite / Check | Command | Result |
|---|---|---|
| Python dependency consistency | `backend/.venv/Scripts/python.exe -m pip check` | **PASS** (No broken requirements) |
| Backend unit + integration + E2E + API + ML + Agents + WS + Offline sync | `pytest -v` | **27 passed, 0 failed, 1 skipped** (17.97 s) |
| Frontend AST lint | `npm run lint` | **PASS** |
| Frontend strict TypeScript + Vite production build | `npm run build` | **PASS** (`dist/assets/index-CXp6i8Ns.js`, 115.72 kB gzip) |
| Frontend unit tests | `node --test tests/*.test.mjs` | **2 passed, 0 failed** (257 ms) |
| Live API + Vite + same-origin proxy smoke test | `python scripts/smoke.py` | **PASS** |
| Security assertions & latency benchmark | `scratch/sec_perf_check.py` | **PASS** (`SECURITY_AND_PERF_OK`) |

---

## 2. Backend Test Breakdown (`pytest -v`)

| Category | Test | Status |
|---|---|---|
| **Multi-Agent System (LangGraph)** | `tests/test_agents.py::test_emergency_assessment_agent_bilingual_and_no_guessing` | PASS |
| | `tests/test_agents.py::test_retry_wrapper_recovers_and_records_errors` | PASS |
| | `tests/test_agents.py::test_full_langgraph_workflow_hitl_approve_and_reject` | PASS |
| **Core API & Error Handling** | `tests/test_api.py::test_health` | PASS |
| | `tests/test_api.py::test_duplicate_delivery_and_auth` | PASS |
| | `tests/test_api.py::test_invalid_location_is_redacted` | PASS |
| | `tests/test_api.py::test_transaction_rollback` | PASS |
| | `tests/test_api.py::test_unavailable_database` | PASS |
| | `tests/test_api.py::test_internal_error_redacted` | PASS |
| | `tests/test_api.py::test_invalid_mode_does_not_fall_back` | PASS |
| | `tests/test_api.py::test_approval_requires_a_team` | PASS |
| **End-to-End Emergency Workflow** | `tests/test_emergency_workflow.py::test_complete_citizen_authority_responder_workflow` | PASS |
| **Geospatial Intelligence** | `tests/test_geo.py::test_geospatial_queries` | PASS |
| | `tests/test_geo.py::test_adapter_contracts_and_route_risk` | PASS |
| | `tests/test_geo.py::test_spatial_math` | PASS |
| | `tests/test_geo.py::test_missing_rain_is_unknown` | PASS |
| **ML Flood Prediction Pipeline** | `tests/test_ml_risk.py::test_clean_observations_filters_invalid_and_duplicates` | PASS |
| | `tests/test_ml_risk.py::test_feature_engineering_trends_and_completeness` | PASS |
| | `tests/test_ml_risk.py::test_risk_api_status_metrics_and_what_if` | PASS |
| | `tests/test_ml_risk.py::test_risk_assess_persists_and_attaches_to_zones` | PASS |
| **PostgreSQL / PostGIS** | `tests/test_postgres.py::test_postgis_and_checkpoint_runtime` | **SKIPPED** (no live PostgreSQL configured) |
| **Real-Time & Offline Sync** | `tests/test_realtime_offline.py::test_websocket_channels_heartbeat_and_status` | PASS |
| | `tests/test_realtime_offline.py::test_offline_sync_idempotency_conflict_and_lww_position` | PASS |
| **Auth, Dispatch & Concurrency** | `tests/test_v1.py::test_auth_scope_and_revocation` | PASS |
| | `tests/test_v1.py::test_observations_and_forecasts` | PASS |
| | `tests/test_v1.py::test_transactional_dispatch_and_access` | PASS |
| | `tests/test_v1.py::test_two_officers_cannot_assign_one_team` | PASS |
| | `tests/test_v1.py::test_openapi_describes_cookie_and_header` | PASS |

---

## 3. ML Pipeline Evaluation Summary

Model trained via `python -m ml.training.train_pipeline` using **chronological train/validation/test split** (`synthetic_benchmark`, `is_synthetic=True`, `is_validated=False`):

- **Selected model:** `RandomForestEnsemble` (`vellamai-risk-v1-2026-12-28`)
- **Test Accuracy:** `0.8812`
- **Macro-F1:** `0.8873`
- **Critical Recall:** `0.9558`
- **Brier Score:** `0.1669`
- **Expected Calibration Error (ECE):** `0.0296`

> All predictions are explicitly tagged `is_validated=False` and `data_provenance="synthetic_benchmark"` (or `"user_what_if"` for previews). Full model card: `ml/model_cards/flood_risk_v1.md`.

---

## 4. Security Verification (Executed)

| Check | Result |
|---|---|
| Missing `X-Vellamai-Request: 1` CSRF guard header on `POST /api/v1/reports` | `403 Forbidden` (**PASS**) |
| Unauthenticated `GET` to `/incidents`, `/users`, `/analytics`, `/resources`, `/teams`, `/agents/runs` | `401 Unauthorized` (**PASS**) |
| Unexpected/extra JSON fields rejected (`ConfigDict(extra="forbid")`) | `422 Unprocessable Entity` (**PASS**) |
| Parameterized SQL against SQL injection probe on query params | `200 OK`, no injection (**PASS**) |
| Response headers (`Cache-Control: no-store`, `X-Request-ID`) | Verified (**PASS**) |
| XSS payload `<script>alert(1)</script>` stored as plain text JSON (never rendered as raw HTML server-side) | Verified (**PASS**) |
| OpenAPI schema generation & security annotations | `200 OK` (**PASS**) |

---

## 5. Performance Benchmarks (Executed)

Measured across **30 sequential requests per endpoint** using FastAPI `TestClient` with an isolated SQLite database:

| Endpoint | p50 | p95 | max |
|---|---:|---:|---:|
| `GET /api/health/ready` | 3.5 ms | 13.9 ms | 47.1 ms |
| `GET /api/v1/risk-zones` | 3.4 ms | 4.7 ms | 5.4 ms |
| `GET /api/v1/risk/status` | 2.3 ms | 3.2 ms | 11.8 ms |
| `POST /api/v1/risk/predict` (Random Forest inference) | 3.4 ms | 4.6 ms | 4.9 ms |
| `GET /api/v1/agents/catalog` | 2.4 ms | 3.3 ms | 3.6 ms |

*Note: These are single-process, local loopback timings without network latency or concurrent PostgreSQL load.*

---

## 6. Bugs Found & Fixed During Testing

1. **Deduplication poisoning invalid observations (`ml/features/cleaning.py`)**: Deduplication key was added to `seen` before finite/physical-range validation, causing a `NaN` record to suppress a valid observation at the same timestamp. Fixed by validating value/range before deduplicating.
2. **Test fixture mismatch (`backend/tests/test_ml_risk.py`, `backend/tests/test_agents.py`)**: Updated test helpers to match `Settings(mode="demo", demo_file=...)`, actual auth registration flow, and `/api/v1/reports` response contract.

---

## 7. Skipped Tests & Remaining Limitations

- **PostgreSQL / PostGIS live integration (`test_postgres.py`)**: Skipped because no PostgreSQL/PostGIS server is running in this environment. Migrations `0004_ml_risk.py` and `0005_agents.py` must be verified against a migrated disposable PostGIS instance (`TEST_POSTGRES=1`).
- **Linting/type-checking tools in Python venv**: `ruff` and `mypy` are not installed in `backend/.venv` and were therefore not executed.
- **External geospatial providers**: Live network calls to Open-Meteo, Overpass, and OSRM were not executed; `test_geo.py` tests provider contracts using explicit fixtures.
- **Mobile responsiveness & Service Worker browser automation**: Responsive CSS rules (`990px`, `690px`, `375px`) and `public/sw.js` are built cleanly into `dist/`, but visual layout and real Service Worker Background Sync / Push delivery were not executed inside a real headless/physical browser in this pass.
- **ML data provenance**: Current model artifact is trained on synthetic benchmark data and must be retrained/validated on verified historical gauge & flood-incident records before any real-world operational use.
- **Multi-process WebSocket scaling**: `RealtimeHub` and LangGraph `MemorySaver` (demo mode) are process-local; production multi-worker deployments require Redis pub/sub and PostgreSQL `PostgresSaver` (`app/intelligence/runtime.py`).
