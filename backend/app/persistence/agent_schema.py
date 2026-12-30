"""Portable SQL schema for LangGraph multi-agent execution history and HITL approval records."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_runs (
 id TEXT PRIMARY KEY,
 thread_id TEXT NOT NULL UNIQUE,
 case_id TEXT REFERENCES cases(id),
 zone_id TEXT REFERENCES risk_zones(id),
 status TEXT NOT NULL CHECK(status IN ('running','awaiting_approval','approved','rejected','completed','failed')),
 priority_level TEXT NOT NULL DEFAULT 'Low' CHECK(priority_level IN ('Low','Moderate','High','Critical')),
 priority_score INTEGER NOT NULL DEFAULT 0,
 requires_human_approval INTEGER NOT NULL DEFAULT 1 CHECK(requires_human_approval IN (0,1)),
 approval_reason TEXT,
 state_json TEXT NOT NULL,
 decision_note TEXT,
 decided_by TEXT REFERENCES accounts(id),
 decided_at TEXT,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 actor_id TEXT REFERENCES accounts(id)
);
CREATE INDEX IF NOT EXISTS agent_runs_status_time_idx ON agent_runs(status, created_at);
CREATE TABLE IF NOT EXISTS agent_steps (
 id TEXT PRIMARY KEY,
 run_id TEXT NOT NULL REFERENCES agent_runs(id),
 agent_name TEXT NOT NULL,
 step_order INTEGER NOT NULL,
 attempt INTEGER NOT NULL DEFAULT 1,
 status TEXT NOT NULL CHECK(status IN ('completed','skipped','failed','retried','interrupted')),
 tool_calls_json TEXT NOT NULL,
 output_json TEXT NOT NULL,
 error TEXT,
 duration_ms REAL NOT NULL DEFAULT 0,
 executed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS agent_steps_run_idx ON agent_steps(run_id, step_order);
"""
