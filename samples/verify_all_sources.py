#!/usr/bin/env python3
"""Ingest the seven assignment samples and verify search, alerts and isolation.

Set INGEST_API_KEY, LMS_EMAIL, LMS_PASSWORD, VIEWER_EMAIL, VIEWER_PASSWORD
and OTHER_TENANT. BASE_URL defaults to https://localhost. Use a platform admin
for LMS_EMAIL, a Viewer for the ingestion key's tenant, and a different tenant
that already has at least one event for the isolation check.

Set LMS_CA_CERT to a PEM file when the appliance uses a private CA.
This smoke test creates demo records and may trigger configured notifications.
"""

import argparse
import json
import os
import ssl
import sys
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    HTTPSHandler,
    Request,
    build_opener,
)
from uuid import uuid4


class VerificationError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise VerificationError(message)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, base, tls, *, session=False):
        self.base = base
        handlers = [HTTPSHandler(context=tls), NoRedirect()]
        if session:
            handlers.append(HTTPCookieProcessor(CookieJar()))
        self.opener = build_opener(*handlers)

    def request(self, path, *, payload=None, key=None, expected=200):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        if key is not None:
            headers["X-API-Key"] = key
        request = Request(self.base + path, data=data, headers=headers)
        try:
            response = self.opener.open(request, timeout=75)
        except HTTPError as error:
            with error:
                require(error.code == expected, f"{path}: expected HTTP {expected}, got {error.code}")
            return None
        with response:
            require(response.status == expected,
                    f"{path}: expected HTTP {expected}, got {response.status}")
            try:
                return json.load(response)
            except ValueError as error:
                raise VerificationError(f"{path}: response was not JSON") from error

    def login(self, email, password):
        result = self.request("/api/auth/login", payload={"email": email, "password": password})
        user = result.get("userData")
        require(isinstance(user, dict), "Login did not return a user")
        return user

    def events(self, **params):
        return self.request("/api/events?" + urlencode(params, doseq=True)).get("logs", [])


def sample_data(run_id, stamp, tenant):
    firewall = (
        f"<134>1 {stamp} fw01-{run_id} firewall - - - "
        "vendor=demo product=ngfw action=deny src=10.0.1.10 dst=8.8.8.8 "
        "spt=5353 dpt=53 proto=udp msg=DNS blocked policy=Block-DNS"
    )
    router = (
        f"<190>1 {stamp} r1-{run_id} router - - - "
        "if=ge-0/0/1 event=link-down mac=aa:bb:cc:dd:ee:ff reason=carrier-loss"
    )
    syslog = {"firewall": firewall, "network": router}
    # AWS and M365 don't map a top-level host. Tag their searchable user field
    # and retain the assignment usernames in the original payload.
    events = {
        "api": {
            "event_type": "app_login_failed", "user": "alice", "ip": "203.0.113.7",
            "reason": "wrong_password", "host": run_id,
        },
        "crowdstrike": {
            "event_type": "malware_detected", "host": f"WIN10-01-{run_id}",
            "process": "powershell.exe", "severity": 8, "sha256": "abc...", "action": "quarantine",
        },
        "aws": {
            "cloud": {"service": "iam", "account_id": "123456789012", "region": "ap-southeast-1"},
            "event_type": "CreateUser", "user": f"admin-{run_id}", "assignment_user": "admin",
            "raw": {"eventName": "CreateUser", "requestParameters": {"userName": "temp-user"}},
        },
        "m365": {
            "event_type": "UserLoggedIn", "user": f"bob+{run_id}@demo.local",
            "assignment_user": "bob@demo.local", "ip": "198.51.100.23",
            "status": "Success", "workload": "Exchange",
        },
        "ad": {
            "event_id": 4625, "event_type": "LogonFailed", "user": r"demo\eve",
            "host": f"DC01-{run_id}", "ip": "203.0.113.77", "logon_type": 3,
        },
    }
    for source, event in events.items():
        event.update(source=source, tenant=tenant, run_id=run_id, **{"@timestamp": stamp})
    expected = {
        "firewall": {
            "eventType": "firewall_deny", "action": "deny", "srcIp": "10.0.1.10",
            "dstIp": "8.8.8.8", "srcPort": 5353, "dstPort": 53, "protocol": "udp",
            "ruleName": "Block-DNS", "description": "DNS blocked",
        },
        "network": {"eventType": "link_down"},
        "api": {"eventType": "app_login_failed", "user": "alice", "srcIp": "203.0.113.7", "action": "login"},
        "crowdstrike": {"eventType": "malware_detected", "action": "alert", "process": "powershell.exe"},
        "aws": {
            "eventType": "create_user", "user": f"admin-{run_id}", "action": "create",
            "cloudAccountId": "123456789012", "cloudRegion": "ap-southeast-1", "cloudService": "iam",
        },
        "m365": {
            "eventType": "user_logged_in", "user": f"bob+{run_id}@demo.local",
            "srcIp": "198.51.100.23", "action": "login",
        },
        "ad": {
            "eventType": "logon_failed", "user": r"demo\eve", "srcIp": "203.0.113.77",
            "action": "login", "eventId": 4625, "logonType": 3,
        },
    }
    return syslog, events, expected


