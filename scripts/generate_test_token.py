#!/usr/bin/env python3
"""Generate a test JWT token for the AI E-Commerce Assistant API.

Usage:
    python scripts/generate_test_token.py
    python scripts/generate_test_token.py --tier starter --user my_user --days 7
"""
import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


def load_secret_from_env_file() -> str:
    env_path = Path(__file__).parent.parent / ".env"
    if not env_path.exists():
        return ""
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("JWT_SECRET_KEY=") and not line.startswith("#"):
            return line.split("=", 1)[1].strip()
    return ""


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a test JWT token")
    parser.add_argument("--user", default="test_user_001", help="user_id claim")
    parser.add_argument("--tier", default="pro", choices=["free", "starter", "growth", "pro"])
    parser.add_argument("--days", type=int, default=30, help="Token validity in days")
    args = parser.parse_args()

    secret = load_secret_from_env_file() or os.environ.get("JWT_SECRET_KEY", "")
    if not secret:
        print("ERROR: JWT_SECRET_KEY not found in .env or environment", file=sys.stderr)
        sys.exit(1)

    try:
        from jose import jwt
    except ImportError:
        print("ERROR: python-jose not installed. Run: pip install python-jose[cryptography]", file=sys.stderr)
        sys.exit(1)

    now = datetime.now(timezone.utc)
    payload = {
        "user_id": args.user,
        "tier": args.tier,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=args.days)).timestamp()),
    }

    token = jwt.encode(payload, secret, algorithm="HS256")

    print(f"\nTest JWT Token")
    print(f"  user_id : {args.user}")
    print(f"  tier    : {args.tier}")
    print(f"  expires : {args.days} days from now")
    print(f"\n{token}\n")
    print("Paste this into the Bearer Token field in the test frontend.")


if __name__ == "__main__":
    main()
