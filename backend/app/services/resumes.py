"""Resumes: upload, store, read (parse), choose default, delete, and add to profile.

Files live in STORAGE_DIR/resumes/<user_id>/<resume_id>.pdf. The original file
name is only kept as text for display and downloads; it is never used as a path.
Resume text is never logged.
"""

import hashlib
import logging
import os
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.domain.pdf_lines import PdfError, extract_lines, open_pdf
from app.domain.resume_parser import parse_resume
from app.domain.skills import canonical_skill
from app.models import (
    Achievement,
    Education,
    Experience,
    Project,
    Resume,
    Skill,
)
from app.models.enums import DataSource, ParseStatus
from app.schemas.profile import ProfileUpdate
from app.schemas.resume import ApplyResult, ApplyToProfile
from app.services.profile import _child_values, get_or_create_profile

logger = logging.getLogger(__name__)

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 10
MIN_TEXT_CHARS = 80
MAX_TEXT_CHARS = 100_000


class TooLargeError(AppError):
    status_code = 413


class UnsupportedFileError(AppError):
    status_code = 415


# ---------------------------------------------------------------- storage


def storage_root() -> Path:
    return Path(get_settings().storage_dir).resolve()


def _resume_path(user_id: uuid.UUID, resume_id: uuid.UUID) -> Path:
    return storage_root() / "resumes" / str(user_id) / f"{resume_id}.pdf"


def file_path(resume: Resume) -> Path:
    path = (storage_root() / resume.storage_path).resolve()
    # Defence in depth: the stored path must stay inside the storage folder.
    if storage_root() not in path.parents:
        raise NotFoundError("Resume file not found")
    if not path.is_file():
        raise NotFoundError("Resume file not found")
    return path


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _remove_file(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("could not delete resume file", extra={"error": "OSError"})


# ---------------------------------------------------------------- validation + parsing


def validate_upload(filename: str, data: bytes) -> None:
    if not filename.lower().endswith(".pdf"):
        raise UnsupportedFileError("Only PDF files are accepted.")
    if len(data) == 0:
        raise AppError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise TooLargeError("The file is larger than 5 MB.")
    try:
        doc = open_pdf(data)
    except PdfError as e:
        raise UnsupportedFileError(str(e)) from e
    pages = doc.page_count
    doc.close()
    if pages == 0:
        raise UnsupportedFileError("This PDF has no pages.")
    if pages > MAX_PAGES:
        raise AppError(f"This PDF has {pages} pages. A resume can have at most {MAX_PAGES}.")


def read_pdf(data: bytes) -> dict[str, Any]:
    """Parse a PDF into parsed_json. Returns {"error": ...} instead of raising."""
    try:
        doc = open_pdf(data)
    except PdfError as e:
        return {"error": str(e)}
    try:
        lines = extract_lines(doc, MAX_PAGES)
    finally:
        doc.close()
    text = "\n".join(ln.text for ln in lines)
    if len(text) < MIN_TEXT_CHARS:
        return {
            "error": "No text could be read from this PDF. It may be a scanned image. "
            "Upload a PDF exported from Word, Google Docs or LaTeX."
        }
    try:
        extraction = parse_resume(lines)
    except Exception as e:  # noqa: BLE001 - a parser bug must not lose the upload
        logger.exception("resume parser failed", extra={"error": type(e).__name__})
        return {"error": "The resume could not be read automatically. Fill your profile by hand."}
    return {"extraction": extraction, "text": text[:MAX_TEXT_CHARS]}


def _store_parse(resume: Resume, parsed: dict[str, Any]) -> None:
    resume.parsed_json = parsed
    resume.parse_status = ParseStatus.FAILED if "error" in parsed else ParseStatus.PARSED


# ---------------------------------------------------------------- CRUD


def list_resumes(db: Session, user_id: uuid.UUID) -> list[Resume]:
    stmt = (
        select(Resume)
        .where(Resume.user_id == user_id)
        .order_by(Resume.is_default.desc(), Resume.created_at.desc())
    )
    return list(db.scalars(stmt))


def get_resume(db: Session, user_id: uuid.UUID, resume_id: uuid.UUID) -> Resume:
    r = db.scalar(select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id))
    if r is None:
        raise NotFoundError("Resume not found")
    return r


