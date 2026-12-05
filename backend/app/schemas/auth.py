import uuid

from pydantic import EmailStr, Field

from app.schemas.common import ORMModel, StrictInput


class LoginRequest(StrictInput):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class UserOut(ORMModel):
    id: uuid.UUID
    email: str


class LoginResponse(ORMModel):
    user: UserOut
    csrf_token: str
