"""Transactional mail must match the browser sign-in flow."""

from secrets import token_urlsafe
from unittest.mock import Mock

from app.core.config import get_settings
from app.integrations.mail import SmtpMailer


def test_signin_instructions_and_standalone_reset_link(monkeypatch):
    settings = get_settings()
    mailer = SmtpMailer(settings)
    deliver = Mock()
    monkeypatch.setattr(mailer, "_deliver", deliver)
    code = token_urlsafe(32)
    mailer.send("reader@example.test", "sample-company", code)
    invitation = deliver.call_args.args[0].get_content()
    assert "Accept an invitation" in invitation
    assert "sample-company" in invitation
    assert invitation.splitlines()[-1] == code

    link = settings.public_origin + "/auth/password-reset#" + token_urlsafe(32)
    mailer.send_reset("reader@example.test", link)
    assert deliver.call_args.args[0].get_content().splitlines()[-1] == link
