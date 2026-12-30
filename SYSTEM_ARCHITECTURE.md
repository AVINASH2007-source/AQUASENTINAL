# VELLAMAI system architecture

**Proposed design for review • 28 December 2026 • Chennai first**

No deployment or implementation is authorized. The starter remains a simulation. See [Development roadmap](DEVELOPMENT_ROADMAP.md) for migration, acceptance gates and decisions. This design assumes one responding authority per operating area, Tamil and English, intermittent mobile data and a staffed control room. Confirm boundaries, agreements, capacity and operating procedures before a pilot.

## 1. Design boundary

A citizen must be able to record an SOS without waiting for a map, model, account or media upload. A durable receipt means the server stored the report. Only an authorized officer can commit a dispatch. Only the assigned team can acknowledge it. Display these as separate milestones. Keep the manual queue available throughout provider and model outages.

| Observed starter | Proposed transition |
|---|---|
| React 18, TypeScript, Vite, hash navigation, Report.tsx and Command.tsx | Retain the build and existing entry links. Add role-specific routes, rescue view and a progressive web app (PWA). |
| localStorage vellamai-queue, online event and 15-second retries | Transactional IndexedDB queue, migration by client_id, explicit receipt and retry states |
| FastAPI main.py, import-time SQLite initialization, simulated teams | Modular application, migration-managed PostgreSQL/PostGIS, separate worker processes |
| agents.py keyword matching, numeric priority and straight-line team selection | Versioned extraction, evidence review, route feasibility and constrained allocation |
| Shared X-Officer-Key, three-second polling, unversioned endpoints | Named staff sessions, scoped reads, versioned commands, event replay |

Preserve save-before-analysis and atomic team reservation. Fix two specific gaps in the target contract. Coordinates must arrive as a pair, and approval must independently verify capability and availability even if the UI already filtered candidates.

## 2. Components and ownership

Use one modular FastAPI codebase with separate API, jobs, geospatial and inference runtimes. Keep incident, decision and resource writes in one database transaction. Split out independent services only when measured load or isolation requires it.

```mermaid
flowchart TD
  P["Citizen, command and rescue clients"] --> E["TLS gateway"]
  E --> A["FastAPI and session service"]
  E --> W["WebSocket gateway"]
  A --> D["PostgreSQL and PostGIS"]
  A --> S["Private media store"]
  D --> O["Outbox relay"]
  O --> Q["Durable queues"]
  Q --> G["LangGraph workers"]
  Q --> N["Delivery workers"]
  O --> W
  W --> P
  F["Weather, sensors and imagery"] --> I["Ingestion and prediction jobs"]
  I --> D
  I --> S
  G --> T["Speech, evidence, routing and allocation tools"]
  T --> D
  G --> A
  N --> X["Push and SMS providers"]
```

Arrows denote data or command flow. Worker calls back into the same application services using scoped internal identities. No public agent control endpoint. The relay publishes committed changes to durable job queues and a transient fan-out channel. The gateway retrieves missed changes from the durable event log.

| Module | Inputs and collaborators | Durable result and consumers |
|---|---|---|
| Identity and policy | OIDC provider, staff memberships, active jurisdiction | Session and authorization context for HTTP, socket and worker checks |
| Intake and media | Citizen submission, area lookup, quarantine scanner | Original report, provisional incident, receipt and attachment events for triage |
| Incident operations | Reports, corrections, evidence, officer review | Versioned case, linked duplicates and history for command and orchestration |
| Environment | Scheduled provider adapters, sensor messages, raster jobs | Quality-controlled observations, hazard layers and published risk snapshots for maps and tools |
| Geography | Location, road graph, closures, hazard snapshot, team positions | Versioned route candidates and exclusions for allocation and review |
| Intelligence | Case revision and tool outputs | Structured assessments, recommendations or manual review tasks |
| Dispatch | Officer decision, current case, inventory and route | Atomic reservations and assignment for rescue and delivery |
| Field operations | Team position, acknowledgement, progress, road observations | Assignment history, closure review and resource release |
| Communications | Committed assignments, approved alerts, delivery callbacks | Recipient-specific messages, receipts and escalation tasks |
| Audit and analytics | Domain events, actor and correlation IDs | Restricted audit trail and aggregated response-time views |

