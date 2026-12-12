"""Credential-bearing fields use SecretStr and never appear in validation errors."""

from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
)

from app.core.passwords import validate_new_password


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


def check_password(value: SecretStr):
    validate_new_password(value.get_secret_value())
    return value


NewPassword = Annotated[SecretStr, AfterValidator(check_password)]
CompanySlug = Annotated[
    str,
    StringConstraints(min_length=1, max_length=63, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$"),
]
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        min_length=3,
        max_length=320,
        pattern=r"^[!-~]+@[!-~]+$",
    ),
]


class Account(Input):
    company_slug: CompanySlug
    email: Email


class Credentials(Account):
    password: SecretStr = Field(min_length=1, max_length=1024)


class LoginRequest(Credentials):
    code: SecretStr | None = Field(default=None, min_length=1, max_length=128)


class ConfirmFactor(Credentials):
    code: SecretStr = Field(min_length=6, max_length=6)


class DisableFactor(Input):
    password: SecretStr = Field(min_length=1, max_length=1024)
    code: SecretStr = Field(min_length=1, max_length=128)


class ResetConfirm(Input):
    token: SecretStr = Field(min_length=1, max_length=128)
    new_password: NewPassword


class ChangePassword(Input):
    current_password: SecretStr = Field(min_length=1, max_length=1024)
    new_password: NewPassword
