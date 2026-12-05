import uuid
from typing import Any

from sqlalchemy import ARRAY, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Owned, Timestamps, UUIDPk, str_enum
from app.models.enums import AutomationStatus


class AutomationRun(UUIDPk, Timestamps, Owned, Base):
    __tablename__ = "automation_runs"

    application_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), index=True
    )
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    adapter: Mapped[str | None] = mapped_column(String(30))
    status: Mapped[AutomationStatus] = mapped_column(
        str_enum(AutomationStatus, "automation_status"),
        default=AutomationStatus.STARTED,
        nullable=False,
    )
    fields: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    screenshots: Mapped[list[str]] = mapped_column(ARRAY(String(500)), default=list, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