Modules expose typed services. Only the owning module mutates its records. No model calls, downloads or network sends inside a write transaction. Every command writes its audit entry and outbox records in the same transaction. Consumers deduplicate by consumer and event ID. Use bounded retries, dead-letter queues, monitored replay and periodic reconciliation of stalled reports and reservations.

## 3. Client architecture

- **Citizen** at /report and /receipt. Offer Tamil or English, text, voice, photo, optional GPS with accuracy and landmark entry. Show the evidence the person supplied separately from inferred details. Provide accessible status announcements, a local emergency contact action configured by the authority and clear unsent warnings.
- **Command** at /command, /incidents/:id, /resources, /alerts and /analytics. Use synchronized MapLibre and queue views, keyboard-accessible list alternatives, evidence timestamps, conflicts, alternative teams, route exclusions, recommendation expiry and a confirmation screen. Keep the current selection stable when priorities change. Require a reason for overrides.
- **Rescue** at /rescue and /assignments/:id. Show assigned work, last confirmed state, route age, equipment, acknowledgement, progress and road obstruction reporting. Separate pending field observations from confirmed changes.
- **Shared** React Router with legacy hash redirects, TypeScript strict mode, Tailwind tokens, translated messages, generated OpenAPI client, query cache partitioned by identity and area, local form state and a single sync coordinator. Lazy-load maps and heavy media tools. Invalidate versioned queries on events. Never cache staff responses in shared HTTP caches. Test screen readers, low bandwidth, Tamil fonts and low-memory devices.

## 4. Persistence and relationships

PostgreSQL is authoritative. Use UUID primary keys named id unless a composite key is shown. All operational rows carry authority_id, created_at and mutable aggregates carry version bigint and updated_at. Use timestamptz in UTC, constrained enums, explicit units, composite foreign keys including authority_id and restrictive deletes. Arrows below identify foreign keys. JSONB holds schema-versioned evidence or provider-specific attributes only.

| Tables | Core fields and relationships |
|---|---|
| authorities, zones, cells | authorities(name, timezone), zones(authority_id, parent_id → zones, boundary MultiPolygon), cells(grid_version, cell_key, footprint Polygon), zone_cells(zone_id → zones, cell_id → cells, overlap_fraction) |
| users, memberships, sessions | users(issuer, subject, disabled_at) unique issuer + subject. memberships(user_id → users, zone_id → zones, role, expires_at). sessions(user_id, token_digest, expires_at, revoked_at) |
| reports, receipts, media | reports(client_id unique per submission namespace, payload_hash, original_text_cipher, language, point Point nullable, accuracy_m, landmark_cipher, captured_at, received_at). receipts(report_id → reports unique, secret_digest, expires_at). media(report_id → reports, object_key, sha256, mime, bytes, scan_state) |
| incidents, incident_reports, assessments | incidents(zone_id nullable, location Point, state, priority, review_due_at, revision, merged_into → incidents). incident_reports(incident_id → incidents, report_id → reports, linked_by, ended_at). assessments(incident_id, revision, people nullable, vulnerability, needs, confidence, evidence_refs, policy_version, reviewer_id) |
| sources, observations, layers | sources(provider, station_key, point, freshness_limit). observations(source_id → sources, metric, observed_at, available_at, value, unit, quality, source_revision). layers(kind, footprint, acquired_at, available_at, object_key, checksum, processing_version) |
| models, risk_runs, risk_cells | models(kind, artifact_digest, feature_version, approval_state). risk_runs(model_id → models, as_of, horizon_min, manifest_key, published_at, expires_at). risk_cells(run_id → risk_runs, cell_id → cells, score nullable, band, uncertainty, reasons) primary key run + cell |
| roads, restrictions, facilities | roads(graph_version, edge_key, line LineString, mode). restrictions(road_id → roads, source_report_id nullable, severity, verified_by, valid_from, valid_until). facilities(zone_id, type, point, capacity, available, verified_at) |
| teams, team_members, positions, assets | teams(zone_id, duty_state, capabilities, capacity). team_members(team_id → teams, user_id → users, valid_until). positions(team_id, point, accuracy_m, observed_at). assets(team_id, type, quantity, serviceable, version) |
| routes, recommendations, candidates | routes(incident_id, team_id, run_id, graph_version, restriction_version, path LineString, duration_s, distance_m, expires_at). recommendations(incident_id, revision, workflow_id, status, expires_at). candidates(recommendation_id, team_id, route_id nullable, rank, required_assets, exclusions) |
| decisions, assignments, reservations, field_updates | decisions(recommendation_id, candidate_id nullable, officer_id → users, action, reason, decided_at). assignments(decision_id unique, incident_id, team_id, state, ack_due_at). reservations(assignment_id, asset_id, quantity, released_at). field_updates(assignment_id, actor_id, client_event_id, sequence, state, observed_at, note_cipher) |
| workflows, checkpoints, tasks | workflows(incident_id, revision, graph_version, thread_id unique, state). checkpoints(thread_id, step, encrypted_state_ref). tasks(incident_id, kind, assignee_id, due_at, resolved_at) |
| alerts, subscriptions, deliveries | alerts(zone_id, language_variants, state, approved_by, expires_at). subscriptions(zone_id, channel, destination_cipher, consent_at). deliveries(assignment_id or alert_id or report_id, recipient_ref, channel, provider_id, status, attempts, next_retry_at) |
| idempotency, events, outbox, inbox, audit | idempotency(principal_scope, key, request_hash, response_ref, expiry). events(scope, cursor, aggregate_id, version, type, payload_ref). outbox(event_id, destination, attempts, published_at). inbox(consumer, event_id). audit(actor, action, target, reason, trace_id, change_digest) |

