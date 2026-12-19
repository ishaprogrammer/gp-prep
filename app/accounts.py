"""Login accounts. They are kept in accounts.json in the project folder, which is never in git.

Add an account, or change its password (it asks for the password):
    python -m app.accounts kdsingh "KD Singh"
Add --sample to open the dashboard with invented results, for a demonstration.
"""

import hashlib
import hmac
import json
import secrets
import sys
import time
from getpass import getpass

from app.config import BASE_DIR

ACCOUNTS_FILE = BASE_DIR.parent / "accounts.json"
MIN_PASSWORD = 10
MAX_TRIES = 10  # wrong passwords from one address
WAIT_SECONDS = 300

_wrong: dict[str, list[float]] = {}


def load_accounts() -> dict[str, dict]:
    if not ACCOUNTS_FILE.exists():
        return {}
    return json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))


def _scramble(password: str, salt: str) -> str:
    """One-way: the password cannot be read back from the result."""
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def check_password(username: str, password: str) -> dict | None:
    """The account, or None if the username or the password is wrong."""
    account = load_accounts().get(username)
    # an unknown username takes just as long, so nobody can find out which usernames exist
    result = _scramble(password, account["salt"] if account else "00" * 16)
    if account and hmac.compare_digest(result, account["password"]):
        return {"username": username, "name": account["name"], "sample": account["sample"]}
    return None


def too_many_tries(address: str) -> bool:
    recent = [t for t in _wrong.get(address, []) if time.monotonic() - t < WAIT_SECONDS]
    if recent:
        _wrong[address] = recent
    else:
        _wrong.pop(address, None)
    return len(recent) >= MAX_TRIES


def note_wrong_try(address: str) -> None:
    while len(_wrong) >= 1000:
        _wrong.pop(next(iter(_wrong)), None)
    _wrong.setdefault(address, []).append(time.monotonic())


def save_account(username: str, name: str, password: str, sample: bool) -> None:
    accounts = load_accounts()
    salt = secrets.token_hex(16)
    accounts[username.strip().lower()] = {"name": name, "sample": sample, "salt": salt, "password": _scramble(password, salt)}
    ACCOUNTS_FILE.touch(mode=0o600)
    ACCOUNTS_FILE.write_text(json.dumps(accounts, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--sample"]
    if len(args) != 2:
        sys.exit('Use: python -m app.accounts <username> "<name>" [--sample]')
    first = getpass(f"New password for {args[0]}: ")
    if len(first) < MIN_PASSWORD:
        sys.exit(f"Not saved. Use at least {MIN_PASSWORD} characters.")
    if first != getpass("Type it again: "):
        sys.exit("Not saved. The two passwords are different.")
    save_account(args[0], args[1], first, "--sample" in sys.argv)
    print(f"Saved. {args[1]} can now log in as {args[0].strip().lower()}.")