def verify_source(source, rows, tenant, stamp, syslog, events, expected):
    matches = [row for row in rows if row.get("source") == source]
    require(len(matches) == 1, f"expected one matching record, got {len(matches)}")
    row = matches[0]
    fields = dict.fromkeys(("user", "srcIp", "dstIp", "srcPort", "dstPort", "action"))
    fields.update(source=source, tenant=tenant, **expected[source])
    for key, value in fields.items():
        require(key in row and row[key] == value, f"{key}: expected {value!r}, got {row.get(key)!r}")
    timestamp = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
    require(timestamp == datetime.fromisoformat(stamp), "event timestamp differs from the sent time")
    age = (datetime.now(timezone.utc) - timestamp).total_seconds()
    require(-30 <= age <= 300, f"event timestamp is not current ({age:.0f}s old)")

    raw = row.get("raw")
    require(isinstance(raw, dict), "raw payload missing")
    if source in syslog:
        require(raw.get("message") == syslog[source], "original Syslog line was changed")
        require("transport=http-syslog" in row.get("tags", []), "relay transport tag missing")
    else:
        for key, value in events[source].items():
            # The JSON route carries tenant and source separately as trusted context.
            if key not in ("source", "tenant"):
                require(key in raw and raw[key] == value, f"raw payload differs at {key}")


def verify_alert(machine, admin, tenant, key):
    token = uuid4().hex
    ip = f"2001:db8:{token[:4]}:{token[4:8]}:{token[8:12]}:{token[12:16]}:{token[16:20]}:{token[20:24]}"
    for attempt in range(5):
        event = {
            "source": "api", "tenant": tenant, "event_type": "app_login_failed",
            "ip": ip, "user": "acceptance-check", "reason": f"verification-{attempt}",
            "@timestamp": datetime.now(timezone.utc).isoformat(),
        }
        response = machine.request("/api/ingest", payload=event, key=key)
        require(response.get("ingested") == 1, f"failed-login event {attempt + 1} was not accepted")
    cursor = None
    matches = []
    while True:
        params = {"tenant": tenant, "status": "open", "search": ip, "limit": 100}
        if cursor:
            params["cursor"] = cursor
        response = admin.request("/api/get-alerts?" + urlencode(params))
        matches.extend(
            alert for alert in response.get("alerts", [])
            if alert.get("tenant") == tenant and alert.get("status") == "open"
            and (alert.get("dedupeKey") or "").endswith(":" + ip)
        )
        next_cursor = response.get("newCursor")
        if not next_cursor:
            break
        require(next_cursor != cursor, "alert pagination did not advance")
        cursor = next_cursor
    require(len(matches) == 1, f"expected one open alert for {ip}, got {len(matches)}")
    require(matches[0].get("count", 0) >= 5, "alert count is below five")
    return f"1 open alert, count {matches[0]['count']}"


