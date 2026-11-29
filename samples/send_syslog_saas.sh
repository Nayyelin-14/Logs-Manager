#!/usr/bin/env bash
set -euo pipefail

# Set INGEST_API_KEY and the LMS_EMAIL / LMS_PASSWORD of a user that can read
# the key's tenant. LMS_BASE_URL defaults to the documented SaaS frontend.
python3 - "$@" <<'PY'
import argparse
import http.cookiejar
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

parser = argparse.ArgumentParser(
    description="Send firewall and router Syslog over HTTPS and verify both through search."
)
parser.add_argument(
    "--base-url", default=os.environ.get("LMS_BASE_URL", "https://logs-manager.vercel.app"),
    help="HTTPS frontend or API origin (or set LMS_BASE_URL)",
)
parser.add_argument("--ca-cert", help="PEM certificate for a local HTTPS test server")
args = parser.parse_args()

base = args.base_url.rstrip("/")
url = urllib.parse.urlsplit(base)
if url.scheme != "https" or not url.hostname or url.username or url.password or url.path or url.query or url.fragment:
    parser.error("--base-url must be an HTTPS origin")

required = ("INGEST_API_KEY", "LMS_EMAIL", "LMS_PASSWORD")
missing = [name for name in required if not os.environ.get(name)]
if missing:
    parser.error("set " + ", ".join(missing))

tls = ssl.create_default_context(cafile=args.ca_cert)
browser = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=tls),
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
)
relay = urllib.request.build_opener(urllib.request.HTTPSHandler(context=tls))


def request_json(opener, path, body=None, headers=None):
    request = urllib.request.Request(base + path, data=body, headers=headers or {})
    with opener.open(request, timeout=30) as response:
        return response.status, json.load(response)


run_id = f"syslog-{uuid.uuid4().hex}"
firewall_host = f"fw-{run_id}"
router_host = f"r-{run_id}"
expected = {firewall_host: "firewall", router_host: "network"}
stamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
lines = [
    f"<134>1 {stamp} {firewall_host} firewall - - - vendor=demo product=ngfw "
    "action=deny src=10.0.1.10 dst=8.8.8.8 spt=5353 dpt=53 proto=udp msg=DNS blocked policy=Block-DNS",
    f"<190>1 {stamp} {router_host} router - - - "
    "if=ge-0/0/1 event=link-down mac=aa:bb:cc:dd:ee:ff reason=carrier-loss",
]

print(f"Run ID: {run_id}", flush=True)
try:
    request_json(
        browser,
        "/api/auth/login",
        json.dumps({"email": os.environ["LMS_EMAIL"], "password": os.environ["LMS_PASSWORD"]}).encode(),
        {"Content-Type": "application/json"},
    )
    status, receipt = request_json(
        relay,
        "/api/ingest/syslog",
        ("\n".join(lines) + "\n").encode(),
        {"Content-Type": "text/plain; charset=utf-8", "X-API-Key": os.environ["INGEST_API_KEY"]},
    )
    if status != 202 or receipt.get("accepted") != 2 or receipt.get("rejected") != 0:
        raise SystemExit(f"Relay did not accept both lines: HTTP {status} {receipt}")
    print(f"Relay accepted 2 lines (HTTP {status}).", flush=True)

    query = urllib.parse.urlencode({"q": run_id, "limit": 20})
    for attempt in range(10):
        _, results = request_json(browser, f"/api/events?{query}")
        found = {
            row["host"]: row for row in results.get("logs", [])
            if row.get("host") in expected
            and row.get("source") == expected[row["host"]]
            and "transport=http-syslog" in (row.get("tags") or [])
        }
        if found.keys() == expected.keys():
            for host, event in found.items():
                print(f'{event["source"]} {host} tenant={event["tenant"]} event_id={event["id"]}')
            break
        if attempt < 9:
            time.sleep(1)
    else:
        raise SystemExit(f"Search did not return both relay events for {run_id}.")
except urllib.error.HTTPError as error:
    raise SystemExit(f"{error.geturl()} returned HTTP {error.code}.") from None
except (urllib.error.URLError, TimeoutError, ValueError) as error:
    raise SystemExit(f"Smoke test failed: {error}") from None
PY
