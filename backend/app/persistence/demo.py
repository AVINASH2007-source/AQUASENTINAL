import sqlite3
from contextlib import contextmanager

from app.persistence.schema_v1 import initialize_sqlite
from app.persistence.risk_schema import SCHEMA as RISK_SCHEMA
from app.persistence.agent_schema import SCHEMA as AGENT_SCHEMA
from app.geo.schema import SCHEMA as GEO_SCHEMA

SCHEMA = """
create table if not exists incidents(
  id integer primary key, client_id text unique, text text, lat real, lon real,
  people integer, vulnerable integer default 0, needs_boat integer default 0,
  priority integer default 0, status text default 'new', team_id integer,
  created_at text default current_timestamp);
create table if not exists teams(
  id integer primary key, name text unique, lat real, lon real,
  has_boat integer, available integer default 1);
insert or ignore into teams(name,lat,lon,has_boat) values
  ('Demo Team A (boat)',12.925,80.115,1), ('Demo Team B',12.950,80.140,0);
"""


class DemoDatabase:
    def __init__(self, path):
        self.path = path
        with self.transaction() as execute:
            for statement in SCHEMA.split(";"):
                if statement.strip():
                    execute(statement)
            initialize_sqlite(execute)
            execute(GEO_SCHEMA)
            for statement in RISK_SCHEMA.split(";"):
                if statement.strip():
                    execute(statement)
            for statement in AGENT_SCHEMA.split(";"):
                if statement.strip():
                    execute(statement)

    @contextmanager
    def transaction(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("BEGIN IMMEDIATE")
        try:
            with con:
                def execute(sql, **params):
                    return con.execute(sql, params)

                yield execute
        finally:
            con.close()

    def ready(self):
        with self.transaction() as execute:
            execute("SELECT id FROM incidents LIMIT 0")

    def close(self):
        pass
