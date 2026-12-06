import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import CurrentUser, DbDep
from app.llm.base import LLMProvider, get_llm
from app.schemas.email import DraftIn, DraftPatch, EmailOut, RegenerateIn
from app.services import emails as svc

router = APIRouter(prefix="/emails", tags=["emails"])

LLMDep = Annotated[LLMProvider, Depends(get_llm)]


@router.post("/drafts", response_model=EmailOut, status_code=status.HTTP_201_CREATED)
def create_draft(body: DraftIn, user: CurrentUser, db: DbDep, llm: LLMDep) -> EmailOut:
    """Write a cold email draft. Nothing is sent: sending needs your approval (Phase 8)."""
    return svc.to_out(db, svc.create_draft(db, user, llm, body))


@router.get("/drafts/{email_id}", response_model=EmailOut)
def get_draft(email_id: uuid.UUID, user: CurrentUser, db: DbDep) -> EmailOut:
    return svc.to_out(db, svc.get_email(db, user.id, email_id))


@router.patch("/drafts/{email_id}", response_model=EmailOut)
def edit_draft(email_id: uuid.UUID, body: DraftPatch, user: CurrentUser, db: DbDep) -> EmailOut:
    return svc.to_out(db, svc.update_draft(db, user.id, email_id, body))


@router.post("/drafts/{email_id}/regenerate", response_model=EmailOut)
def regenerate_draft(
    email_id: uuid.UUID, body: RegenerateIn, user: CurrentUser, db: DbDep, llm: LLMDep
) -> EmailOut:
    return svc.to_out(db, svc.regenerate(db, user, llm, email_id, body.style))


@router.delete("/drafts/{email_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(email_id: uuid.UUID, user: CurrentUser, db: DbDep) -> None:
    svc.delete_draft(db, user.id, email_id)


@router.get("", response_model=list[EmailOut])
def list_emails(
    user: CurrentUser, db: DbDep, job_id: Annotated[uuid.UUID | None, Query()] = None
) -> list[EmailOut]:
    return [svc.to_out(db, e) for e in svc.list_emails(db, user.id, job_id)]
