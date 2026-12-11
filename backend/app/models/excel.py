import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Owned, Timestamps, UUIDPk, str_enum
from app.models.enums import SyncDirection, SyncStatus


class ExcelSyncRun(UUIDPk, Timestamps, Owned, Base):
    __tablename__ = "excel_sync_runs"

    direction: Mapped[SyncDirection] = mapped_column(
        str_enum(SyncDirection, "sync_direction"), nullable=False
    )
    status: Mapped[SyncStatus] = mapped_column(str_enum(SyncStatus, "sync_status"), nullable=False)
    rows_written: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_changed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    backup_path: Mapped[str | None] = mapped_column(String(500))
    error: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExcelImportChange(UUIDPk, Timestamps, Base):
    __tablename__ = "excel_import_changes"

    sync_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("excel_sync_runs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE")
    )
    # change: you edited it in Excel | conflict: also changed in the app since the export
    # ignored: not read (app-owned column, no App ID) | invalid: value cannot be used
    kind: Mapped[str] = mapped_column(String(20), default="change", nullable=False)
    row_number: Mapped[int | None] = mapped_column(Integer)
    app_public_id: Mapped[str | None] = mapped_column(String(50))
    field: Mapped[str] = mapped_column(String(50), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    applied: Mapped[bool] = mapped_column(default=False, nullable=False)
    resolution: Mapped[str | None] = mapped_column(String(10))  # conflicts: "file" or "app"
    reason: Mapped[str | None] = mapped_column(String(300))
