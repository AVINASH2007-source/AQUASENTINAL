# VELLAMAI development roadmap

**28 December 2026 · Design review pending · Implementation paused**

This plan starts from the React/Vite and FastAPI/SQLite demo in this workspace. Read the [system architecture](SYSTEM_ARCHITECTURE.md) for the target boundaries and contracts. No phase below is represented as delivered. Approval to begin engineering is separate from permission to use live emergency data or dispatch resources.

## 1. Decisions before work begins

| Decision | Proposed default | Accountable reviewer |
|---|---|---|
| Scope | Chennai synthetic exercise first, one authority, one active team per case, manual escalation for complex incidents | Operations lead |
| Technical direction | Modular FastAPI, PostgreSQL/PostGIS, React PWA, asynchronous LangGraph, Docker | Engineering lead |
| Decision rights | Officer approval online, independent team acknowledgement, human-controlled alert publication | Incident commander |
| Evidence | Tamil and English, local speech recognition, external text processing disabled until approved | Data protection and language reviewers |
| Forecast | Transparent baseline before ML, provisional 250 m grid and 60-minute horizon, unknown when insufficient evidence | Hydrology lead |
| Operations | Confirm staffed queues, coverage, escalation timers, retention, hosting region and recovery budget | Responding authority |

**Gate 0.** Obtain explicit project-owner approval before changing application code, installing dependencies, scaffolding directories, provisioning services or running migrations. Record unresolved operational decisions as pilot blockers. Use synthetic fixtures until separately authorized.

## 2. Delivery sequence

The sequence is dependency-based. Estimate dates after staffing, feed access and pilot obligations are known. Each phase ends with reviewable evidence.

| Phase and dependency | Deliverables | Exit evidence |
|---|---|---|
| 1 · Baseline and contracts, after Gate 0 | Inventory demo behavior, capture synthetic reports, define API and event schemas, state transitions, permissions, threat model and CI checks. | Contract tests cover current three endpoints, malformed coordinates, duplicate submissions and unsupported transitions. Reviewers sign off on migration mapping. |
| 2 · Persistence and security, after 1 | Introduce migrations, PostGIS, identity sessions, authority scoping, audit, idempotency, inbox and outbox. Separate startup from schema management. | Clean install and restore rehearsal, cross-zone denial tests, rollback evidence and zero duplicate cases on lost responses. |
| 3 · Reliable intake, after 2 | Migrate Report.tsx, IndexedDB, service worker, receipt status, Tamil/English UI, media quarantine and manual officer queue. | Offline reload after first visit, concurrent tabs, quota failure, interrupted upload and delayed reconnect all preserve explicit delivery state. Intake survives worker outage. |
| 4 · Human dispatch, after 2 and 3 | Migrate Command.tsx, create rescue views, inventory, manual proposals, transactional approval, acknowledgement, progress, closure, event replay and escalation. | Two officers compete for one team. Exactly one reservation commits. Wrong equipment, unauthorized access and stale versions fail. A missing acknowledgement creates a staffed task. |
| 5 · Geography, after 2, integrated with 4 | Load versioned zones and roads, build MapLibre layers, implement closure validation, facilities, routing and route invalidation. | Boundary points, swapped coordinates, disconnected roads, stale positions and newly closed roads produce expected exclusions. Command still works without map tiles. |
| 6 · Environmental intelligence, after 5 | Integrate approved weather, sensor and imagery adapters, quality rules, versioned features, baseline scoring and uncertainty display. | Reproduce a historical run using only available-at-cutoff data. Missing critical feeds show unknown. Verify provenance, resolution and expiry on every displayed layer. |
| 7 · Assisted coordination, after 3–6 | Add Whisper, constrained extraction, six LangGraph nodes, durable interrupts, reviewed allocation and localized delivery. | Tamil and English reviewers inspect evidence spans, negation and unknown counts. Resume after crashes without duplicate notification or assignment. No autonomous approval path exists. |
| 8 · Release qualification, after 7 | Exercise alert authorization, accessibility, offline field reconciliation, monitoring, infrastructure, failover, security review and runbooks. | Pass the scenario matrix and agreed operational targets. Restore from backup in isolation, demonstrate rollback and obtain named operational sign-off. |
| 9 · Supervised pilot, after separate authorization | Operate in shadow mode alongside existing procedures. Compare recommendations, delays and operator corrections. Expand only by approved zone. | Authority reviews discrepancies, incidents, privacy compliance and support readiness. Suspend on unsafe routing, unauthorized disclosure or lost reports. |

**Optional model track after phase 6.** Gather independent labels, benchmark XGBoost and U-Net against the baseline, evaluate storm and ward holdouts and document performance by area. Require agreed minimum recall, false-alert budget, calibration and data coverage before promotion. A failed model stays offline. Predictive ML is not a prerequisite for a synthetic demonstration.

