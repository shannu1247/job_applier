"""Cold email drafts: generate, read, edit (re-checked), regenerate, delete.

Sending (Gmail, idempotency, approval) lives in `app/services/sending.py`; nothing in
this module sends. Email text is never logged.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents.cold_email import (
    POLISH_PROMPT,
    WRITE_PROMPT,
    AllowedFacts,
    GeneratedEmail,
    JobBrief,
    Person,
    build_facts,
    generate_email,
    signature,
)
from app.agents.matcher import score_match
from app.core.errors import InvalidStateError, NotFoundError
from app.domain.email_rules import (
    FOLLOWUP_MAX_WORDS,
    FOLLOWUP_MIN_WORDS,
    Check,
    check_email,
    count_words,
)
from app.llm.base import LLMProvider
from app.models import CandidateProfile, Email, EmailAttachment, Job, Resume, User
from app.models.enums import EmailKind, EmailStatus, EmailStyle
from app.schemas.email import AttachedResume, DraftIn, DraftPatch, EmailOut
from app.schemas.job import JobAnalysis
from app.services.jobs import get_job, latest_description
from app.services.matching import candidate_from_profile, candidate_from_resume, job_facts
from app.services.profile import get_or_create_profile

HISTORY_KEEP = 5


# ------------------------------------------------------------------ context


def _person(profile: CandidateProfile, user: User) -> Person:
    if not profile.full_name:
        raise InvalidStateError("Add your full name in My Profile first: it signs the email.")
    edu = max(profile.educations, key=lambda e: e.end_year or 0, default=None)
    return Person(
        full_name=profile.full_name,
        email=profile.email or user.email,
        phone=profile.phone,
        linkedin_url=profile.linkedin_url,
        github_url=profile.github_url,
        portfolio_url=profile.portfolio_url,
        institution=edu.institution if edu else profile.college,
        degree=(edu.degree if edu else None) or profile.degree,
        field=(edu.field if edu else None) or profile.specialization,
        graduation_year=(edu.end_year if edu else None) or profile.graduation_year,
    )


def _pick_resume(db: Session, user_id: uuid.UUID, resume_id: uuid.UUID | None) -> Resume | None:
    if resume_id is not None:
        r = db.scalar(select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id))
        if r is None:
            raise NotFoundError("Resume not found")
        return r
    return db.scalar(select(Resume).where(Resume.user_id == user_id, Resume.is_default))


def _brief(db: Session, job: Job) -> JobBrief:
    desc = latest_description(db, job.id)
    if desc is None or not desc.extracted:
        raise InvalidStateError("Analyze this job first: the email is built from its analysis.")
    a = JobAnalysis.model_validate(desc.extracted)
    return JobBrief(
        company=job.company_name,
        title=job.title,
        recruiter_name=job.recruiter_name or a.recruiter_name,
        location=a.location or job.location,
        responsibilities=a.responsibilities,
        summary=a.summary,
        required_skills=a.required_skills,
        preferred_skills=a.preferred_skills,
        description=desc.raw_text,
    )


def facts_for(
    db: Session, user: User, job: Job, resume: Resume | None, today: date
) -> tuple[Person, AllowedFacts]:
    profile = get_or_create_profile(db, user.id)
    person = _person(profile, user)
    brief = _brief(db, job)
    # Talk only about what the attached resume shows; without a readable one, the profile.
    cand = (candidate_from_resume(resume, profile) if resume else None) or candidate_from_profile(
        profile
    )
    if not (person.degree or person.institution) and cand.educations:
        # No education in the profile: use what the attached resume says, never a guess.
        edu = max(cand.educations, key=lambda e: e.end_year or 0)
        person.degree, person.field = edu.degree, edu.field
        person.graduation_year = person.graduation_year or edu.end_year
    match = score_match(cand, job_facts(db, job), today)
    return person, build_facts(person, cand, match, brief, today, resume is not None)


# ------------------------------------------------------------------ helpers


def _apply_generated(
    email: Email, gen: GeneratedEmail, facts: AllowedFacts, style: EmailStyle, sig: str
) -> None:
    meta = dict(email.generation_meta or {})
    if email.subject:  # keep a short history of earlier versions
        history = [
            {"subject": email.subject, "message": email.body, "at": datetime.now(UTC).isoformat()},
            *meta.get("history", []),
        ]
        meta["history"] = history[:HISTORY_KEEP]
    meta.update(
        style=str(style),
        rounds=gen.rounds,
        llm_calls=gen.llm_calls,
        model=gen.model,
        tokens={"prompt": gen.prompt_tokens, "completion": gen.completion_tokens},
        prompt_versions=[WRITE_PROMPT, POLISH_PROMPT],
        facts=facts.lines,
        job_block=facts.job_block,
        allowed_skills=sorted(facts.allowed_skills),
        checks=[c.model_dump() for c in gen.checks],
        signature=meta.get("signature", sig),
        edited=False,
    )
    _back_to_draft(email)
    email.style = style
    email.subject = gen.subject[:300]
    email.body = gen.message
    email.word_count = count_words(gen.message)
    email.generation_meta = meta


def _owned_email(db: Session, user_id: uuid.UUID, email_id: uuid.UUID) -> Email:
    e = db.scalar(select(Email).where(Email.id == email_id, Email.user_id == user_id))
    if e is None:
        raise NotFoundError("Email not found")
    return e


EDITABLE = {EmailStatus.DRAFT, EmailStatus.FAILED}  # a failed send never left: fix and retry


def _draft(db: Session, user_id: uuid.UUID, email_id: uuid.UUID) -> Email:
    e = _owned_email(db, user_id, email_id)
    if e.status not in EDITABLE:
        raise InvalidStateError("Only drafts (or emails that failed to send) can be changed")
    return e


def _back_to_draft(email: Email) -> None:
    """Changing an email that failed to send makes it a draft again."""
    if email.status == EmailStatus.FAILED:
        email.status = EmailStatus.DRAFT
        email.error = None


def recheck(db: Session, email: Email) -> list[Check]:
    """Run the email rules on the current subject and message (used on edit and on send)."""
    meta = email.generation_meta or {}
    desc = latest_description(db, email.job_id)
    allowed_text = "\n".join(
        [*meta.get("facts", []), meta.get("job_block", ""), desc.raw_text if desc else ""]
    )
    skills = set(meta.get("allowed_skills", []))
    if email.kind == EmailKind.FOLLOWUP:  # short reminder; "Re: <first subject>" may be longer
        return check_email(email.subject, email.body, allowed_text, skills,
                           min_words=FOLLOWUP_MIN_WORDS, max_words=FOLLOWUP_MAX_WORDS,
                           max_subject_words=14)  # fmt: skip
    return check_email(email.subject, email.body, allowed_text, skills)


def to_out(db: Session, e: Email) -> EmailOut:
    job = db.get(Job, e.job_id)
    att = db.scalar(select(EmailAttachment).where(EmailAttachment.email_id == e.id))
    resume = db.get(Resume, att.resume_id) if att and att.resume_id else None
    meta: dict[str, Any] = e.generation_meta or {}
    return EmailOut(
        id=e.id,
        job_id=e.job_id,
        company_name=job.company_name if job else "",
        job_title=job.title if job else "",
        kind=e.kind,
        style=e.style,
        status=e.status,
        to_email=e.to_email,
        subject=e.subject,
        message=e.body,
        signature=meta.get("signature", ""),
        word_count=e.word_count,
        checks=meta.get("checks", []),
        facts=meta.get("facts", []),
        resume=AttachedResume(
            id=att.resume_id, label=resume.label if resume else None, filename=att.filename
        )
        if att
        else None,
        rounds=meta.get("rounds", 0),
        model=meta.get("model"),
        edited=meta.get("edited", False),
        error=e.error,
        application_id=e.application_id,
        sent_from=meta.get("sent_from"),
        approved_at=e.approved_at,
        sent_at=e.sent_at,
        confirmed_by_user=bool(meta.get("resolved_by_user", {}).get("was_sent")),
        created_at=e.created_at,
        updated_at=e.updated_at,
    )


# ------------------------------------------------------------------ actions


def create_draft(
    db: Session, user: User, llm: LLMProvider, data: DraftIn, today: date | None = None
) -> Email:
    today = today or date.today()
    job = get_job(db, user.id, data.job_id)
    resume = _pick_resume(db, user.id, data.resume_id)
    person, facts = facts_for(db, user, job, resume, today)
    gen = generate_email(llm, facts, str(data.style), person.full_name)

    email = Email(
        user_id=user.id,
        job_id=job.id,
        kind=EmailKind.COLD,
        status=EmailStatus.DRAFT,
        to_email=str(data.to_email),
        subject="",
        body="",
        word_count=0,
        idempotency_key=uuid.uuid4().hex,
        generation_meta={},
    )
    _apply_generated(email, gen, facts, data.style, signature(person))
    db.add(email)
    db.flush()
    if resume:
        db.add(
            EmailAttachment(
                email_id=email.id,
                resume_id=resume.id,
                filename=resume.original_filename,
                sha256=resume.sha256,
            )
        )
    db.commit()
    db.refresh(email)
    return email


def regenerate(
    db: Session,
    user: User,
    llm: LLMProvider,
    email_id: uuid.UUID,
    style: EmailStyle | None,
    today: date | None = None,
) -> Email:
    today = today or date.today()
    email = _draft(db, user.id, email_id)
    if email.kind == EmailKind.FOLLOWUP:
        raise InvalidStateError("Follow-ups are written from a fixed template; edit the text.")
    job = get_job(db, user.id, email.job_id)
    att = db.scalar(select(EmailAttachment).where(EmailAttachment.email_id == email.id))
    resume = db.get(Resume, att.resume_id) if att and att.resume_id else None
    person, facts = facts_for(db, user, job, resume, today)
    new_style = style or email.style or EmailStyle.NATURAL
    gen = generate_email(llm, facts, str(new_style), person.full_name)
    _apply_generated(email, gen, facts, new_style, signature(person))
    db.commit()
    db.refresh(email)
    return email


def update_draft(db: Session, user_id: uuid.UUID, email_id: uuid.UUID, data: DraftPatch) -> Email:
    """Your edits. The rules are checked again; failed checks are shown, not blocked here."""
    email = _draft(db, user_id, email_id)
    meta = dict(email.generation_meta or {})
    changes = data.model_dump(exclude_unset=True)
    if "to_email" in changes and changes["to_email"]:
        email.to_email = str(changes["to_email"])
    if changes.get("subject"):
        email.subject = changes["subject"].strip()
    if changes.get("message"):
        email.body = changes["message"].strip()
    if "signature" in changes:
        meta["signature"] = (changes["signature"] or "").strip()
    if {"to_email", "subject", "message", "signature"} & set(changes):
        _back_to_draft(email)
    checks = recheck(db, email)
    meta["checks"] = [c.model_dump() for c in checks]
    meta["edited"] = meta.get("edited", False) or bool({"subject", "message"} & set(changes))
    email.word_count = count_words(email.body)
    email.generation_meta = meta
    db.commit()
    db.refresh(email)
    return email


def get_email(db: Session, user_id: uuid.UUID, email_id: uuid.UUID) -> Email:
    return _owned_email(db, user_id, email_id)


def list_emails(
    db: Session,
    user_id: uuid.UUID,
    job_id: uuid.UUID | None,
    statuses: list[EmailStatus] | None = None,
) -> list[Email]:
    stmt = select(Email).where(Email.user_id == user_id)
    if job_id:
        stmt = stmt.where(Email.job_id == job_id)
    if statuses:
        stmt = stmt.where(Email.status.in_(statuses))
    return list(db.scalars(stmt.order_by(Email.created_at.desc()).limit(200)))


def delete_draft(db: Session, user_id: uuid.UUID, email_id: uuid.UUID) -> None:
    email = _draft(db, user_id, email_id)
    db.delete(email)
    db.commit()


def delete_job_drafts(db: Session, job_id: uuid.UUID) -> None:
    """Used when a job is deleted. Refuses if anything beyond a draft exists."""
    others = db.scalar(
        select(Email.id).where(Email.job_id == job_id, Email.status != EmailStatus.DRAFT).limit(1)
    )
    if others:
        raise InvalidStateError("This job has emails that were sent or are sending; keep it.")
    db.execute(delete(Email).where(Email.job_id == job_id))
