r"""Admin commands.

    .venv\Scripts\python.exe -m app.cli create-user --email you@example.com

Run from the backend folder. The password is asked for twice and never echoed.
"""

import argparse
import getpass
import sys

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select

from app.core.security import MIN_PASSWORD_LENGTH, hash_password
from app.db.session import get_sessionmaker
from app.models import User


def create_user(email: str, password: str) -> User:
    try:
        # Same rules as the login form, so every created user can log in.
        email = validate_email(email.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError as e:
        raise ValueError(f"Invalid email: {e}") from e
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    with get_sessionmaker()() as db:
        if db.scalar(select(User).where(func.lower(User.email) == email)):
            raise ValueError("A user with this email already exists")
        user = User(email=email, password_hash=hash_password(password))
        db.add(user)
        db.commit()
        return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    cu = sub.add_parser("create-user", help="Create a login for the app")
    cu.add_argument("--email", required=True)
    args = parser.parse_args(argv)

    if args.command == "create-user":
        pw = getpass.getpass("Password: ")
        if pw != getpass.getpass("Repeat password: "):
            print("Passwords do not match", file=sys.stderr)
            return 1
        try:
            user = create_user(args.email, pw)
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 1
        print(f"Created user {user.email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
