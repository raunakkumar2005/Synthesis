"""Set a new password: python -m server.reset_password someone@example.org"""
from __future__ import annotations

import getpass
import sys

from .accounts import Accounts
from .api.auth import MIN_PASSWORD
from .config import Settings
from .db import Database


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    password = getpass.getpass("New password: ")
    if len(password) < MIN_PASSWORD or password != getpass.getpass("Repeat it: "):
        print(f"The passwords must match and have at least {MIN_PASSWORD} characters.")
        return 1
    db = Database(Settings.from_env().database_path)
    found = Accounts(db).reset_password(sys.argv[1].strip().lower(), password)
    db.close()
    print("Password changed. The account was signed out everywhere." if found else "No account uses that email.")
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
