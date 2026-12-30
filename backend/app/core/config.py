import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Settings:
    mode: Literal["postgres", "demo"] = "postgres"
    log_level: str = "INFO"
    officer_key: str = field(default="", repr=False)
    demo_file: Path = ROOT / "backend" / "vellamai.db"

    hackathon_mode: bool = False

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv(ROOT / ".env", override=False)
        mode = os.getenv("DB_MODE", "postgres")
        if mode != "postgres" and mode != "demo":
            raise ValueError("DB_MODE must be postgres or demo")
        level = os.getenv("LOG_LEVEL", "INFO").upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("Invalid LOG_LEVEL")
        return cls("demo" if mode == "demo" else "postgres", level, os.getenv("OFFICER_KEY", ""),
                   Path(os.getenv("DEMO_FILE", str(ROOT / "backend" / "vellamai.db"))),
                   mode == "demo" and os.getenv("HACKATHON_MODE") == "1")


def database_url():
    from sqlalchemy import URL

    load_dotenv(ROOT / ".env", override=False)
    if not os.getenv("POSTGRES_PASSWORD"):
        raise ValueError("Set POSTGRES_PASSWORD before starting PostgreSQL mode")
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("POSTGRES_USER", "vellamai"),
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        database=os.getenv("POSTGRES_DB", "vellamai"),
    )
