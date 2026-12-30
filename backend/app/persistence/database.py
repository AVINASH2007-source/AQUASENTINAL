from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.config import database_url


class Database:
    def __init__(self):
        self.engine = create_engine(
            database_url(), pool_pre_ping=True, hide_parameters=True,
            pool_size=5, max_overflow=5, pool_timeout=5, connect_args={"connect_timeout": 5}
        )
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    @contextmanager
    def transaction(self):
        with self.sessions.begin() as session:
            def execute(sql, **params):
                return session.execute(text(sql), params).mappings()

            yield execute

    def ready(self):
        with self.transaction() as execute:
            execute("SELECT PostGIS_Version(), to_regclass('incidents') AS cases, "
                    "to_regclass('teams') AS resources")
            execute("SELECT id FROM incidents LIMIT 0")
            execute("SELECT id FROM teams LIMIT 0")
            execute("SELECT id FROM accounts LIMIT 0")
            execute("SELECT boundary FROM risk_zones LIMIT 0")
            execute("SELECT team_id FROM team_location_times LIMIT 0")

    def close(self):
        self.engine.dispose()
