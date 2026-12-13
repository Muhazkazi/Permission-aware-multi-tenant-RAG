"""Closed set of sample accounts shared by the seeder and demo sign-in."""

import hmac
from uuid import NAMESPACE_URL, uuid5

COMPANIES = {"acme": "Acme Corp", "globex": "Globex Inc", "harbor": "Harbor Works"}
PERSONAS = ("employee", "hr", "admin")


def stable_id(company: str, kind: str) -> str:
    return str(
        uuid5(NAMESPACE_URL, f"urn:permission-aware-rag:demo:v1:{company}:{kind}")
    )


def demo_credentials(key: str, company: str, persona: str) -> dict[str, str]:
    if company not in COMPANIES or persona not in PERSONAS or len(key) < 32:
        raise ValueError("Invalid demo configuration.")
    email = f"{persona}@{company}.example.test"
    return {
        "company_slug": company,
        "email": email,
        "password": hmac.digest(key.encode(), email.encode(), "sha256").hex(),
    }


PRESETS = {f"{c}-{p}": (c, p) for c in COMPANIES for p in PERSONAS}