One incident can collect many reports. Enforce one active link per report, preserve prior links on split or merge, and require officer confirmation before merging. Route unlocated reports to a staffed authority-wide queue. Never infer a zone from the phone language. Each revision may have many proposals but only one current proposal. A decision references a candidate belonging to that proposal. Enforce one active assignment per team and per incident with partial unique indexes for the first release. Multi-team rescues require explicitly coordinated manual escalation until a mission model is approved.

Index open incidents by authority, zone, state, priority descending and receipt time, positions by team and time descending, and pending work by due time. Partition observations, positions and event history by time, with partition-compatible uniqueness. Keep deduplication keys in a separate unpartitioned ledger. Enforce nonnegative quantities, valid coordinates, score in [0,1] or null, unique field event IDs and immutable decisions.

## 5. Geospatial processing

1. Validate GeoJSON in EPSG:4326, longitude before latitude. Reject partial pairs, impossible ranges and invalid geometries. Preserve original GPS accuracy and time. A landmark or uncertain geocode needs human confirmation. Use ST_Covers for boundaries and a deterministic ownership rule for shared borders. Flag ambiguous ownership for the central queue.
2. Maintain a versioned Chennai grid in EPSG:32644 for metric overlays. Start with 250 m planning cells and retain the native resolution of every input. Coarse rainfall cannot establish street-level precision. Precompute zone overlaps, terrain slope, drainage proximity and historical inundation. Store source rasters as private cloud-optimized GeoTIFFs with checksums and footprints. Use Rasterio and GeoPandas in batch workers.
3. Apply GiST indexes on geometry and matching geography expressions for radius searches. ST_DWithin on geography screens nearby teams in metres. Intersect restrictions and inundation with road edges for the current graph. Cache by graph, hazard, closure and mode versions. Serve clipped, zoom-limited vector tiles through ST_AsMVT. Public layers contain aggregated approved data only.
4. Generate road alternatives using self-hosted OSRM and versioned OpenStreetMap extracts. Map-match candidate paths to edges. Reject closed or prohibited edges, uncertain matches and expired inputs. Recheck every returned route against current restrictions. If alternatives fail, report no verified road route. Never substitute straight-line travel time. A boat-equipped team still needs a verified launch or transfer point and a separately authorized water plan.
5. A new closure invalidates intersecting proposals and alerts affected active teams and officers for replanning. Do not silently replace instructions. Expired observations become unknown until reassessed. Display observation age, route generation time and known coverage gaps.

## 6. Prediction and evidence pipeline

**Target.** Estimate cell inundation within a proposed next 60 minutes, separately from observed inundation and incident urgency. Confirm horizon, flood definition and independent ground truth with local operators. Run a proposed 15-minute cycle and on material updates. A run is immutable and becomes visible only after completeness and quality checks.

