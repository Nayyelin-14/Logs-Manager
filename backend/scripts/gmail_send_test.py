"""Direct Gmail API send test using the existing refresh token."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

BASE_DIR = Path(__file__).resolve().parent.parent
TOKEN_FILE = BASE_DIR / "config" / "gmail_token.json"
CREDENTIALS_FILE = BASE_DIR / "config" / "gmail_credentials.json"

SENDER_EMAIL = "yelinnay4@gmail.com"
RECIPIENTS = [
    "nayyelin.dev@gmail.com",
    "yelinnay4@gmail.com",
    "thisisnayyelin1234@gmail.com",
]
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


def main() -> None:
    token_data = json.load(open(TOKEN_FILE))
    creds_data = json.load(open(CREDENTIALS_FILE))

    creds = Credentials(
        token=token_data.get("token", ""),
        refresh_token=token_data.get("refresh_token", ""),
        token_uri=creds_data["installed"]["token_uri"],
        client_id=token_data["client_id"],
        client_secret=creds_data["installed"]["client_secret"],
        scopes=token_data.get("scopes", []),
    )

    # Refresh to get a fresh access token
    creds.refresh(Request())
    access_token = creds.token

    print(f"Request URL: {GMAIL_SEND_URL}")
    print(f"Using access token (length {len(access_token)})")
    print(f"Token scopes: {creds.scopes}")
    print()

    # Build raw email and send to each recipient
    for recipient in RECIPIENTS:
        raw_message = (
            f"To: {recipient}\r\n"
            f"From: {SENDER_EMAIL}\r\n"
            f"Subject: Gmail API Direct Test\r\n"
            f"Content-Type: text/plain; charset=UTF-8\r\n"
            f"\r\n"
            f"This is a direct Gmail API test email.\r\n"
        )
        raw_body = base64.urlsafe_b64encode(raw_message.encode("utf-8")).decode("utf-8")

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        payload = {"raw": raw_body}

        resp = requests.post(
            GMAIL_SEND_URL,
            headers=headers,
            json=payload,
            timeout=30,
        )

        print(f"To: {recipient}")
        print(f"  HTTP Status: {resp.status_code}")
        if resp.status_code == 200:
            data = resp.json()
            print(f"  Provider Message ID: {data.get('id')}")
            print(f"  Status: SUCCESS")
        else:
            print(f"  Response: {resp.text[:500]}")
        print()


if __name__ == "__main__":
    main()
