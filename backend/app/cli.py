"""Administrative CLI commands for DataSync Enterprise (OPS-04).

Usage:
    python -m app.cli bootstrap-super-admin --email admin@example.com
    python -m app.cli bootstrap-super-admin --email admin@example.com --full-name "Admin" --password-stdin

Passwords are read via hidden prompt (``getpass``) or stdin so secrets never
enter shell history. Passwords are never logged or printed.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_session_factory
from app.services.auth_service import BootstrapResult, bootstrap_super_admin


def _prompt_password() -> str:
    first = getpass.getpass("Super Admin password: ")
    second = getpass.getpass("Confirm password: ")
    if first != second:
        raise ValueError("Passwords do not match.")
    return first


def run_bootstrap_command(
    db: Session,
    *,
    email: str,
    full_name: str = "Platform Administrator",
    password: str | None = None,
) -> BootstrapResult:
    """Execute the bootstrap operation using an injected SQLAlchemy session."""

    return bootstrap_super_admin(
        db,
        email=email,
        password=password,
        full_name=full_name,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="DataSync Enterprise administrative CLI.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    bootstrap = subparsers.add_parser(
        "bootstrap-super-admin",
        help="Create or promote a global Super Admin account.",
    )
    bootstrap.add_argument("--email", required=True, help="Target user email address.")
    bootstrap.add_argument(
        "--full-name",
        default="Platform Administrator",
        help="Full name used when creating a new account.",
    )
    bootstrap.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the password from stdin instead of prompting interactively.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "bootstrap-super-admin":
        try:
            if args.password_stdin:
                password = sys.stdin.readline().rstrip("\r\n")
            else:
                password = _prompt_password()
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2

        session = get_session_factory()()
        try:
            result = run_bootstrap_command(
                session,
                email=args.email,
                full_name=args.full_name,
                password=password if password else None,
            )
        except AppError as exc:
            session.rollback()
            print(f"Error: {exc.message}", file=sys.stderr)
            for detail in exc.details:
                print(f"  - {detail.get('field', 'request')}: {detail.get('message', '')}", file=sys.stderr)
            return 1
        except Exception:
            session.rollback()
            print("Error: Failed to bootstrap Super Admin account.", file=sys.stderr)
            return 1
        finally:
            session.close()

        if result.created:
            print(f"Created Super Admin account: {result.email} (id={result.user_id})")
        elif result.promoted:
            print(f"Promoted existing user to Super Admin: {result.email} (id={result.user_id})")
        else:
            print(f"Super Admin account verified: {result.email} (id={result.user_id})")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
