<div align="center">

<img src="https://img.shields.io/badge/AQUASENTINAL-AI%20Flood%20Intelligence-0B5FFF?style=for-the-badge&logo=probot&logoColor=white" alt="AQUASENTINAL"/>

# 🌊 AQUASENTINAL

### *Agentic AI for Hyperlocal Flood Prediction, Disaster Intelligence & Autonomous Relief Coordination*

[![Python](https://img.shields.io/badge/Python-3.12--3.14-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.3.6-1C3C3C?style=flat-square&logo=chainlink&logoColor=white)](https://www.langchain.com/langgraph)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Leaflet](https://img.shields.io/badge/Leaflet-1.9-199900?style=flat-square&logo=leaflet&logoColor=white)](https://leafletjs.com/)
[![Tests](https://img.shields.io/badge/Pytest-27%20passed%20%7C%201%20skipped-2EA44F?style=flat-square&logo=pytest&logoColor=white)](TESTING_REPORT.md)
[![Offline First](https://img.shields.io/badge/Offline--First-IndexedDB%20%2B%20SW-F97316?style=flat-square)](#-offline-first--real-time-resilience)

**Don't just show where the water is.**  
*Understand what is happening, verify the evidence, route around danger, match the right rescue team, and keep a human in command.*

[Quick Start](#-quick-start) · [Architecture](#-system-architecture) · [7 AI Agents](#-the-7-specialized-ai-agents) · [ML Pipeline](#-ml-flood-risk-engine) · [Demo Flow](#-demo-accounts--chennai-exercise) · [Testing Report](TESTING_REPORT.md)

</div>

---

> [!IMPORTANT]
> **Safety & Provenance Commitment:** AQUASENTINAL is an operational prototype designed around **human-in-the-loop oversight**. It never auto-dispatches rescue teams or public evacuation warnings without authorized officer approval. Simulated exercise data and synthetic-trained ML artifacts are **always explicitly labelled** and never represented as verified real-world forecasts.

---

## 🎯 Why AQUASENTINAL?

During severe urban floods, the bottleneck is rarely a lack of weather apps—it is **fragmented coordination**:

| Conventional Approach | Limitation | **How AQUASENTINAL Solves It** |
|---|---|---|
| Weather apps | Show rainfall, not who needs rescue | Connects live **Open-Meteo** forecasts directly to risk zones & response |
| Static flood maps | Do not ingest individual SOS requests | Maps **English & Tamil** citizen SOS reports with GPS onto live zones |
| Manual helplines | Hard to triage hundreds of incidents | **7 cooperating LangGraph agents** verify, score, and prioritize |
| Shortest-path routing | May send teams through flooded corridors | Screens routes against **High / Critical** ML risk zones |
| Cloud-only apps | Fail when cell towers go down | **Offline-first IndexedDB + Service Worker** queues reports until reconnect |
| Unguided AI chatbots | Risk hallucination on life-safety tasks | **Deterministic optimizers + strict HITL approval** checkpoints |

---

## 🏗️ System Architecture

```mermaid
flowchart TB
    subgraph UI["Dual-Portal React + TypeScript Frontend"]
        LP["Landing Page (Scroll Animations)"]
        CP["Citizen Portal (#citizen · #report)"]
        AP["Disaster Intelligence Portal (#command · #prediction · #map · #rescue)"]
    end

    subgraph RT["Real-Time & Offline Layer"]
        SW["Service Worker + Push"]
        IDB["IndexedDB Queue & Snapshots"]
        WS["WebSocket Hub (/api/v1/ws)"]
    end

    subgraph API["FastAPI Backend (/api/v1)"]
        AUTH["Portal-Scoped Auth & RBAC"]
        OPS["Incidents · Teams · Resources · Dispatch"]
        GEO["Geospatial API (OSM · Open-Meteo · OSRM)"]
        RISK["ML Risk Engine & Live Forecast Sync"]
    end

    subgraph LG["7-Agent LangGraph Orchestrator"]
        A0["Central Orchestrator"]
        A1["Flood Intelligence"]
        A2["Emergency Assessment (EN/TA)"]
        A3["Incident Verification"]
        A4["Geospatial Intelligence"]
        A5["Resource Allocation Optimizer"]
        A6["Communication & Alert"]
        HITL{"Human Approval Checkpoint"}
    end

    subgraph DB["Persistence"]
        SQL["PostgreSQL + PostGIS / SQLite Demo"]
        ML["ml/ Pipeline (Random Forest · Calibrated)"]
    end

    LP --> AUTH
    CP <--> IDB
    IDB <--> SW
    CP & AP <--> WS
    CP & AP --> API
    AUTH --> OPS & GEO & RISK & A0
    A0 --> A1 & A2 --> A3 --> A4 --> A5 --> A6 --> HITL
    A1 <--> ML
    OPS & GEO & RISK & A0 <--> SQL
```

---

## 🤖 The 7 Specialized AI Agents

Every agent runs inside a real **LangGraph `StateGraph`** with shared typed state, tool-call tracing, conditional routing, retry handling, and persistent execution history (`agent_runs` & `agent_steps`).

| # | Agent | Role | Core Operation |
|---|---|---|---|
| 1 | **Central Orchestrator** | Graph Coordinator | Manages shared `WorkflowState`, conditional routing (`expired_archive` / `escalate_conflict` / `high_risk_priority`), per-node retries, and HITL `interrupt()` / `Command(resume=...)`. |
| 2 | **Flood Intelligence** | Environmental AI | Resolves the incident zone, loads DB observations, and executes the calibrated ML flood risk model (`Low` / `Moderate` / `High` / `Critical`). |
| 3 | **Emergency Assessment** | Multimodal Intake | Bilingual **English + Tamil** structured extractor (people count, vulnerability tags, boat/medical needs). Never invents missing facts. |
| 4 | **Incident Verification** | Evidence Guard | Checks timestamp freshness, GPS completeness, nearby corroborating citizen reports, and environmental alignment (`corroborated`, `partially_verified`, `unverified`, `conflicting_evidence`, `expired`). |
| 5 | **Geospatial Intelligence** | Route & Proximity | Computes haversine proximity to active teams and detects intersections with **High / Critical** ML risk-zone corridors. |
| 6 | **Resource Allocation** | Constraint Optimizer | Deterministic weighted optimizer enforcing hard boat-capability rules, proximity, corridor penalties, and unreserved stock matching. |
| 7 | **Communication & Alert** | Advisory Composer | Drafts bilingual English/Tamil citizen advisories, rescue team briefings, and officer executive summaries—**never auto-sends without approval**. |

---

## 📊 ML Flood Risk Engine

Built natively in `ml/` with zero fragile binary dependencies (pure-Python JSON-serialized models, chronological train/val/test split, validation temperature scaling):

- **Stages:** Data Collection → Cleaning & Deduplication → 18-Feature Engineering (Rainfall 1h/6h/24h/72h/AWI, Water-Level OLS Trend/Slope/Accel, Elevation/Slope/Low-Lying, Historical Susceptibility) → Training → Calibration → Evaluation → FastAPI Inference → Interactive Map & Charts.
- **Models Compared:** `WeightedBaseline` · `SoftmaxLogisticRegression` · **`RandomForestEnsemble` (Selected)**

| Metric *(Held-Out Test Split — Synthetic Benchmark)* | Score |
|---|---:|
| **Accuracy** | `0.8812` |
| **Macro-F1** | `0.8873` |
| **Critical-Class Recall** | `0.9558` |
| **Brier Score** | `0.1669` |
| **Expected Calibration Error (ECE)** | `0.0296` |

> Full documentation, confusion matrix, feature importances, and limitations: [`ml/model_cards/flood_risk_v1.md`](ml/model_cards/flood_risk_v1.md)

### Live Forecast Tracking
`POST /api/v1/risk/sync-live-forecasts` pulls **real live hourly precipitation & probability forecasts** from **Open-Meteo** for every monitored Chennai zone, persists upcoming 3-hour steps into `predictions`, records current rainfall observations, and broadcasts updates over WebSocket. *(Derived `depth_cm` is explicitly marked as a prototype runoff heuristic.)*

---

## 🔐 Dual-Portal Isolation & Security

AQUASENTINAL strictly separates **Citizen** and **Disaster Intelligence / Authority** access on both the frontend **and** backend:

1. Visitors land on a clean, distraction-free **scroll-animated landing page** (no dashboard navigation links shown prior to sign-in).
2. Choose **Login** or **Sign up** → **Select your role** (`I am a Citizen` vs `I am from Disaster Intelligence`).
3. **`POST /api/v1/auth/login` enforces `portal`:**
   - Citizen accounts are **blocked (`403`)** from the Disaster Intelligence portal.
   - Officer, Admin, and Responder accounts are **blocked (`403`)** from the Citizen portal.
   - Staff accounts cannot be self-registered.
4. Security controls: salted `scrypt` password hashing, hashed opaque `HttpOnly` session cookies (`SameSite=Strict`), `X-Vellamai-Request: 1` CSRF guard header, `Cache-Control: no-store`, `X-Request-ID`, login throttling, and `extra="forbid"` Pydantic validation.

---

## ⚡ Offline-First & Real-Time Resilience

- **WebSocket Hub (`WS /api/v1/ws`):** Channel-isolated live streams (`public`, `staff`, `user:<id>`) for `alert.published`, `incident.created`, `allocation.issued`, `allocation.updated`, `risk.assessed`, and `agent.decision`.
- **Service Worker (`frontend/public/sw.js`):** App-shell caching, network-first public read caching, Background Sync (`vellamai-offline-sync`), and Web Push notification handling.
- **IndexedDB Store (`frontend/src/shared/offlineStore.ts`):** Persistent offline SOS queue & snapshot fallback across browser restarts.
- **Batch Sync & Conflict Resolution (`POST /api/v1/offline/sync`):** Idempotent `client_id` replay (`synced` / `already_synced`), explicit payload conflict surfacing (`conflict`), and last-write-wins GPS updates (`stale_skipped`).

---

## 🚀 Quick Start

### Prerequisites
- Python **3.12–3.14**
- Node.js **22.18+** & npm
- *(Optional)* Docker Compose v2+ for PostgreSQL/PostGIS

### 1. Clone & Install
```powershell
git clone https://github.com/AVINASH2007-source/AQUASENTINAL.git
cd AQUASENTINAL
python scripts/dev.py install
```

### 2. Train the ML Model & Seed Chennai Demo Data
```powershell
# Train calibrated flood risk model
backend/.venv/Scripts/python.exe -m ml.training.train_pipeline

# Populate 6 Chennai zones, teams, resources, sample Tamil/English SOS & demo logins
backend/.venv/Scripts/python.exe scripts/seed_demo.py
```

### 3. Start Backend & Frontend (Local SQLite Demo Mode)
```powershell
# Terminal 1 — FastAPI Backend (http://127.0.0.1:8000)
cd backend
$env:DB_MODE="demo"
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — React + Vite Frontend (http://127.0.0.1:5173)
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

Open **http://127.0.0.1:5173** and API docs at **http://127.0.0.1:8000/docs**.

---

## 🎭 Demo Accounts & Chennai Exercise

After running `scripts/seed_demo.py`, **6 Chennai zones** are pre-scored by the ML engine (`Velachery`, `Tambaram`, `Saidapet`, `Adyar`, `T. Nagar`, `Guindy`), along with rescue boat/road units, emergency inventory, and sample incidents.

| Portal | Role | Email | Password |
|---|---|---|---|
| **Disaster Intelligence** | Command Officer | `officer@vellamai.demo` | `VellamaiDemo#2026` |
| **Disaster Intelligence** | Rescue Responder | `responder@vellamai.demo` | `VellamaiDemo#2026` |
| **Citizen Portal** | Citizen | `citizen@vellamai.demo` | `VellamaiDemo#2026` |

*(All seeded records are tagged `DEMO-SIMULATED-EXERCISE` and intended solely for testing and demonstrations.)*

---

## 🗂️ Repository Structure

```text
AQUASENTINAL/
├── backend/
│   ├── app/
│   │   ├── api/                 # auth, environment, geo, operations, risk, agents, realtime
│   │   ├── geo/                 # Open-Meteo, Overpass, OSRM adapters & spatial math
│   │   ├── intelligence/
│   │   │   ├── flood_engine.py  # ML model loader, drivers, confidence & trend engine
│   │   │   └── agents/          # 7-agent LangGraph StateGraph, tools & specialists
│   │   ├── persistence/         # Portable SQL schemas & SQLite/PostgreSQL adapters
│   │   └── realtime/            # Channel-aware WebSocket connection hub
│   ├── migrations/versions/     # Alembic 0001 → 0005 (PostGIS + ML + Agents)
│   └── tests/                   # 28 automated tests (API, ML, Agents, E2E, WS, Geo)
├── frontend/
│   ├── public/sw.js             # Service Worker (offline shell, sync, push)
│   └── src/
│       ├── LandingPage.tsx      # Scroll-animated product landing page
│       ├── live-account.tsx     # Login/Signup -> Role Select -> Separate Portal flow
│       ├── GeoReportMap.tsx     # Interactive Leaflet flood & routing map
│       ├── ml-panel.tsx         # What-if simulator, history, trends & evaluation charts
│       ├── agent-panel.tsx      # 7-agent workflow runner & HITL approval UI
│       ├── LiveReport.tsx       # Offline-first Citizen SOS reporting
│       └── shared/              # API client, IndexedDB store, WebSocket hook
├── ml/
│   ├── features/                # Schema, cleaning, collection & feature engineering
│   ├── training/                # Baseline, Softmax & Random Forest trainer
│   ├── evaluation/              # Metrics, confusion matrix, Brier & ECE
│   ├── manifests/               # Reproducibility metadata
│   └── model_cards/             # Model card & documented limitations
├── scripts/                     # dev.py, smoke.py, seed_demo.py
├── TESTING_REPORT.md            # Executed test results, benchmarks & limitations
├── SYSTEM_ARCHITECTURE.md       # Deep architecture reference
└── DEVELOPMENT_ROADMAP.md       # Phased roadmap
```

---

## ✅ Testing & Verification

Latest executed results (see full breakdown in [`TESTING_REPORT.md`](TESTING_REPORT.md)):

- **Backend `pytest -v`:** `27 passed, 0 failed, 1 skipped` *(PostgreSQL integration skipped without live PG)*
- **Backend `pip check`:** No broken requirements
- **Frontend `npm run lint` + `tsc --noEmit` + `vite build`:** Passed
- **Frontend unit tests (`node --test`):** `2/2 passed`
- **Live proxy smoke test (`scripts/smoke.py`):** Passed
- **Single-process loopback latency (30 runs):** `p50` **2.3–3.5 ms** across health, risk-zones, ML predict & agent catalog endpoints.

---

<div align="center">

**Built for safer, faster, evidence-grounded flood response.**  
*AQUASENTINAL — Intelligence you can verify. Coordination you can trust.*

</div>
