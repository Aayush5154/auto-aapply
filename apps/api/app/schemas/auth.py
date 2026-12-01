"""Auth and identity schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import ORMModel


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    full_name: str | None = Field(default=None, max_length=160)

    @field_validator("password")
    @classmethod
    def strong_enough(cls, value: str) -> str:
        if value.lower() in {"password", "12345678", "qwertyui"}:
            raise ValueError("Choose a less obvious password.")
        return value


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class UserOut(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str | None = None
    created_at: datetime | None = None


class SessionOut(BaseModel):
    user: UserOut
    csrf_token: str
    access_expires_at: datetime
    onboarding_complete: bool = False
