from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from app.schemas.browser import NewPassword


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CompanyInput(Input):
    name: str = Field(min_length=1, max_length=255)
    slug: str = Field(min_length=1, max_length=63, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")


class InviteInput(Input):
    # One ASCII mailbox, never a display name, address list or header.
    email: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            to_lower=True,
            max_length=254,
            pattern=r"^[A-Za-z0-9_+%-]+(\.[A-Za-z0-9_+%-]+)*@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$",
        ),
    ]


class AcceptInput(Input):
    token: SecretStr = Field(min_length=1, max_length=128)
    password: NewPassword


class RoleInput(Input):
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            to_lower=True,
            min_length=1,
            max_length=100,
            pattern=r"^[a-z0-9][a-z0-9 _-]*$",
        ),
    ]


class StatusInput(Input):
    is_active: bool = Field(strict=True)


class RoleView(BaseModel):
    id: str
    name: str


class RoleSummary(RoleView):
    members: int
    grants: int


class MfaPolicy(Input):
    require_admin_mfa: bool = Field(strict=True)


class AIPolicy(Input):
    allow_external_ai: bool = Field(strict=True)


class UserView(BaseModel):
    id: str
    email: str
    is_active: bool
    role_ids: list[str]
