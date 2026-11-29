"""Regression tests for the prioritized LogOps fixes.

Each test exercises the same public surface the UI uses:

* ``P0-1`` - the machine key created by ``make seed`` works on ``/ingest``.
* ``P1-4`` - three API login failures create a repeated-failures alert.
* ``P1-3`` - a viewer cannot cross the tenant boundary with a tampered query.
* ``P2-1`` - vendor CamelCase event types are stored canonically and remain
  searchable by either spelling.

The suite relies on ``conftest.py``'s disposable test database (Postgres on
``TEST_DB_PORT``) and the seed script, exactly like CI does.
"""

from __future__ import annotations

import itertools
import json
import uuid
from datetime import datetime, timedelta, timezone

from conftest import (
    ADMIN_EMAIL,
    ADMIN_PASSWORD,
    DEMOB_API_KEY,
    VIEWER_A_EMAIL,
    VIEWER_A_PASSWORD,
    VIEWER_B_EMAIL,
    VIEWER_B_PASSWORD,
    login,
)

API_KEY_HEADER = "X-API-Key"


def _headers(api_key: str) -> dict:
    return {API_KEY_HEADER: api_key, "Content-Type": "application/json"}


_IP_SEQUENCE = itertools.count(10)


def _unique_ip() -> str:
    # TEST-NET-3 range; a monotonic last octet keeps the three tests in this
    # module from sharing a rule group value.
    return f"198.51.100.{next(_IP_SEQUENCE)}"


