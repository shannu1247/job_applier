import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.models.enums import SyncDirection, SyncStatus
from app.schemas.common import ORMModel, StrictInput


class SyncRunOut(ORMModel):
    id: uuid.UUID
    direction: SyncDirection
    status: SyncStatus
    rows_written: int
    rows_changed: int
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class ExcelStatus(BaseModel):
    filename: str
    rows: int  # applications that will be in the file (sent or submitted)
    last_export: SyncRunOut | None
    editable_columns: list[str]


class ImportChangeOut(BaseModel):
    id: uuid.UUID
    kind: Literal["change", "conflict", "ignored", "invalid"]
    row_number: int | None
    app_public_id: str | None
    company: str | None
    title: str | None
    field: str
    old_value: str | None  # the app's value when you uploaded
    new_value: str | None  # the value in your file
    reason: str | None
    applied: bool
    resolution: Literal["file", "app"] | None


class ImportOut(BaseModel):
    run: SyncRunOut
    changes: list[ImportChangeOut]


class ApplyIn(StrictInput):
    # For each conflict: keep the value from your file, or the one in the app.
    resolutions: dict[uuid.UUID, Literal["file", "app"]] = {}
