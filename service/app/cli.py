"""Small admin CLI.

  python -m app.cli set-password admin@parking.local      # asks for the password
  python -m app.cli set-password driver@parking.local
  python -m app.cli expire-now                             # run the expiry job once

The seed users from database/seed.sql have placeholder hashes (M1), so set
their passwords once before the first login. Passwords are never stored in Git.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

import psycopg
from psycopg.rows import dict_row

from .config import load_settings
from .services import expiry, users


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("set-password", help="set the password of an existing user")
    sp.add_argument("email")
    sub.add_parser("expire-now", help="run the hold-expiry job once")
    args = parser.parse_args(argv)

    settings = load_settings()
    with psycopg.connect(settings.database_url, autocommit=True, row_factory=dict_row) as conn:
        if args.cmd == "set-password":
            password = os.environ.get("NEW_PASSWORD") or getpass.getpass(f"New password for {args.email}: ")
            if not 8 <= len(password.encode("utf-8")) <= 72:
                print("Password must be 8-72 bytes.", file=sys.stderr)
                return 2
            if not users.set_password(conn, args.email, password):
                print(f"No user with e-mail {args.email}.", file=sys.stderr)
                return 1
            print(f"Password updated for {args.email}.")
        elif args.cmd == "expire-now":
            print(expiry.run_once(conn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