def test_seeded_ingest_key_is_accepted_and_event_type_is_canonical(
    client, seeded_api_key
):
    """A key aligned by the seed script must pass the public /ingest route."""
    key = seeded_api_key
    marker = f"regression-seed-key-{uuid.uuid4().hex[:8]}"
    src_ip = _unique_ip()

    response = client.post(
        "/ingest",
        json={
            "source": "ad",
            "event_type": "LogonFailed",
            "event_id": 4625,
            "user": marker,
            "src_ip": src_ip,
            "status": "Failure",
            "severity": 7,
            "description": marker,
        },
        headers=_headers(key),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is True
    assert body["eventId"]

    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    logs = client.get(
        "/api/events", params={"src_ip": src_ip, "q": marker, "limit": 10}
    ).json()["logs"]
    assert len(logs) == 1, logs
    event = logs[0]
    assert event["id"] == body["eventId"]
    assert event["tenant"] == "demoa"
    # Storage form is lower snake case even though the vendor sent LogonFailed.
    assert event["eventType"] == "logon_failed"

    # The Event Stream filter accepts both the canonical value and the legacy
    # vendor spelling.
    for value in ("logon_failed", "LogonFailed"):
        filtered = client.get(
            "/api/events",
            params={
                "tenant": "demoa",
                "event_type": value,
                "src_ip": src_ip,
                "q": marker,
                "limit": 10,
            },
        )
        assert filtered.status_code == 200, filtered.text
        assert [row["id"] for row in filtered.json()["logs"]] == [body["eventId"]], value


def test_three_api_login_failures_create_an_alert(client, api_key):
    """The reported case: 3 app_login_failed events from one IP -> alert."""
    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    rule_name = f"regression-api-login-{uuid.uuid4().hex[:8]}"
    src_ip = _unique_ip()

    created = client.post(
        "/api/create-alertRule",
        json={
            "name": rule_name,
            "tenant": "demoa",
            "description": "Regression: three API login failures from one IP",
            "severity": "medium",
            "conditions": [
                {
                    "type": "repeated_failures",
                    "groupBy": "src_ip",
                    "threshold": 3,
                    "windowSeconds": 300,
                }
            ],
        },
    )
    assert created.status_code == 201, created.text

    rules = client.get("/api/get-rules", params={"tenant": "demoa", "limit": 100}).json()["rules"]
    rule = next(item for item in rules if item["name"] == rule_name)
    # The API derives the evaluator type when the client omits rule_type.
    assert rule["rule_type"] == "repeated_failures"

    for index in range(3):
        response = client.post(
            "/api/ingest",
            json={
                "source": "api",
                "event_type": "app_login_failed",
                "user": f"regression-alice-{index}",
                "ip": src_ip,
                "severity": 5,
                "description": f"{rule_name} failure {index}",
            },
            headers=_headers(api_key),
        )
        assert response.status_code == 200, response.text

    alerts = client.get(
        "/api/get-alerts", params={"tenant": "demoa", "limit": 100}
    ).json()["alerts"]
    matches = [
        alert for alert in alerts if alert.get("title") == f"Alert: {rule_name}"
    ]
    assert matches, f"no alert for {src_ip}; alerts={json.dumps(alerts)[:500]}"
    alert = matches[0]
    assert alert["count"] == 3
    assert f"src_ip={src_ip}" in (alert.get("description") or "")
    assert "(3 events in 5 min)" in (alert.get("description") or "")


def test_rule_form_fields_persist_and_drive_evaluation(client, api_key):
    """Every field the rule form renders round-trips and changes detection.

    The form posts ``rule_type``, ``group_by``, ``threshold``,
    ``window_minutes``, ``cooldown_minutes``, ``notify`` and ``filter`` at the
    top level. This guards the contract the browser actually uses: those
    values must persist on create and update, and the evaluator must honour
    them instead of falling back to condition-level defaults.
    """
    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    rule_name = f"regression-rule-form-{uuid.uuid4().hex[:8]}"
    src_ip = _unique_ip()

    created = client.post(
        "/api/create-alertRule",
        json={
            "name": rule_name,
            "tenant": "demoa",
            "description": "Regression: all rule form fields",
            "severity": "high",
            "enabled": True,
            "rule_type": "repeated_failures",
            "group_by": "src_ip",
            "threshold": 3,
            "window_minutes": 5,
            "cooldown_minutes": 15,
            "notify": {
                "emails": ["qa-rule-form@example.com"],
                "cooldown_minutes": 15,
            },
            "filter": {"outcome": "failure", "action": "login"},
            "conditions": [
                {
                    "type": "repeated_failures",
                    "groupBy": "src_ip",
                    "threshold": 3,
                    "windowSeconds": 300,
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    rule_id = created.json()["createdRule"]["id"]

    rules = client.get(
        "/api/get-rules", params={"tenant": "demoa", "limit": 100}
    ).json()["rules"]
    rule = next(item for item in rules if item["id"] == rule_id)
    assert rule["rule_type"] == "repeated_failures"
    assert rule["group_by"] == "src_ip"
    assert rule["threshold"] == 3
    assert rule["window_minutes"] == 5
    assert rule["cooldown_minutes"] == 15
    assert rule["notify"]["emails"] == ["qa-rule-form@example.com"]
    assert rule["filter"] == {"outcome": "failure", "action": "login"}
    assert rule["created_by"] == ADMIN_EMAIL

    updated = client.put(
        f"/api/update-rule/{rule_id}",
        json={
            "name": f"{rule_name} edited",
            "severity": "medium",
            "threshold": 2,
            "window_minutes": 10,
            "cooldown_minutes": 5,
            "notify": {"emails": ["qa-edited@example.com"], "cooldown_minutes": 5},
        },
    )
    assert updated.status_code == 200, updated.text
    updated_rule = updated.json()["rule"]
    assert updated_rule["name"] == f"{rule_name} edited"
    assert updated_rule["severity"] == "medium"
    assert updated_rule["threshold"] == 2
    assert updated_rule["window_minutes"] == 10
    assert updated_rule["cooldown_minutes"] == 5
    assert updated_rule["notify"]["emails"] == ["qa-edited@example.com"]

    for index in range(2):
        response = client.post(
            "/api/ingest",
            json={
                "source": "ad",
                "event_type": "ad_logon_failed",
                "event_id": 4625,
                "user": f"regression-form-{index}",
                "ip": src_ip,
                "status": "Failure",
                "severity": 7,
                "description": f"{rule_name} failure {index}",
            },
            headers=_headers(api_key),
        )
        assert response.status_code == 200, response.text

    # The embedded worker evaluates on its own interval, so poll briefly
    # instead of assuming evaluation happened inside the ingest call.
    import time

    deadline = time.time() + 10
    matches = []
    while time.time() < deadline:
        alerts = client.get(
            "/api/get-alerts", params={"tenant": "demoa", "limit": 100}
        ).json()["alerts"]
        matches = [
            alert
            for alert in alerts
            if alert.get("title") == f"Alert: {rule_name} edited"
        ]
        if matches:
            break
        time.sleep(0.5)

    assert matches, f"no alert for threshold=2; alerts={json.dumps(alerts)[:500]}"
    stored_events = client.get(
        "/api/events",
        params={"tenant": "demoa", "src_ip": src_ip, "limit": 50},
    ).json()["logs"]
    matching_events = [
        event
        for event in stored_events
        if event.get("action") == "login" and event.get("outcome") == "failure"
    ]
    assert len(matching_events) >= 2, stored_events
    assert matches[0]["count"] == len(matching_events)
    assert f"src_ip={src_ip}" in (matches[0].get("description") or "")


def test_firewall_ingest_persists_the_common_schema(client, api_key):
    """Every field exposed by the firewall form reaches the stored row."""
    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    marker = f"regression-schema-{uuid.uuid4().hex[:8]}"
    src_ip = _unique_ip()
    event_ts = datetime.now(timezone.utc).isoformat()

    response = client.post(
        "/api/ingest",
        json={
            "source": "firewall",
            "event_type": "firewall_deny",
            "action": "DENY",
            "src_ip": src_ip,
            "src_port": 51413,
            "dst_ip": "10.0.0.5",
            "dst_port": 443,
            "protocol": "TCP",
            "host": "fw-regression-01",
            "severity": 8,
            "priority": 134,
            "rule_name": "regression-deny",
            "rule_id": "rule-regression-1",
            "description": marker,
            "tags": ["regression", marker],
            "timestamp": event_ts,
        },
        headers=_headers(api_key),
    )
    assert response.status_code == 200, response.text
    event_id = response.json()["eventId"]

    logs = client.get(
        "/api/events", params={"tenant": "demoa", "src_ip": src_ip, "limit": 10}
    ).json()["logs"]
    event = next(row for row in logs if row["id"] == event_id)

    assert event["eventType"] == "firewall_deny"
    assert event["action"] == "deny"
    assert event["srcIp"] == src_ip
    assert event["srcPort"] == 51413
    assert event["dstIp"] == "10.0.0.5"
    assert event["dstPort"] == 443
    assert event["protocol"] == "TCP"
    assert event["host"] == "fw-regression-01"
    assert event["severity"] == 8
    assert event["ruleName"] == "regression-deny"
    assert event["ruleId"] == "rule-regression-1"
    assert event["description"] == marker
    assert marker in event["tags"]
    assert event["timestamp"].startswith(event_ts[:19])


def test_viewer_cannot_read_another_tenant(client, api_key_demob):
    """A viewer stays inside their tenant even with a tampered query string."""
    marker = f"regression-cross-tenant-{uuid.uuid4().hex[:8]}"
    src_ip = _unique_ip()

    ingested = client.post(
        "/api/ingest",
        json={
            "source": "api",
            "event_type": "app_login_failed",
            "user": marker,
            "ip": src_ip,
            "severity": 7,
            "description": marker,
        },
        headers=_headers(api_key_demob),
    )
    assert ingested.status_code == 200, ingested.text

    login(client, VIEWER_A_EMAIL, VIEWER_A_PASSWORD)
    tampered = client.get(
        "/api/events", params={"tenant": "demob", "q": marker, "limit": 50}
    )
    assert tampered.status_code in (200, 403), tampered.text
    if tampered.status_code == 200:
        rows = tampered.json()["logs"]
        assert all(row["tenant"] != "demob" for row in rows), rows
        assert not any(marker in json.dumps(row, default=str) for row in rows), rows

    tampered_alerts = client.get("/api/get-alerts", params={"tenant": "demob", "limit": 50})
    assert tampered_alerts.status_code in (200, 403), tampered_alerts.text
    if tampered_alerts.status_code == 200:
        assert all(
            alert["tenant"] != "demob" for alert in tampered_alerts.json()["alerts"]
        )

    # The event is visible to a viewer in its own tenant, so the denial above is
    # scoping and not a missing write.
    login(client, VIEWER_B_EMAIL, VIEWER_B_PASSWORD)
    own = client.get("/api/events", params={"tenant": "demob", "q": marker, "limit": 50})
    assert own.status_code == 200, own.text
    assert any(
        marker in json.dumps(row, default=str) for row in own.json()["logs"]
    ), own.text


def test_dashboard_aggregates_and_filters_match_stored_events(client, api_key):
    """Dashboard totals and top lists must describe the same rows as /events.

    Builds a fresh, identifiable slice of activity (tenant, source, time range)
    and checks every aggregate the dashboard renders against the event API,
    which reads the stored rows directly. Also pins the admin tenant selector so
    it does not collapse to the selected tenant.
    """
    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    marker = uuid.uuid4().hex[:8]
    user = f"dashboard-user-{marker}"
    src_ip = _unique_ip()
    event_type = f"p5s6_{marker}"
    now = datetime.now(timezone.utc)
    recent = (now - timedelta(minutes=2)).replace(microsecond=0).isoformat()
    old = (now - timedelta(days=10)).replace(microsecond=0).isoformat()

    def ingest(payload, key=api_key):
        response = client.post("/api/ingest", json=payload, headers=_headers(key))
        assert response.status_code == 200, response.text

    for index in range(3):
        ingest(
            {
                "source": "api",
                "event_type": event_type,
                "user": user,
                "ip": src_ip,
                "severity": 7,
                "status": "Success",
                "timestamp": recent,
                "description": f"dashboard probe {marker} {index}",
            }
        )
    ingest(
        {
            "source": "network",
            "event_type": f"p5s6_old_{marker}",
            "user": user,
            "ip": _unique_ip(),
            "severity": 2,
            "timestamp": old,
            "description": f"dashboard old probe {marker}",
        }
    )
    ingest(
        {
            "source": "api",
            "event_type": f"p5s6_demob_{marker}",
            "user": f"dashboard-demob-{marker}",
            "severity": 4,
            "timestamp": recent,
        },
        key=DEMOB_API_KEY,
    )

    window_from = (now - timedelta(days=7)).isoformat()
    window_to = (now + timedelta(minutes=5)).isoformat()

    def event_total(**params):
        response = client.get(
            "/api/events",
            params={
                "limit": 1,
                "from": window_from,
                "to": window_to,
                **params,
            },
        )
        assert response.status_code == 200, response.text
        return response.json()["total"]

    demoa = client.get(
        "/api/dashboard", params={"tenant": "demoa", "range": "7d"}
    ).json()
    assert demoa["totalEvents"] == event_total(tenant="demoa")
    assert (
        sum(item["_count"]["id"] for item in demoa["eventsBySource"])
        == demoa["totalEvents"]
    )

    ip_entry = next(item for item in demoa["topIPs"] if item["ip"] == src_ip)
    assert ip_entry["count"] == 3
    assert event_total(tenant="demoa", src_ip=src_ip) == 3
    assert any(
        item["user"] == user and item["count"] == 3
        for item in demoa["topUsers"]
    )
    assert any(
        item["type"] == event_type and item["count"] == 3
        for item in demoa["topEventTypes"]
    )

    api_only = client.get(
        "/api/dashboard",
        params={"tenant": "demoa", "range": "7d", "source": "api"},
    ).json()
    assert api_only["totalEvents"] == event_total(tenant="demoa", source="api")
    assert (
        sum(item["_count"]["id"] for item in api_only["eventsBySource"])
        == api_only["totalEvents"]
    )
    assert all(item["source"] == "api" for item in api_only["sources"])

    demob = client.get(
        "/api/dashboard", params={"tenant": "demob", "range": "7d"}
    ).json()
    assert demob["totalEvents"] == event_total(tenant="demob")
    assert demob["totalEvents"] >= 1

    all_tenants = client.get("/api/dashboard", params={"range": "7d"}).json()
    assert all_tenants["totalEvents"] == event_total()
    assert all_tenants["totalEvents"] >= demoa["totalEvents"] + demob["totalEvents"]

    month = client.get("/api/dashboard", params={"range": "30d"}).json()
    assert month["totalEvents"] == all_tenants["totalEvents"] + 1

    # Regression: selecting a tenant used to leave only that tenant in the
    # scope selector, so an admin could not jump directly to another tenant.
    assert {"demoa", "demob"}.issubset(
        {item["tenant"] for item in demoa["tenants"]}
    )
    assert isinstance(demoa["rulesCreated"], int)

    # A tenant-bound viewer never receives the platform-wide tenant list.
    login(client, VIEWER_A_EMAIL, VIEWER_A_PASSWORD)
    viewer = client.get("/api/dashboard", params={"tenant": "demoa", "range": "7d"})
    assert viewer.status_code == 200, viewer.text
    assert [item["tenant"] for item in viewer.json()["tenants"]] == ["demoa"]


def test_https_syslog_relay_alias_ingests_and_tags_lines(client, api_key):
    """The Render-facing relay path must behave exactly like /ingest/syslog."""
    marker = f"relay-{uuid.uuid4().hex[:8]}"
    src_ip = _unique_ip()
    # Ingestion is machine-authenticated, but reading the stored rows back needs
    # an operator session; log in before querying /api/events.
    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    for path in ("/api/ingest/syslog", "/api/ingest/relay"):
        line = (
            f"<134>Nov 13 07:10:00 fw-relay {marker} "
            f"vendor=Fortinet product=FortiGate action=DENY src={src_ip} "
            f"dst=8.8.8.8 spt=44444 dpt=53 proto=UDP "
            f'msg="relay probe {marker} {path}" event=traffic'
        )
        response = client.post(
            path,
            content=line,
            headers={
                API_KEY_HEADER: api_key,
                "Content-Type": "text/plain",
            },
        )
        assert response.status_code == 202, response.text
        assert response.json()["accepted"] == 1

    events = client.get(
        "/api/events", params={"tenant": "demoa", "src_ip": src_ip, "limit": 10}
    ).json()["logs"]
    assert len(events) == 2, events
    for event in events:
        assert event["tenant"] == "demoa"
        assert event["source"] == "firewall"
        assert event["srcIp"] == src_ip
        assert "transport=http-syslog" in (event.get("tags") or [])
        assert marker in (event.get("description") or "")
