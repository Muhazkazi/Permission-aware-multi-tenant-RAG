"""Platform operator commands for one company's OIDC sign-in."""

import argparse
import getpass
import os

from app.db.session import get_session_factory
from app.services.management import ManagementError, company_transaction
from app.services.sso import challenge, configure, set_link, set_policy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("challenge", "configure", "link", "unlink", "require", "optional"):
        cmd = commands.add_parser(action)
        if action in ("challenge", "configure"):
            cmd.add_argument("--domain", required=True)
        if action in ("configure", "link", "unlink"):
            cmd.add_argument(
                "--provider", choices=("google", "microsoft"), required=True
            )
        if action in ("link", "unlink"):
            cmd.add_argument("--user", required=True)
        if action == "require":
            cmd.add_argument("--break-glass", required=True)
    args = parser.parse_args()
    try:
        with (
            get_session_factory()() as db,
            company_transaction(
                db, args.tenant, "operator:" + getpass.getuser()
            ) as scope,
        ):
            if args.action == "challenge":
                print(*challenge(scope.tenant.id, args.domain), sep=" TXT ")
            elif args.action == "configure":
                configure(
                    scope,
                    args.provider,
                    args.domain,
                    os.environ["SSO_CLIENT_ID"],
                    os.environ["SSO_CLIENT_SECRET"],
                    os.getenv("SSO_MICROSOFT_TENANT_ID"),
                )
            elif args.action in ("link", "unlink"):
                subject = os.environ["SSO_SUBJECT"] if args.action == "link" else None
                set_link(scope, args.provider, args.user, subject)
            else:
                set_policy(
                    scope, args.break_glass if args.action == "require" else None
                )
    except ManagementError as exc:
        parser.exit(1, f"{exc}\n")
    except Exception:
        parser.exit(1, "SSO operation failed. Check settings, DNS and database.\n")


if __name__ == "__main__":
    main()
