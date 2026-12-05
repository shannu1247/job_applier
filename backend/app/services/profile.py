"""Profile service. Every function is scoped to one user."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ConflictError, NotFoundError
from app.domain.skills import canonical_skill
from app.models import (
    Achievement,
    CandidateProfile,
    Education,
    Experience,
    Project,
    Skill,
)
from app.schemas.profile import ProfileUpdate

ChildModel = type[Skill] | type[Project] | type[Experience] | type[Education] | type[Achievement]


def get_or_create_profile(db: Session, user_id: uuid.UUID) -> CandidateProfile:
    stmt = (
        select(CandidateProfile)
        .where(CandidateProfile.user_id == user_id)
        .options(
            selectinload(CandidateProfile.skills),
            selectinload(CandidateProfile.projects),
            selectinload(CandidateProfile.experiences),
            selectinload(CandidateProfile.educations),
            selectinload(CandidateProfile.achievements),
        )
    )
    profile = db.scalar(stmt)
    if profile is None:
        profile = CandidateProfile(user_id=user_id)
        db.add(profile)
        db.commit()
        profile = db.scalar(stmt)
        assert profile is not None
    return profile


def update_profile(db: Session, user_id: uuid.UUID, data: ProfileUpdate) -> CandidateProfile:
    profile = get_or_create_profile(db, user_id)
    for key, value in data.model_dump(mode="json").items():
        setattr(profile, key, value)
    db.commit()
    db.refresh(profile)
    return profile


def _child_values(model: ChildModel, data: dict[str, Any]) -> dict[str, Any]:
    if model is Skill:
        data["canonical_name"] = canonical_skill(data["name"])
    if model in (Project, Experience) and "tech_stack" in data:
        # Drop blanks and duplicates, keep the user's order.
        seen: set[str] = set()
        data["tech_stack"] = [
            t.strip() for t in data["tech_stack"]
            if t.strip() and not (t.strip().lower() in seen or seen.add(t.strip().lower()))
        ]  # fmt: skip
    return data


def _get_child(db: Session, model: ChildModel, user_id: uuid.UUID, item_id: uuid.UUID) -> Any:
    stmt = (
        select(model)
        .join(CandidateProfile, CandidateProfile.id == model.profile_id)
        .where(model.id == item_id, CandidateProfile.user_id == user_id)
    )
    item = db.scalar(stmt)
    if item is None:
        raise NotFoundError(f"{model.__name__} not found")
    return item


def add_child(db: Session, model: ChildModel, user_id: uuid.UUID, data: dict[str, Any]) -> Any:
    profile = get_or_create_profile(db, user_id)
    item = model(profile_id=profile.id, **_child_values(model, data))
    db.add(item)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError(f"This {model.__name__.lower()} already exists") from e
    db.refresh(item)
    return item


def update_child(
    db: Session, model: ChildModel, user_id: uuid.UUID, item_id: uuid.UUID, data: dict[str, Any]
) -> Any:
    item = _get_child(db, model, user_id, item_id)
    for key, value in _child_values(model, data).items():
        setattr(item, key, value)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError(f"This {model.__name__.lower()} already exists") from e
    db.refresh(item)
    return item


def delete_child(db: Session, model: ChildModel, user_id: uuid.UUID, item_id: uuid.UUID) -> None:
    db.delete(_get_child(db, model, user_id, item_id))
    db.commit()
