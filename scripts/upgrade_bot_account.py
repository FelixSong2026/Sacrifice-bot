"""Upgrade a Lichess account to a bot account using a fresh API token."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import requests


UPGRADE_URL = "https://lichess.org/api/bot/account/upgrade"


def read_token() -> str:
    token = os.getenv("LICHESS_TOKEN")
    if token:
        return token

    env_file = Path(".env")
    if env_file.exists():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                if key.strip() == "LICHESS_TOKEN" and value.strip():
                    return value.strip().strip("'\"")

    raise RuntimeError("Set LICHESS_TOKEN or add it to .env")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm that this account should become a bot account",
    )
    args = parser.parse_args()

    if not args.yes:
        raise SystemExit(
            "Bot account upgrade is irreversible. Re-run with --yes to confirm."
        )

    token = read_token()
    response = requests.post(
        UPGRADE_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "Sacrifice-bot-upgrader/1.0",
        },
        timeout=15,
    )
    response.raise_for_status()
    print("Lichess account upgraded to bot account.")


if __name__ == "__main__":
    main()