def print_report(run_id, results):
    print(f"\nRun ID: {run_id}")
    width = max(len("Check"), *(len(label) for label, _, _ in results))
    print(f"{'Check':<{width}}  Result  Details")
    print(f"{'-' * width}  ------  -------")
    for label, passed, detail in results:
        print(f"{label:<{width}}  {'PASS' if passed else 'FAIL':6}  {detail}")
    return 0 if all(passed for _, passed, _ in results) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.parse_args()

    results = []
    run_id = "verify-" + uuid4().hex[:16]

    def check(label, operation):
        try:
            result = operation()
        except (VerificationError, URLError, OSError, ValueError, TypeError, KeyError) as error:
            results.append((label, False, str(error)))
            return None
        results.append((label, True, result if isinstance(result, str) else ""))
        return result

    def setup():
        names = ("INGEST_API_KEY", "LMS_EMAIL", "LMS_PASSWORD", "VIEWER_EMAIL", "VIEWER_PASSWORD", "OTHER_TENANT")
        missing = [name for name in names if not os.environ.get(name)]
        require(not missing, "set " + ", ".join(missing))
        base = os.environ.get("BASE_URL", "https://localhost").rstrip("/")
        url = urlsplit(base)
        require(url.scheme == "https" and url.hostname and not any(
            (url.username, url.password, url.path, url.query, url.fragment)
        ), "BASE_URL must be an HTTPS origin")
        tls = ssl.create_default_context(cafile=os.environ.get("LMS_CA_CERT") or None)
        return Client(base, tls), Client(base, tls, session=True), Client(base, tls, session=True)

    clients = check("Configuration", setup)
    if clients is None:
        return print_report(run_id, results)
    machine, admin, viewer = clients
    key = os.environ["INGEST_API_KEY"]
    other_tenant = os.environ["OTHER_TENANT"].strip().lower()

    def authenticate():
        operator = admin.login(os.environ["LMS_EMAIL"], os.environ["LMS_PASSWORD"])
        guest = viewer.login(os.environ["VIEWER_EMAIL"], os.environ["VIEWER_PASSWORD"])
        require(operator.get("role") == "ADMIN" and not operator.get("tenant"), "LMS_EMAIL must be a platform admin")
        tenant = guest.get("tenant")
        require(guest.get("role") == "VIEWER" and tenant and tenant != other_tenant,
                "Viewer needs its own tenant distinct from OTHER_TENANT")
        return (tenant,)

    identity = check("Admin and Viewer login", authenticate)
    if identity is None:
        return print_report(run_id, results)
    (tenant,) = identity
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    syslog, events, expected = sample_data(run_id, stamp, tenant)

    def send_samples():
        receipt = machine.request(
            "/api/ingest/syslog", payload={"tenant": tenant, "lines": list(syslog.values())},
            key=key, expected=202,
        )
        require(receipt.get("accepted") == 2 and receipt.get("rejected") == 0,
                "relay did not accept both Syslog lines")
        for source, event in events.items():
            receipt = machine.request("/api/ingest", payload=event, key=key)
            require(receipt.get("ingested") == 1, f"JSON ingest did not accept {source}")

    check("Send all samples", send_samples)
    rows = check("Search by run ID", lambda: admin.events(q=run_id, tenant=tenant, limit=20))
    for source in expected:
        check(source, lambda: verify_source(source, rows or [], tenant, stamp, syslog, events, expected))
    check("5 failures → 1 alert", lambda: verify_alert(machine, admin, tenant, key))
    check("Bad API key → 401", lambda: machine.request(
        "/api/ingest", payload=events["api"], key=uuid4().hex, expected=401
    ))
    check("Wrong tenant → 403", lambda: machine.request(
        "/api/ingest", payload={**events["api"], "tenant": other_tenant}, key=key, expected=403
    ))

    def isolation():
        foreign = admin.events(tenant=other_tenant, limit=1)
        require(foreign and foreign[0].get("tenant") == other_tenant,
                "OTHER_TENANT needs a real event visible to the platform admin")
        visible = viewer.events(tenant=other_tenant, q=run_id, limit=20)
        require(visible and all(row["tenant"] == tenant for row in visible),
                "Viewer search did not stay in its own tenant")
        viewer.request("/api/events/" + foreign[0]["id"], expected=404)
        return "Viewer sees its own run and receives 404 for a confirmed foreign event"

    check("Viewer tenant isolation", isolation)
    return print_report(run_id, results)


if __name__ == "__main__":
    sys.exit(main())
