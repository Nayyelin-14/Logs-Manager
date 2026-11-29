"""Investigate the actual Gmail OAuth access token via Google's tokeninfo endpoint."""

from __future__ import annotations

import json
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
TOKEN_FILE = BASE_DIR / "config" / "gmail_token.json"
CREDENTIALS_FILE = BASE_DIR / "config" / "gmail_credentials.json"


def load_json(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main() -> None:
    # 1. Load stored token and credentials (no secrets printed)
    token_data = load_json(TOKEN_FILE)
    creds_data = load_json(CREDENTIALS_FILE)

    stored_refresh_token = token_data.get("refresh_token", "")
    stored_client_id = token_data.get("client_id", "")
    creds_client_id = creds_data.get("installed", {}).get("client_id", "")

    print(f"Token client ID matches credentials client ID: {stored_client_id == creds_client_id}")
    print(f"Stored refresh token present: {bool(stored_refresh_token)}")
    print(f"Stored scopes: {token_data.get('scopes')}")
    print()

    # 2. Inspect actual access token via Google's tokeninfo endpoint
    # We need to refresh first to get a valid access token
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = Credentials(
        token=token_data.get("token", ""),
        refresh_token=stored_refresh_token,
        token_uri=creds_data.get("installed", {}).get("token_uri"),
        client_id=stored_client_id,
        client_secret=creds_data.get("installed", {}).get("client_secret", ""),
        scopes=token_data.get("scopes", []),
    )

    # Refresh to get a fresh access token
    creds.refresh(Request())
    access_token = creds.token

    print(f"Access token length: {len(access_token)}")
    print()

    # 3. Inspect actual granted scopes via tokeninfo
    resp = requests.get(
        "https://oauth2.googleapis.com/tokeninfo",
        params={"access_token": access_token},
        timeout=30,
    )
    print(f"Tokeninfo HTTP status: {resp.status_code}")
    if resp.status_code == 200:
        info = resp.json()
        actual_scopes = info.get("scope", "")
        print(f"Actual granted scopes: {actual_scopes}")
        print(f"Scope list: {actual_scopes.split()}")
        print(f"Expires at: {info.get('expires_in')} seconds remaining")
        print(f"Audience (client ID): {info.get('aud')}")
        print(f"Authorized party: {info.get('azp')}")
        print()
        print(f"creds.scopes reports: {creds.scopes}")
        print(f"creds.granted_scopes reports: {creds.granted_scopes}")
        print()
        has_gmail_send = "https://www.googleapis.com/auth/gmail.send" in actual_scopes.split()
        print(f"gmail.send in ACTUAL granted scopes: {has_gmail_send}")
    else:
        print(f"Tokeninfo error: {resp.text[:500]}")


if __name__ == "__main__":
    main()