| Stage | Contract and failure behavior |
|---|---|
| Acquire | Record original object, provider, acquisition, publication and ingestion times, checksum and license. Deduplicate station, metric, time and revision. Quarantine incompatible units, invalid ranges and clock anomalies. |
| Normalize | Convert to mm, mm/h and gauge-specific water levels with datum. Align rolling rainfall, level trends, elevation, slope, water proximity, drainage and historical features to grid and cutoff. Include missingness and age. Never use information unavailable at prediction time. |
| Observe | Calibrate and terrain-correct Sentinel-1, compare pre-event imagery, mask permanent water and flag radar uncertainty. Cloud-mask optical imagery. Keep a reviewed change detector as baseline. Evaluate PyTorch U-Net only against independent masks. |
| Score | Start with normalized rainfall, terrain susceptibility, drainage, historical and water evidence using reviewed nonnegative weights summing to one. Version weights and band thresholds. Insufficient required evidence yields unknown. A heuristic score is not a probability. |
| Train | Train XGBoost offline on independently labeled events. Hold out whole storms, later dates and geographic blocks. Exclude post-event evidence and duplicated cases. Calibrate on a separate split. Track dataset manifest, code, feature schema, parameters, metrics and artifact digest. |
| Evaluate | Compare recall at fixed alert budget, missed floods, precision-recall area, calibration, lead time and coverage by ward and storm. Check segmentation IoU and recall separately. Require authority-approved thresholds, shadow comparison and signed promotion. |
| Publish | Atomically publish run, reason codes, uncertainty, missing features, validity window and model version. Emit risk.published. Recompute exposed proposals on material change. Hide expired bands from current views while retaining labeled history. |
| Monitor | Track drift, missing stations, late imagery, inference latency, delayed-label performance and geographic disparities. Freeze promotion on regression. Revert to the approved baseline if inputs suffice, otherwise show unknown. No automatic retraining into production. |

## 7. LangGraph and operational state

Use a durable PostgreSQL checkpointer. One thread per incident revision. State contains authority, incident ID, revision, trace, graph and policy versions, media references, extracted facts with source spans, hazard run, verification conflicts, routes, candidates, errors and decision reference. Store raw media and personal text outside checkpoints. Pin tool schemas per run.

| Node | Reads → writes | Limits |
|---|---|---|
| Emergency Intelligence | Text and scanned audio → local Whisper transcript, Tamil/English structured facts, counts, vulnerability and equipment clues | Gemini receives only permitted redacted text. Validate schema and quoted spans. Preserve negation and unknown values. |
| Flood Intelligence | Confirmed point and time → observed evidence, latest valid cell score, confidence and freshness | Missing coverage never downgrades an SOS. |
| Verification | Facts, nearby reports, sensor and imagery evidence → corroboration, contradictions, possible duplicates | Lack of corroboration never closes a case. Escalate conflicting critical details. |
| Geospatial | Confirmed location, restrictions, team positions and hazard snapshot → feasible alternatives with times and exclusions | Reject stale positions, unverified access and unsupported transport modes. |
| Resource Allocation | Reviewed needs, routes, duty, assets and capacity → ranked feasible candidates and reasons | Deterministic constraints first. Minimize travel time and scarce-equipment use with approved weights. Break ties by stable ID. Never reserve here. |
| Communication | Committed decision or approved alert → localized template and delivery request | Resolve recipients server-side. Only the delivery worker has provider credentials. |

**Execution.** Intake immediately exposes new cases to staff. Fork Emergency and Flood, join at Verification, then apply a versioned urgency policy using explicit danger, vulnerability, number affected and waiting time. Surface critical cues immediately. Keep evidence confidence separate from urgency. Proceed to Geospatial and Resource Allocation when facts suffice. Persist the proposal and interrupt for human review. For no candidate, missing location, timeout or uncertain requirements, create a manual task with reasons. Staff may correct facts or propose a reviewed alternative through the same eligibility checks.

**Resume.** The decision service commits independently of graph availability. A committed decision event resumes the correct thread with a decision ID. On approval enqueue Communication, on rejection return to manual review. A separate reconciliation job recovers missed resumes and missing deliveries. Deduplicate side effects by decision, recipient and channel. Ignore superseded revisions. Cap retries and wall time per node. Treat media, text and retrieved content as untrusted data. Tools have fixed arguments and scoped read access. Model output cannot issue commands, change authorization or select arbitrary URLs.

