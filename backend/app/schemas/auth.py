from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    account: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=2, max_length=80)
    consent: bool


class LoginRequest(BaseModel):
    account: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=128)
    login_type: Literal["personal", "organization"]
    remember_me: bool = False


class AuthUserData(BaseModel):
    id: str
    display_name: str
    account: str
    account_type: Literal["email", "phone"]
    role: Literal["ROLE_USER", "ROLE_HR", "ROLE_EXPERT", "ROLE_ADMIN"]
    enterprise_id: str | None = None
    must_change_password: bool


class AuthSessionData(BaseModel):
    id: str
    current: bool
    remember_me: bool
    client_ip: str | None
    device: str
    created_at: datetime
    last_active_at: datetime
    expires_at: datetime
