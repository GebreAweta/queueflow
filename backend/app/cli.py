"""QueueFlow server-side CLI for privileged platform operations.

Usage:
    python -m app.cli create-platform-admin --email admin@example.com --full-name "Platform Admin"

Security rules:
- Never accepts a plaintext password as a CLI argument.
- Reads password from PLATFORM_ADMIN_PASSWORD env var or interactive getpass prompt.
- Refuses weak or known-default passwords.
- Refuses creating an extra Super Admin when one already exists unless --additional is passed.
- Records an immutable PLATFORM_SUPER_ADMIN_BOOTSTRAPPED audit entry.
"""
import argparse
import getpass
import os
import sys

from sqlalchemy import select

from app.core.database import session_scope
from app.models.auth import User
from app.security.crypto import hash_password
from app.security.platform_rbac import PlatformRoleName
from app.services.platform_admin import (
    assign_platform_role,
    count_active_super_admins,
    ensure_platform_rbac_seeded,
    record_platform_audit,
)

DISALLOWED_PASSWORDS = frozenset({
    "change_me",
    "changeme",
    "password",
    "password123",
    "password1234",
    "admin123",
    "admin1234567",
    "queueflow123",
    "123456789012",
})


def validate_bootstrap_password(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Platform Super Admin password must be at least 12 characters long.")
    if password.strip().lower() in DISALLOWED_PASSWORDS or "change_me" in password.lower():
        raise ValueError("Password is too weak or matches a disallowed default placeholder.")


def create_platform_admin(
    *,
    email: str,
    full_name: str,
    password: str,
    additional: bool = False,
) -> dict:
    email_norm = email.strip().lower()
    if "@" not in email_norm or len(email_norm) < 5:
        raise ValueError("A valid email address is required.")
    if len(full_name.strip()) < 2:
        raise ValueError("Full name must be at least 2 characters.")
    validate_bootstrap_password(password)

    with session_scope() as db:
        ensure_platform_rbac_seeded(db)
        existing_super_count = count_active_super_admins(db)
        if existing_super_count > 0 and not additional:
            raise RuntimeError(
                "An active PLATFORM_SUPER_ADMIN already exists. "
                "Pass --additional to intentionally provision another Super Admin."
            )

        user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
        created = False
        if user:
            user.full_name = full_name.strip()
            user.password_hash = hash_password(password)
            user.is_active = True
            user.is_email_verified = True
        else:
            user = User(
                email=email_norm,
                full_name=full_name.strip(),
                password_hash=hash_password(password),
                preferred_language="en",
                is_active=True,
                is_email_verified=True,
                is_platform_admin=True,
            )
            db.add(user)
            db.flush()
            created = True

        assign_platform_role(db, user=user, role_name=PlatformRoleName.PLATFORM_SUPER_ADMIN)
        record_platform_audit(
            db,
            actor_id=user.id,
            action="PLATFORM_SUPER_ADMIN_BOOTSTRAPPED",
            target_type="user",
            target_id=user.id,
            outcome="SUCCESS",
            metadata={"email": email_norm, "created": created, "additional": additional},
        )
        return {"user_id": str(user.id), "email": email_norm, "created": created}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="QueueFlow Platform CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_create = subparsers.add_parser(
        "create-platform-admin",
        help="Provision a Platform Super Admin securely (never pass password as CLI arg).",
    )
    p_create.add_argument("--email", required=True, help="Super Admin email address")
    p_create.add_argument("--full-name", required=True, help="Super Admin display name")
    p_create.add_argument(
        "--additional",
        action="store_true",
        help="Explicitly allow creating another Super Admin when one already exists",
    )

    args = parser.parse_args(argv)

    if args.command == "create-platform-admin":
        password = os.environ.get("PLATFORM_ADMIN_PASSWORD", "")
        if not password:
            password = getpass.getpass("Enter Platform Super Admin password (>=12 chars): ")
            confirm = getpass.getpass("Confirm password: ")
            if password != confirm:
                print("Error: passwords do not match.", file=sys.stderr)
                return 2
        try:
            result = create_platform_admin(
                email=args.email,
                full_name=args.full_name,
                password=password,
                additional=args.additional,
            )
        except (ValueError, RuntimeError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        verb = "Created" if result["created"] else "Promoted"
        print(f"{verb} Platform Super Admin: {result['email']} (id={result['user_id']})")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
