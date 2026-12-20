from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, SecretStr, field_validator


class Role(StrEnum):
    USER = "user"
    SUPPORT = "support"
    ADMIN = "admin"


class Status(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    CLOSED = "closed"


NEXT_STATUS = {Status.OPEN: Status.IN_PROGRESS, Status.IN_PROGRESS: Status.CLOSED}


class TicketCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=20000)

    @field_validator("title", "description")
    @classmethod
    def validate_text(cls, value):
        if "\x00" in value or not value.strip():
            raise ValueError("Text must contain printable content and no NUL characters")
        return value


class Ticket(TicketCreate):
    id: int
    author_id: int
    status: Status
    created_at: datetime


class StatusChange(BaseModel):
    status: Status


class RoleChange(BaseModel):
    role: Role


class UserCreate(RoleChange):
    username: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,64}$")
    password: SecretStr = Field(min_length=12, max_length=128)

    @field_validator("password")
    @classmethod
    def validate_basic_password(cls, value):
        password = value.get_secret_value()
        if not password.isascii() or not password.isprintable():
            raise ValueError("HTTP Basic password must contain printable ASCII characters")
        return value


class User(RoleChange):
    id: int
    username: str
