"""Platform-only company lifecycle commands. Accept company IDs from create."""

import argparse
import getpass

from pydantic import ValidationError

from app.db.session import get_session_factory
from app.integrations.mail import get_mailer
from app.schemas.management import CompanyInput, InviteInput
from app.services.auth_sessions import revoke_sessions
from app.services.management import (
    ManagementError,
    company_transaction,
    create_company,
    deliver,
    issue_invite,
    set_admin_mfa,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    create = commands.add_parser("create")
    create.add_argument("--name", required=True)
    create.add_argument("--slug", required=True)
    for operation in ("invite-admin", "suspend", "reactivate"):
        sub = commands.add_parser(operation)
        sub.add_argument("--tenant", required=True)
        if operation == "invite-admin":
            sub.add_argument("--email", required=True)
    policy = commands.add_parser("admin-mfa")
    policy.add_argument("--tenant", required=True)
    policy.add_argument("policy", choices=["required", "optional"])
    args = parser.parse_args()
    actor = "operator:" + getpass.getuser()
    try:
        with get_session_factory()() as session:
            if args.operation == "create":
                data = CompanyInput(name=args.name, slug=args.slug)
                print(create_company(session, data, actor))
            elif args.operation == "invite-admin":
                email = InviteInput(email=args.email).email
                with company_transaction(session, args.tenant, actor) as scope:
                    token = issue_invite(scope, email, first_admin=True)
                    slug = scope.tenant.slug
                deliver(get_mailer(), email, slug, token)
            else:
                with company_transaction(session, args.tenant, actor) as scope:
                    if args.operation == "admin-mfa":
                        set_admin_mfa(scope, args.policy == "required")
                        return
                    if args.operation == "suspend":
                        revoke_sessions(session, scope.tenant.id)
                    scope.tenant.is_active = args.operation == "reactivate"
                    scope.record("company." + args.operation, args.tenant)
    except ManagementError as exc:
        parser.exit(1, f"{exc}\n")
    except ValidationError:
        parser.exit(2, "Invalid company or email input.\n")
    except Exception:
        parser.exit(1, "Company operation failed.\n")


if __name__ == "__main__":
    main()