**State machines**

- Incident moves from received to reviewing to awaiting_approval to assigned to in_progress to resolved to closed. Manual review is reachable from any pre-dispatch state. Corrections invalidate open proposals and restart review. Only an officer closes or merges a case with a reason.
- Assignment moves from issued to acknowledged to en_route to on_scene to completed. Decline, cancellation and acknowledgement timeout escalate to command. Require confirmed stand-down before releasing a possibly deployed team. Completion releases reservations atomically and marks the case resolved. Reassignment requires a new decision.
- Approval locks the incident, proposal, team and asset rows in stable order. Verify jurisdiction, expected version, candidate membership, latest evidence, expiry, restrictions, capability, capacity, shift and free inventory. Compare route snapshot versions under a shared lock on the published area version. Write decision, assignment, reservations, audit and events together. Roll back all on conflict. No override bypasses hard constraints.

## 8. HTTP contracts

Same-origin /api/v1, JSON UTF-8, UUID IDs, UTC RFC 3339 times and GeoJSON Point or null. Publish OpenAPI with typed enums and role-specific response schemas. Lists use opaque cursor and limit (default 50, maximum 200), returning items and next_cursor. Use Idempotency-Key on business mutations and If-Match with the current aggregate version on changes. Session exchanges and provider callbacks use protocol-specific state or event IDs. Successful creation returns 201, reads and updates 200, queued processing 202, logout 204. Return ETag on versioned resources.

| Method and path relative to /api/v1 | Caller and input | Success response |
|---|---|---|
| GET /auth/login, GET /auth/callback | Staff, return path allowlist, authorization code and state | 302 provider redirect then session cookie and local redirect |
| GET /me, POST /auth/logout | Signed-in staff | User, roles, zones and session expiry, or revocation |
| POST /reports | Public, client_id, captured_at, language, text or media intent, point and accuracy_m optional, landmark optional | report_id, received_at, receipt_token, state |
| GET /reports/{id}/status | Matching receipt bearer token | Public milestone, updated_at and approved instructions only |
| POST /reports/{id}/media | Receipt, mime, bytes, sha256 | media_id, short-lived single-object upload URL, expires_at |
| POST /media/{id}/complete | Receipt and checksum after binary PUT | 202 scan state. Failure retains original report. |
| GET /incidents, GET /incidents/{id} | Officer, zone, state, bbox, cursor | Queue summary or case, evidence, revision, tasks, current proposal and candidates |
| PATCH /incidents/{id} | Officer, corrected facts, location or priority and reason | New revision and review state |
| POST /incidents/{id}/actions | Officer, merge, split, reopen or close, related IDs and reason | Updated case IDs and versions |
| POST /incidents/{id}/recommendations | Officer, optional proposed team and rationale | 202 workflow_id for feasibility checks |
| POST /incidents/{id}/decisions | Officer, recommendation_id, approve or reject, candidate_id required for approval, reason | decision_id, state, assignment_id if approved |
| GET /teams, GET /facilities, GET /teams/{id}/assets | Scoped staff, area and capability filters | Availability, capacity, position age and version |
| PATCH /teams/{id}, PATCH /assets/{id}, PATCH /facilities/{id} | Resource manager, duty or inventory changes, reason | Validated resource and version |
| POST /teams/{id}/positions | Team member, point, accuracy_m, observed_at, client_event_id | Accepted timestamp and latest position version |
| GET /assignments, GET /assignments/{id} | Own team or scoped officer | Current jobs or details, approved route and version |
| POST /assignments/{id}/updates | Assigned team, client_event_id, sequence, observed_at, state, note | Confirmed state and version |
| POST /assignments/{id}/cancel | Officer, reason and stand-down evidence | Cancellation or pending confirmation |
| POST /restrictions, PATCH /restrictions/{id} | Team submits edge, observation and validity. Officer verifies or retires. | Restriction ID, state and revision |
| GET /risk, GET /tiles/{layer}/{z}/{x}/{y}.mvt | Area, time and optional run_id. Public approved layers or scoped staff layers | Cell scores and provenance or vector tile |
| POST /alerts, POST /alerts/{id}/approve | Officer drafts zone, translations, expiry. Authorized publisher approves exact revision. | Draft ID or queued delivery ID group |
| POST /subscriptions, DELETE /subscriptions/{id} | Verified destination owner, zone, language, channel and consent or removal proof | Subscription ID or 204 |
| GET /changes, GET /analytics | Staff, scoped cursor or zone and time interval | Ordered authorized changes or aggregate metrics |
| POST /hooks/delivery, POST /hooks/sensors | Authenticated provider event ID, timestamp and delivery state or measurement | 202 accepted or deduplicated |