def upload_resume(
    db: Session, user_id: uuid.UUID, filename: str, data: bytes, label: str | None = None
) -> Resume:
    filename = os.path.basename(filename.replace("\\", "/")).strip() or "resume.pdf"
    validate_upload(filename, data)
    sha = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Resume).where(Resume.user_id == user_id, Resume.sha256 == sha))
    if existing:
        raise ConflictError(
            "You already uploaded this exact file.", existing_resume_id=str(existing.id)
        )

    resume_id = uuid.uuid4()
    path = _resume_path(user_id, resume_id)
    has_default = db.scalar(
        select(Resume.id).where(Resume.user_id == user_id, Resume.is_default.is_(True))
    )
    resume = Resume(
        id=resume_id,
        user_id=user_id,
        label=(label or "").strip()[:200] or Path(filename).stem[:200] or "Resume",
        original_filename=filename[:255],
        storage_path=path.relative_to(storage_root()).as_posix(),
        sha256=sha,
        size_bytes=len(data),
        is_default=has_default is None,  # the first resume becomes the default
    )
    _store_parse(resume, read_pdf(data))
    _write_atomic(path, data)
    db.add(resume)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        _remove_file(path)
        raise ConflictError("You already uploaded this exact file.") from e
    except Exception:
        db.rollback()
        _remove_file(path)
        raise
    db.refresh(resume)
    return resume


def rename_resume(db: Session, user_id: uuid.UUID, resume_id: uuid.UUID, label: str) -> Resume:
    r = get_resume(db, user_id, resume_id)
    r.label = label
    db.commit()
    db.refresh(r)
    return r


def set_default(db: Session, user_id: uuid.UUID, resume_id: uuid.UUID) -> Resume:
    r = get_resume(db, user_id, resume_id)
    # Clear first, then set: the database allows only one default per user.
    db.execute(
        update(Resume)
        .where(Resume.user_id == user_id, Resume.id != r.id, Resume.is_default.is_(True))
        .values(is_default=False)
    )
    db.flush()
    r.is_default = True
    db.commit()
    db.refresh(r)
    return r


def delete_resume(db: Session, user_id: uuid.UUID, resume_id: uuid.UUID) -> None:
    r = get_resume(db, user_id, resume_id)
    path = storage_root() / r.storage_path
    was_default = r.is_default
    db.delete(r)
    db.flush()
    if was_default:
        newest = db.scalar(
            select(Resume)
            .where(Resume.user_id == user_id)
            .order_by(Resume.created_at.desc())
            .limit(1)
        )
        if newest:
            newest.is_default = True
    db.commit()
    _remove_file(path)  # after commit: a failed delete never leaves a row without a file


def reparse(db: Session, user_id: uuid.UUID, resume_id: uuid.UUID) -> Resume:
    r = get_resume(db, user_id, resume_id)
    _store_parse(r, read_pdf(file_path(r).read_bytes()))
    db.commit()
    db.refresh(r)
    return r


# ---------------------------------------------------------------- add to profile


def apply_to_profile(
    db: Session, user_id: uuid.UUID, resume_id: uuid.UUID, body: ApplyToProfile
) -> ApplyResult:
    """Add the items you chose. Existing items are never changed or removed;
    exact duplicates are skipped, so pressing the button twice is harmless."""
    get_resume(db, user_id, resume_id)  # ownership check
    profile = get_or_create_profile(db, user_id)

    personal_fields = sorted(body.personal.model_fields_set)
    if personal_fields:
        current = ProfileUpdate.model_validate(profile, from_attributes=True).model_dump()
        merged = ProfileUpdate.model_validate(
            {**current, **body.personal.model_dump(include=set(personal_fields))}
        )
        for key, value in merged.model_dump(mode="json").items():
            setattr(profile, key, value)

    added = dict.fromkeys(["skills", "projects", "experiences", "educations", "achievements"], 0)
    skipped = dict(added)

    def norm(s: str | None) -> str:
        return " ".join((s or "").lower().split())

    have_skills = {s.canonical_name for s in profile.skills}
    for s in body.skills:
        key = canonical_skill(s.name)
        if key in have_skills:
            skipped["skills"] += 1
            continue
        have_skills.add(key)
        db.add(Skill(profile_id=profile.id, canonical_name=key, source=DataSource.RESUME,
                     **s.model_dump(mode="json")))  # fmt: skip
        added["skills"] += 1

    groups: list[tuple[str, type, list, Any, list[Any]]] = [
        ("projects", Project, body.projects, lambda x: norm(x.title), profile.projects),
        ("experiences", Experience, body.experiences,
         lambda x: (norm(x.company), norm(x.role)), profile.experiences),
        ("educations", Education, body.educations,
         lambda x: (norm(x.institution), norm(x.degree)), profile.educations),
        ("achievements", Achievement, body.achievements, lambda x: norm(x.title),
         profile.achievements),
    ]  # fmt: skip
    for name, model, items, key_of, existing in groups:
        seen = {key_of(e) for e in existing}
        for item in items:
            key = key_of(item)
            if key in seen:
                skipped[name] += 1
                continue
            seen.add(key)
            # Same clean-up as items added by hand (tech list dedupe, skill names).
            values = _child_values(model, item.model_dump(mode="json"))
            db.add(model(profile_id=profile.id, source=DataSource.RESUME, **values))
            added[name] += 1

    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError(
            "Some items already exist in your profile. Reload and try again."
        ) from e
    return ApplyResult(personal_updated=personal_fields, added=added, skipped=skipped)