## 3. Starter migration and rollback

| Current surface | Planned transition | Guardrail |
|---|---|---|
| backend/app/db.py and SQLite | Snapshot only authorized data. Map legacy integer IDs to UUIDs, one report and incident per original case. Preserve source timestamps, client IDs and state history. | Keep demo teams isolated. Compare row counts, links, nulls and assignment conflicts. Quarantine ambiguous records. Never seed production with simulated availability. |
| POST /api/reports | Temporarily adapt old text and paired lat/lon into v1 intake. Maintain received=true only after commit. | Preserve client_id across old and new retries. Namespace legacy IDs consistently. Existing legacy IDs never expose a receipt secret. |
| GET /api/incidents | Move recommendations out of the read path into versioned records. Replace the shared-key screen with scoped staff sessions. | Keep legacy privileged endpoints demo-only. Disable them before any pilot. |
| POST /api/incidents/{incident_id}/decision | Replace approve flag and free-form team_id with a checked candidate, recommendation version and audited decision. | Require fresh staff review of outstanding demo suggestions. Never replay an old approval as a live dispatch. |
| frontend/src/Report.tsx | Import vellamai-queue in one IndexedDB transaction. Preserve client_id, record conversion failures and verify counts before clearing copied items. | Coordinate old tabs and service worker activation. Repeated import is idempotent. Do not silently drop malformed pending reports. |
| frontend/src/Command.tsx and main.tsx | Preserve #command links, adopt typed responses, event cursors, polling fallback and accessible detail views. | Exercise old cached clients against the transition window. Block incompatible privileged writes and require refresh. |
| backend/app/agents.py | Retain heuristic logic as an explicitly labeled comparison baseline. Move extraction and eligibility into isolated, versioned policies. | Verify original Tamil encoding, person counts, negation and missing data with bilingual fixtures. Never use nearest distance alone to dispatch. |

**Cutover procedure.** Rehearse with a copy, reconcile legacy and new IDs, pause legacy writes briefly, import the final delta and switch to one authoritative writer. Keep pending devices able to submit through the compatibility adapter. Monitor discrepancies and key collisions. Retire the adapter only after the agreed offline support window and a recovery path for older clients.

**Rollback procedure.** Disable affected features independently. Return to the previous compatible API image against the expanded database, preserve new receipts and drain queues with compatible consumers. Do not switch to an outdated SQLite snapshot after accepting new reports. If correctness is uncertain, suspend dispatch writes, maintain verified intake where possible and invoke the staffed contingency process.

## 4. Acceptance exercises

| Exercise | Expected result | Evidence owner |
|---|---|---|
| Chennai Tamil audio, four residents including an elderly person, GPS and photo, initially offline | One durable case, evidence-backed facts, visible uncertainty, officer approval, team acknowledgement, completion and redacted citizen status | Product and field leads |
| Network drops after database commit, then two tabs retry | Same receipt under authorized replay, one case and one processing event effect | Backend and QA |
| Model provider fails or report contains malicious instructions | Original report remains visible, no tool privilege escalation, manual task created | AI and security leads |
| Gauge expires and route closes during review | Unknown layer, invalidated candidate, failed stale approval and visible replanning request | Geospatial lead |
| Two concurrent approvals, forged candidate or insufficient equipment | At most one eligible assignment, zero partial reservations and attributable decisions | Dispatch lead |
| Socket disconnect, replay gap and revoked membership | Recovered state without missed updates, fresh snapshot on expired cursor, access denied after revocation | Platform lead |
| Push accepted but team silent | Officer escalation, no false acknowledgement or automatic double dispatch | Duty officer |
| Database outage or regional loss | Unsent state on device, verified restoration, ledger reconciliation and explicit command reopening | Reliability lead |

## 5. Release boundaries

**Demonstration.** Use an isolated environment with clearly labeled simulations, synthetic locations, test recipients and no live dispatch credentials. Show phases 3–7 as one continuous exercise, including a manual fallback.

**Pilot.** Require signed data agreements, approved emergency wording and operating procedures, trained duty coverage, privacy review, retention policy, incident response plan, verified maps and approved languages. Confirm provider rights and actual storage geography. Document who can stop the pilot and how staff return to existing channels.

**Production.** Require load and recovery evidence against the agreed architecture targets, independent security findings resolved or formally accepted, backup restoration and key rotation drills, approved alert and escalation policies, and a monitored staged rollout. Track first review, acknowledgement delay, missed cases, assignment conflicts, stale data exposure and operator overrides. Review every safety incident before expanding coverage.

**Deferred scope.** Multi-team optimization, autonomous water routing, edge inference, additional districts and advanced forecasting require separate evidence and approval. No automatic rescue dispatch is planned.
