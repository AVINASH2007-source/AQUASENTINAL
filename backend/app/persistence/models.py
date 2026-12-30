from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    lat: Mapped[float]
    lon: Mapped[float]
    has_boat: Mapped[int] = mapped_column(server_default="0")
    available: Mapped[int] = mapped_column(server_default="1")
    __table_args__ = (
        CheckConstraint("lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180"),
        CheckConstraint("available IN (0,1) AND has_boat IN (0,1)"),
    )


class Incident(Base):
    __tablename__ = "incidents"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(unique=True)
    text: Mapped[str]
    lat: Mapped[float | None]
    lon: Mapped[float | None]
    people: Mapped[int | None]
    vulnerable: Mapped[int] = mapped_column(server_default="0")
    needs_boat: Mapped[int] = mapped_column(server_default="0")
    priority: Mapped[int] = mapped_column(server_default="0")
    status: Mapped[str] = mapped_column(server_default="new")
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id", deferrable=True, initially="DEFERRED"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint("(lat IS NULL) = (lon IS NULL) AND lat BETWEEN -90 AND 90 "
                        "AND lon BETWEEN -180 AND 180"),
    )


for entity in (Team, Incident):
    Index(
        f"{entity.__tablename__}_point_gist",
        func.ST_SetSRID(func.ST_MakePoint(entity.lon, entity.lat), 4326),
        postgresql_using="gist",
        postgresql_where=entity.lat.is_not(None),
    )