**Example exchange** (illustrative identifiers and synthetic coordinates)

```json
{
  "client_id": "10889e6e-feca-4a70-8aac-bbf2ea829a47",
  "captured_at": "2026-12-28T04:20:00Z",
  "language": "ta",
  "text": "வீட்டில் நான்கு பேர் உள்ளோம். தண்ணீர் உள்ளே வருகிறது.",
  "point": {"type": "Point", "coordinates": [80.14, 12.95]},
  "accuracy_m": 35
}
```

```json
{
  "report_id": "ce8ec9d4-88a0-4307-91f3-63de8a6fb6ec",
  "received_at": "2026-12-28T04:20:08Z",
  "receipt_token": "<opaque secret>",
  "state": "received"
}
```

Bind anonymous retries to a device-generated high-entropy submission secret sent as the idempotency key over TLS. Store a keyed digest and an encrypted replay response for the retry window. A client_id alone never recovers a receipt. Identical authorized retries return the original result. Changed content with the same key returns 409. Preserve durable report uniqueness beyond key expiry. Require a renewed proof to recover expired access.

Errors use application/problem+json with type, title, status, code, trace_id and optional field errors or current_version. Handle 401 reauthentication, 403 scope denial, 404 hidden or absent object, 409 unavailable resource or illegal transition, 412 stale version, 413 excessive upload, 422 invalid fields, 428 missing precondition, 429 throttling and 503 dependency failure. Honor Retry-After. Never expose raw reports or secrets in errors.

## 9. Identity, privacy and external boundaries

Use an OIDC authorization code flow with PKCE, state and nonce. FastAPI acts as a backend for the browser, retaining provider tokens server-side. Use a rotated Secure, HttpOnly, SameSite cookie, CSRF token and Origin validation on staff writes. Enforce MFA for staff, short idle sessions, revocation on offboarding and reauthentication for privileged changes. Remove shared officer keys from production. Use deny-by-default service policies plus PostgreSQL row-level security with transaction-local authority context and non-owner runtime roles.

| Principal | Allowed scope |
|---|---|
| Citizen | Submit anonymously, access own redacted status and media upload with receipt proof |
| Responder | Own team's active assignments, limited location and contact data, position and field updates |
| Officer | Assigned zones, case review, manual corrections, approval, cancellation and alert drafting |
| Resource manager / publisher | Inventory administration / approved-area publication respectively. Neither grants dispatch rights implicitly. |
| Administrator / auditor | Membership administration via governed identity provider / read-only audit metadata. No implicit case access. |
| Worker | Single workload identity and least-privilege tool, table, queue and object permissions |

Enforce object scope on every request and subscription. Restrict uploads by size, type, signature and duration. Quarantine, scan and strip unnecessary metadata before processing. Encrypt storage and backups, envelope-encrypt sensitive fields, isolate keys, redact logs and restrict exports. Apply adaptive abuse controls with monitored manual fallback. Define retention by record class, legal hold, deletion and backup expiry with the authority before collecting live data. Audit sensitive reads, decisions, exports and privilege changes to a tamper-resistant sink.

| Integration | Proposed adapter and contract | Degradation |
|---|---|---|
| Open-Meteo and approved local weather feeds | Scheduled HTTPS pulls by grid and interval → precipitation, forecast issue and valid times | Mark gaps, use licensed alternate feeds, never silently substitute forecasts for observations |
| Local gauges and authority closures | Authenticated HTTPS events or gateway → station, datum, value, observed time or edge validity | Quarantine invalid signatures or outliers, show last valid age |
| Copernicus Data Space, optional Earth Engine | Search by area and acquisition window, process Sentinel imagery asynchronously | Retain dated observations only. No dependency on imagery for intake. |
| OpenStreetMap and OSRM | Licensed regional extract, self-hosted tiles and route requests using lon,lat waypoints | Show list and manual route review on outage |
| Whisper, Gemini | Local transcription, optional contract-approved redacted extraction with structured response | Local rules and manual review on timeout, unavailable consent or invalid output |
| Identity, web push and approved SMS gateway | Staff sign-in, minimal message with secure deep link, signed delivery callbacks | No shared-key bypass. Escalate unacknowledged work through agreed control-room channels. |

