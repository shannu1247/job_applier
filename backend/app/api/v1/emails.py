import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status

from app.api.deps import CurrentUser, DbDep, LimitLLM, LimitSend
from app.llm.base import LLMProvider, get_llm
from app.models.enums import EmailStatus
from app.schemas.email import DraftIn, DraftPatch, EmailOut, RegenerateIn, ResolveIn
from app.services import emails as svc
from app.services import sending

router = APIRouter(prefix="/emails", tags=["emails"])

LLMDep = Annotated[LLMProvider, Depends(get_llm)]


@router.post(
    "/drafts", response_model=EmailOut, status_code=status.HTTP_201_CREATED, dependencies=[LimitLLM]
)
def create_draft(body: DraftIn, user: CurrentUser, db: DbDep, llm: LLMDep) -> EmailOut:
    """Write a cold email draft. Nothing is sent until you approve it."""
    return svc.to_out(db, svc.create_draft(db, user, llm, body))


@router.get("/drafts/{email_id}", response_model=EmailOut)
def get_draft(email_id: uuid.UUID, user: CurrentUser, db: DbDep) -> EmailOut:
    sending.expire_stale_sending(db, user.id)
    return svc.to_out(db, svc.get_email(db, user.id, email_id))


@router.patch("/drafts/{email_id}", response_model=EmailOut)
def edit_draft(email_id: uuid.UUID, body: DraftPatch, user: CurrentUser, db: DbDep) -> EmailOut:
    return svc.to_out(db, svc.update_draft(db, user.id, email_id, body))


@router.post("/drafts/{email_id}/regenerate", response_model=EmailOut, dependencies=[LimitLLM])
def regenerate_draft(
    email_id: uuid.UUID, body: RegenerateIn, user: CurrentUser, db: DbDep, llm: LLMDep
) -> EmailOut:
    return svc.to_out(db, svc.regenerate(db, user, llm, email_id, body.style))


@router.delete("/drafts/{email_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(email_id: uuid.UUID, user: CurrentUser, db: DbDep) -> None:
    svc.delete_draft(db, user.id, email_id)


@router.post(
    "/drafts/{email_id}/approve-and-send", response_model=EmailOut, dependencies=[LimitSend]
)
def approve_and_send(
    email_id: uuid.UUID,
    user: CurrentUser,
    db: DbDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> EmailOut:
    """Your approval: send this draft from your Gmail. Check `status` in the answer:
    `sent`, `failed` (nothing went out; fix and retry) or `needs_check` (unclear)."""
    return svc.to_out(db, sending.approve_and_send(db, user, email_id, idempotency_key))


@router.post("/{email_id}/resolve", response_model=EmailOut)
def resolve(email_id: uuid.UUID, body: ResolveIn, user: CurrentUser, db: DbDep) -> EmailOut:
    """After an unclear send: tell the app whether the email is in your Gmail Sent folder."""
    return svc.to_out(db, sending.resolve_needs_check(db, user, email_id, body.was_sent))


@router.get("/{email_id}", response_model=EmailOut)
def get_email(email_id: uuid.UUID, user: CurrentUser, db: DbDep) -> EmailOut:
    sending.expire_stale_sending(db, user.id)
    return svc.to_out(db, svc.get_email(db, user.id, email_id))


@router.get("", response_model=list[EmailOut])
def list_emails(
    user: CurrentUser,
    db: DbDep,
    job_id: Annotated[uuid.UUID | None, Query()] = None,
    status: Annotated[list[EmailStatus] | None, Query()] = None,
) -> list[EmailOut]:
    sending.expire_stale_sending(db, user.id)
    return [svc.to_out(db, e) for e in svc.list_emails(db, user.id, job_id, status)]
