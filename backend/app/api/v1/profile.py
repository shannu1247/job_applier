import uuid
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel

from app.api.deps import CurrentUser, DbDep
from app.models import Achievement, CandidateProfile, Education, Experience, Project, Skill
from app.schemas import profile as s
from app.services import profile as svc

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("", response_model=s.ProfileOut)
def get_profile(user: CurrentUser, db: DbDep) -> CandidateProfile:
    return svc.get_or_create_profile(db, user.id)


@router.put("", response_model=s.ProfileOut)
def put_profile(body: s.ProfileUpdate, user: CurrentUser, db: DbDep) -> CandidateProfile:
    svc.update_profile(db, user.id, body)
    db.expire_all()
    return svc.get_or_create_profile(db, user.id)


def _register_children(
    path: str, model: Any, in_schema: type[BaseModel], out_schema: type[BaseModel]
) -> None:
    """Same four routes for skills, projects, experiences, educations, achievements."""

    @router.post(f"/{path}", response_model=out_schema, status_code=status.HTTP_201_CREATED,
                 name=f"add_{path}")  # fmt: skip
    def add(body: in_schema, user: CurrentUser, db: DbDep) -> Any:  # type: ignore[valid-type]
        return svc.add_child(db, model, user.id, body.model_dump(mode="json"))

    @router.put(f"/{path}/{{item_id}}", response_model=out_schema, name=f"update_{path}")
    def update(item_id: uuid.UUID, body: in_schema, user: CurrentUser, db: DbDep) -> Any:  # type: ignore[valid-type]
        return svc.update_child(db, model, user.id, item_id, body.model_dump(mode="json"))

    @router.delete(f"/{path}/{{item_id}}", status_code=status.HTTP_204_NO_CONTENT,
                   name=f"delete_{path}")  # fmt: skip
    def delete(item_id: uuid.UUID, user: CurrentUser, db: DbDep) -> None:
        svc.delete_child(db, model, user.id, item_id)


_register_children("skills", Skill, s.SkillIn, s.SkillOut)
_register_children("projects", Project, s.ProjectIn, s.ProjectOut)
_register_children("experiences", Experience, s.ExperienceIn, s.ExperienceOut)
_register_children("educations", Education, s.EducationIn, s.EducationOut)
_register_children("achievements", Achievement, s.AchievementIn, s.AchievementOut)