Adapters enforce TLS, egress allowlists, secret rotation, bounded timeouts, quota budgets, jittered backoff and circuit breakers. Retry external sends only with provider idempotency or status reconciliation. Verify callback authenticity, timestamp and replay ID. Confirm provider licenses, attribution, residency, coverage and access before activation. No direct government dispatch connection is assumed.

## 10. Live events and offline behavior

**Transport.** Staff connect to /api/v1/ws over WSS using the authenticated same-origin session and validated Origin. Subscribe with area and last cursor. The server computes authorized topics, checks revocation, limits buffers and closes slow connections. Send heartbeats and reconnect with jitter. Keep writes on HTTP.

**Envelope.** Each notification contains event_id, type, schema_version, aggregate_id, aggregate_version, occurred_at, cursor and trace_id. Use a per-authority serialized relay to assign committed replay order, deduplicate by event_id and ignore older aggregate versions. Emit report.received, media.ready, incident.changed, risk.published, restriction.changed, recommendation.ready, decision.recorded, assignment.issued, assignment.updated, alert.approved and delivery.failed. Clients fetch permitted details rather than broadcasting case text.

**Recovery.** Acquire a snapshot with a consistent watermark, then replay later events through GET /changes?cursor=... and switch to live consumption with overlap deduplication. A 410 expired cursor or scope change requires a fresh snapshot. Fall back to bounded polling during socket failure. A delivered push never counts as team acknowledgement. A watchdog raises overdue tasks to the duty officer.

**Offline protocol**

1. Precache a versioned shell, translations and permitted base tiles after a successful first visit. Show data age. First-ever offline visits cannot depend on cached assets. Keep personalized API responses out of the service worker cache.
2. Write payload, stable ID, submission secret, timestamp, attachment references and retry state in one IndexedDB transaction. Use device-bound encryption where available and minimize local sensitive data. If storage fails, retain form contents and show alternate contact instructions. Never display sent before receipt.
3. Elect one synchronizer across tabs with a renewable lease. Retry on foreground, reconnect, explicit action and supported background sync. Send the report first, then attachments. Persist receipt before removing pending data. Resume interrupted uploads with fresh signed URLs. Show incomplete evidence independently.
4. Retry network failures, 429 and transient 5xx with capped exponential backoff and jitter. Preserve original keys after uncertain outcomes. Park validation failures for correction. Refresh on 409 or 412 and require reconciliation. Preserve rejected observations as history without moving an assignment backwards.
5. Allow scoped field notes offline only on enrolled devices with bounded local retention. Require current online confirmation for dispatch, cancellation, acknowledgement, closure and alert approval. Lock pending staff records to the original identity across sign-out. Purge expired caches and acknowledged sensitive content according to policy. Never silently discard unsynchronized work.

## 11. End-to-end Chennai exercise

A resident records a Tamil voice report about four people, including an elderly person, while disconnected. The device shows pending. On reconnect, intake commits a provisional case before audio processing. The officer can already see the report. Scanned audio triggers a new assessment revision. Transcription and flood evidence meet at verification. The officer checks the count and vulnerability against the recording. Geography excludes a closed road. Allocation proposes an equipped, available team only if access is supported. Approval commits a reservation and creates an issued assignment. The team acknowledges, reports progress and completes the job. Command verifies closure. The citizen receives only approved milestones.

Repeat with a lost receipt, unavailable transcription, missing coordinates, stale hazard data, simultaneous approvals and a team that never acknowledges. Expected outcomes are respectively one report, manual review, location review, unknown risk, one winning reservation and escalation without blind redispatch.

## 12. Deployment and operations

