import datetime as dt
from typing import Any

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow
from app.models.enums import RunStatus, str_enum


class IngestionRun(Base):
    """One run of an ingestion job, with per-listing errors for anything that failed."""

    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job: Mapped[str] = mapped_column(String(32))
    status: Mapped[RunStatus] = mapped_column(str_enum(RunStatus, "run_status"))
    started_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[dt.datetime | None]
    total: Mapped[int] = mapped_column(default=0)
    succeeded: Mapped[int] = mapped_column(default=0)
    failed: Mapped[int] = mapped_column(default=0)
    # [{"listing": "NSE:XYZ", "error": "..."}]
    errors: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
