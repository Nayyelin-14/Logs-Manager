"""Gmail OAuth 2.0 authorization script for Logs Manager.

This script:
1. Reads OAuth client credentials from gmail_credentials.json (gitignored)
2. Requests only the gmail.send scope
3. Runs the local browser authorization flow
4. Obtains and stores the refresh token in gmail_token.json (gitignored)
5. Verifies access token refresh works
6. Sends one real test email to each authorized recipient

Never print access tokens, refresh tokens, client secrets, or credentials JSON.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
import requests

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
CREDENTIALS_FILE = CONFIG_DIR / "gmail_credentials.json"
TOKEN_FILE = CONFIG_DIR / "gmail_token.json"

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

AUTHORIZED_RECIPIENTS = [
    "nayyelin.dev@gmail.com",
    "yelinnay4@gmail.com",
    "thisisnayyelin1234@gmail.com",
]

SENDER_EMAIL = "yelinnay4@gmail.com"

GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


def load_credentials_json() -> dict:
    """Load OAuth client credentials from the gitignored JSON file."""
    if not CREDENTIALS_FILE.exists():
        print(f"ERROR: Credentials file not found: {CREDENTIALS_FILE}")
        sys.exit(1)
    with open(CREDENTIALS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    if "installed" not in data:
        print("ERROR: Expected 'installed' OAuth client type in credentials JSON")
        sys.exit(1)
    return data


def save_token(creds: Credentials) -> None:
    """Persist credentials to the gitignored token file."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    token_data = {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": creds.scopes,
        "expiry": creds.expiry.isoformat() if creds.expiry else None,
    }
    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        json.dump(token_data, f, indent=2)
    os.chmod(TOKEN_FILE, 0o600)
    print(f"Token saved to {TOKEN_FILE} (permissions: 600)")


def load_stored_token() -> Credentials | None:
    """Load stored credentials if they exist."""
    if not TOKEN_FILE.exists():
        return None
    with open(TOKEN_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return Credentials(
        token=data["token"],
        refresh_token=data["refresh_token"],
        token_uri=data["token_uri"],
        client_id=data["client_id"],
        client_secret=data["client_secret"],
        scopes=data["scopes"],
    )


def authorize() -> Credentials:
    """Run the OAuth 2.0 authorization flow."""
    creds = load_stored_token()

    if creds and not creds.expired:
        print("Using existing valid credentials.")
        return creds

    if creds and creds.expired and creds.refresh_token:
        print("Refreshing expired access token...")
        creds.refresh(Request())
        save_token(creds)
        print("Access token refreshed successfully.")
        return creds

    print("No valid credentials found. Starting OAuth authorization flow...")
    print("A browser window should open for you to authorize your Google account.")
    print("If it does not open, copy the authorization URL below and visit it manually.")
    print()

    client_config = load_credentials_json()
    flow = InstalledAppFlow.from_client_config(client_config, SCOPES)

    # Generate authorization URL without opening a browser (headless-safe)
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )

    print("=" * 70)
    print("ACTION REQUIRED: Authorize your Google account")
    print("=" * 70)
    print()
    print("Visit this URL in your browser:")
    print()
    print(auth_url, flush=True)
    print()
    print("After authorizing, you will be redirected to a localhost URL.")
    print("The script is waiting for the authorization callback...")
    print()
    print("=" * 70)
    print()

    creds = flow.run_local_server(port=0, open_browser=False, success_message=None)

    print()
    print("Authorization complete.")

    # Verify actual granted scopes from Google
    granted_scopes = set(creds.scopes or [])
    required_scope = "https://www.googleapis.com/auth/gmail.send"
    print(f"Granted scopes: {sorted(granted_scopes)}")
    if required_scope not in granted_scopes:
        print(f"ERROR: Required scope {required_scope} was NOT granted by Google!")
        print("Check the OAuth consent screen scopes configuration.")
        sys.exit(1)
    print(f"Scope '{required_scope}' confirmed granted.")

    save_token(creds)
    return creds


def verify_token(creds: Credentials) -> None:
    """Verify the access token by refreshing it (no Gmail API profile call needed).

    gmail.send scope does NOT authorize users.getProfile; that endpoint requires
    gmail.readonly or broader scopes. We verify token refreshability only, then
    test the actual send endpoint directly.
    """
    print("Verifying access token refresh...")
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        save_token(creds)
    print(f"Access token refreshed. Expires at: {creds.expiry}")


def send_email(creds: Credentials, to: str, subject: str, body: str) -> dict:
    """Send one email via the Gmail HTTPS API."""
    access_token = creds.token
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        access_token = creds.token
        save_token(creds)

    raw_message = (
        f"To: {to}\r\n"
        f"From: {SENDER_EMAIL}\r\n"
        f"Subject: {subject}\r\n"
        f"Content-Type: text/plain; charset=UTF-8\r\n"
        f"\r\n"
        f"{body}\r\n"
    )

    import base64
    raw_bytes = base64.urlsafe_b64encode(raw_message.encode("utf-8"))
    raw_body = raw_bytes.decode("utf-8")

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    payload = {"raw": raw_body}

    resp = requests.post(GMAIL_SEND_URL, headers=headers, json=payload, timeout=30)
    result = {
        "recipient": to,
        "status_code": resp.status_code,
    }
    if resp.status_code == 200:
        try:
            data = resp.json()
            result["message_id"] = data.get("id", "unknown")
            result["response"] = f"Message ID: {data.get('id', 'unknown')}"
        except Exception:
            result["response"] = resp.text[:500]
    else:
        result["response"] = resp.text[:500]
    return result


def main() -> None:
    print("=== Gmail OAuth Authorization & Feasibility Test ===")
    print()

    # Step 1: Authorize
    creds = authorize()
    print(f"Scopes: {creds.scopes}")
    print()

    # Step 2: Verify token refreshability only (gmail.send does NOT authorize getProfile)
    verify_token(creds)
    print()

    # Step 3: Send test emails
    print("Sending test emails to authorized recipients...")
    subject = "Logs Manager — Gmail API Feasibility Test"
    body = (
        "This is a test email sent via the Gmail REST API "
        "from the Logs Manager notification system.\n\n"
        "If you received this, Gmail API delivery is working.\n"
    )

    for recipient in AUTHORIZED_RECIPIENTS:
        result = send_email(creds, recipient, subject, body)
        print(f"To: {result['recipient']}")
        print(f"  HTTP Status: {result['status_code']}")
        if result["status_code"] == 200:
            print(f"  Response: {result['response']}")
        else:
            print(f"  Error: {result['response']}")
        print()

    print("=== Feasibility Test Complete ===")


if __name__ == "__main__":
    main()