- **Environments.** Local Docker Compose with synthetic fixtures, isolated staging for load and recovery drills, and a separate production account in an authority-approved region. No production data in development. Use infrastructure as code, private subnets, workload identities, managed keys and separate secret stores.
- **Runtime.** CDN for static assets, TLS gateway with request limits, multi-zone managed container service with replicated API and socket tasks, durable managed queues with dead-letter destinations, Redis for ephemeral fan-out, scheduled ingestion, isolated CPU/GPU inference pools and memory-sized OSRM replicas. Scale API on latency and workers on oldest job age. Reserve capacity for intake and manual operations ahead of imagery processing.
- **State.** Managed multi-zone PostgreSQL/PostGIS with connection pooling, point-in-time recovery and encrypted backups. Private versioned object storage with lifecycle rules. Use the primary for decisions and current case reads. Replicas serve lag-tolerant analytics. On database outage refuse receipts and retain local pending reports. Fence the old writer before failover.
- **Release.** CI performs lint, type, unit, integration, authorization, contract, accessibility, dependency and container checks. Sign immutable images, use expand/backfill/contract migrations, stage a canary and roll back on regression. Pin model, graph and map versions independently. Drain old workflows or maintain compatible readers. Keep schema rollback compatible with queued clients.
- **Observability.** Trace receipt through workflow, approval and acknowledgement. Monitor intake latency and errors, oldest unreviewed case, sync conflicts, provider freshness, queue lag, allocation conflicts, route invalidations and unacknowledged jobs. Page an assigned duty owner with manual operating procedures. Keep personal content out of metrics and traces.
- **Provisional objectives.** At a synthetic 50 reports/s and 1,000 connected staff clients, target p95 metadata receipt under 2 s and p95 committed change visibility under 5 s. Target 99.95% monthly intake availability, regional recovery within 60 minutes and at most 5 minutes regional data loss. These are proposed test targets, not guarantees. Validate against authority demand. Drill restore, reconcile receipts and field records, rebuild caches and replay outbox before reopening dispatch.

## 13. Proposed repository layout

Keep the existing frontend and backend roots. Paths below describe future responsibilities only.

```text
VELLAMAI/
  README.md
  SYSTEM_ARCHITECTURE.md
  DEVELOPMENT_ROADMAP.md
  frontend/
    src/
      main.tsx
      app/                 router, providers, session and role guards
      features/            report, receipt, command, incidents, rescue, resources, alerts
      shared/              generated API types, UI, maps, i18n, accessibility
      offline/             database, migrations, queue, leases and conflicts
      realtime/            socket, cursors and query invalidation
      service-worker/      shell and tile caching
    tests/                 component, browser, offline and accessibility suites
  backend/
    app/
      main.py
      api/v1/              HTTP, WebSocket and callback adapters
      core/                configuration, identity, policy, telemetry and errors
      modules/             intake, incidents, dispatch, resources, field, alerts, audit
      geo/                 grid, layers, spatial queries, routing and tiles
      intelligence/        graph, state, nodes, policies, tools and checkpoints
      integrations/        weather, imagery, sensors, speech, LLM and messaging
      persistence/         database sessions, repositories, outbox and inbox
      workers/             consumers, relay, schedules and reconciliation
    migrations/            Alembic revisions and spatial indexes
    tests/                 unit, PostGIS integration, contracts and concurrency
  ml/                      features, training, evaluation, manifests and model cards
  contracts/               OpenAPI, event schemas and compatible examples
  infra/                   local Compose, environments, networking and monitoring
  tests/                   synthetic Chennai scenarios, load and recovery
  docs/                    decisions, threat model, data policy and runbooks
```

Each business module separates transport schemas, application commands, domain rules and repositories. Move db.py responsibilities into persistence and migrations, agents.py rules into tested policies, and Report.tsx and Command.tsx into their respective features incrementally.

### Design references

- [Original VELLAMAI project brief](https://chatgpt.com/library?file_id=libfile_fde3_f-f1597ce0091c819182df081acc2ebda8_e683cbea538481918416eb2a505e33da&account_id=personal) and local starter reviewed on 28 December 2026.
- [LangGraph interrupts and resumption](https://docs.langchain.com/oss/python/langgraph/interrupts)
- [PostGIS ST_DWithin distance semantics](https://postgis.net/docs/ST_DWithin.html)
- [RFC 9700 OAuth security best practices](https://www.rfc-editor.org/rfc/rfc9700.html)
