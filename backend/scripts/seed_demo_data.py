"""Idempotent demo seed for LogOps.

Creates the demo tenants, users, alert rules and (optionally) sample events.
Safe to run repeatedly: existing rows are reused and only missing pieces are
created.

Key handling
------------
``demoa`` is the machine-ingest tenant. Its stored ``api_key_hash`` is always
set to ``sha256(INGEST_API_KEY)`` so HTTP/file/syslog ingestion works right
after seeding. If ``INGEST_API_KEY`` is missing (or still looks like a
placeholder), a strong random key is generated, written to the env file this
checkout uses, and printed exactly once.

Environment
-----------
INGEST_API_KEY              machine API key for ``demoa``
INGEST_DEFAULT_TENANT       default ingest tenant (unused for the hash)
SEED_ADMIN_PASSWORD         password for the demo admin (optional)
SEED_VIEWER_A_PASSWORD      password for viewerA (optional)
SEED_VIEWER_B_PASSWORD      password for viewerB (optional)
SEED_DEMO_EVENTS            "true"/"false" - seed sample events (default true)

Never commit a real key. ``.env`` is git-ignored.
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import secrets
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from sqlalchemy import select, text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import async_session_maker  # noqa: E402
from app.core.security import PASSWORD_RESET_REQUIRED, hash_password  # noqa: E402
from app.models.alert import AlertRule  # noqa: E402
from app.models.tenant import Tenant  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.ingest_service import IngestionService  # noqa: E402

BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
ENV_CANDIDATES = (BACKEND_DIR / ".env", REPO_ROOT / ".env")

PLACEHOLDER_MARKERS = (
    "change_me",
    "changeme",
    "placeholder",
    "dev-ingest-key",
    "your_",
    "example",
    "demo-key",
)

SEED_PASSWORD_ENV_VARS = {
    "admin": "SEED_ADMIN_PASSWORD",
    "viewerA": "SEED_VIEWER_A_PASSWORD",
    "viewerB": "SEED_VIEWER_B_PASSWORD",
}


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def looks_like_placeholder(value: str | None) -> bool:
    if not value:
        return True
    lowered = value.strip().lower()
    return len(lowered) < 24 or any(marker in lowered for marker in PLACEHOLDER_MARKERS)


def write_env_value(name: str, value: str) -> pathlib.Path | None:
    """Update ``name=value`` in the first writable env file, preserving comments."""
    for candidate in ENV_CANDIDATES:
        if not candidate.exists():
            continue
        lines = candidate.read_text().splitlines()
        replaced = False
        for idx, line in enumerate(lines):
            if line.strip().startswith(f"{name}="):
                lines[idx] = f"{name}={value}"
                replaced = True
                break
        if not replaced:
            lines.append(f"{name}={value}")
        candidate.write_text("\n".join(lines) + "\n")
        return candidate
    return None


def resolve_ingest_key() -> tuple[str, bool]:
    """Return (key, generated). Reuse strong keys; generate when missing/placeholder."""
    settings = get_settings()
    configured = (os.environ.get("INGEST_API_KEY") or settings.INGEST_API_KEY or "").strip()
    if configured and not looks_like_placeholder(configured):
        return configured, False

    key = secrets.token_hex(32)
    os.environ["INGEST_API_KEY"] = key
    env_path = write_env_value("INGEST_API_KEY", key)
    if env_path:
        print(f"Generated a new INGEST_API_KEY and wrote it to {env_path}")
    else:
        print("Generated a new INGEST_API_KEY (no env file found to persist it)")
    return key, True


def resolve_seed_passwords(usernames_with_passwords: set[str]) -> dict[str, str | None]:
    """Resolve passwords.

    An explicit env password always wins. Without one, a password is generated
    only for users without usable credentials, so re-running the seed does
    not silently rotate working demo credentials.
    """
    saas_mode = os.environ.get("SAAS_MODE", "false").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    resolved: dict[str, str | None] = {}
    generated: dict[str, str] = {}
    for username, env_var in SEED_PASSWORD_ENV_VARS.items():
        value = os.environ.get(env_var)
        if value:
            resolved[username] = value
            continue
        if username in usernames_with_passwords:
            resolved[username] = None
            continue
        if saas_mode:
            raise RuntimeError(
                f"{env_var} must be set when SAAS_MODE=true; refusing to seed "
                "with a generated password."
            )
        resolved[username] = secrets.token_urlsafe(18)
        generated[username] = resolved[username]  # type: ignore[assignment]

    if generated:
        print("\n=== GENERATED SEED PASSWORDS (shown once; save them now) ===")
        for username, password in generated.items():
            print(f"  {username}: {password}")
        print("=== END GENERATED SEED PASSWORDS ===\n", flush=True)
    return resolved


def tenant_id(name: str) -> str:
    return sha256_hex(f"tenant:{name}")[:25]


async def ensure_tenant(
    session,
    name: str,
    api_key: str | None = None,
    *,
    align_hash: bool = False,
) -> tuple[Tenant, bool, str | None]:
    """Return ``(tenant, created, plaintext_key)``.

    ``align_hash`` is used for ``demoa``: its hash always tracks
    ``INGEST_API_KEY`` so machine ingestion works after every seed run.
    Other tenants keep their existing hash unless an explicit key is supplied,
    which keeps re-runs idempotent.
    """
    result = await session.execute(select(Tenant).where(Tenant.name == name))
    tenant = result.scalar_one_or_none()
    if tenant is None:
        key = api_key or secrets.token_hex(32)
        tenant = Tenant(
            id=tenant_id(name),
            name=name,
            api_key_hash=sha256_hex(key),
            is_active=True,
        )
        session.add(tenant)
        await session.flush()
        return tenant, True, key

    if align_hash and api_key:
        tenant.api_key_hash = sha256_hex(api_key)
        tenant.is_active = True
        return tenant, False, api_key
    if api_key:
        tenant.api_key_hash = sha256_hex(api_key)
        tenant.is_active = True
        return tenant, False, api_key
    return tenant, False, None


async def ensure_user(session, *, username: str, email: str, role: str, tenant, password):
    result = await session.execute(select(User).where(User.username == username))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(
            username=username,
            email=email,
            password=hash_password(password) if password else hash_password(secrets.token_urlsafe(18)),
            role=role,
            tenant=tenant,
            status="ACTIVE",
        )
        session.add(user)
        return user, True
    if password:
        user.password = hash_password(password)
    return user, False


async def ensure_rule(session, *, name: str, **fields) -> tuple[AlertRule, bool]:
    result = await session.execute(select(AlertRule).where(AlertRule.name == name))
    rule = result.scalar_one_or_none()
    if rule is not None:
        return rule, False
    rule = AlertRule(id=uuid4().hex[:25], name=name, **fields)
    session.add(rule)
    return rule, True


async def seed_events(session) -> None:
    """Seed one sample event per source, guarded by per-scenario markers."""
    existing = await session.execute(
        text(
            "SELECT DISTINCT raw->'raw'->>'scenario' FROM events "
            "WHERE raw->'raw'->>'_seed' = 'true'"
        )
    )
    seeded = {row[0] for row in existing.fetchall() if row[0]}

    now = datetime.now(timezone.utc)
    ingest = IngestionService(session)

    def iso(seconds_ago: int = 0) -> str:
        return (now - timedelta(seconds=seconds_ago)).isoformat().replace("+00:00", "Z")

    def marker(scenario: str, **extra) -> dict:
        return {"_seed": True, "scenario": scenario, **extra}

    scenarios = {
        "brute_force": {
            "tenant": "demoa",
            "source": "AD",
            "event_id": 4625,
            "event_type": "LogonFailed",
            "user": "demo\\eve",
            "host": "DC01",
            "src_ip": "203.0.113.77",
            "src_port": "49152",
            "action": "LOGIN",
            "status": "Failure",
            "severity": 7,
            "login_type": 3,
            "@timestamp": iso(60),
            "raw": marker("brute_force", index=0),
            "tags": ["demo", "seed"],
        },
        "firewall": {
            "tenant": "demoa",
            "source": "firewall",
            "event_type": "firewall_deny",
            "action": "DENY",
            "src_ip": "10.0.0.5",
            "src_port": 54321,
            "dst_ip": "8.8.8.8",
            "dst_port": 53,
            "protocol": "UDP",
            "host": "fw01",
            "rule_name": "block-dns",
            "description": "DNS query blocked",
            "severity": 6,
            "vendor": "Fortinet",
            "product": "FortiGate",
            "@timestamp": iso(25),
            "raw": marker("firewall", sample="syslog_firewall.log"),
            "tags": ["demo", "seed"],
        },
        "network": {
            "tenant": "demoa",
            "source": "network",
            "event_type": "traffic_allowed",
            "action": "ALLOW",
            "src_ip": "192.168.1.10",
            "src_port": 51515,
            "dst_ip": "1.1.1.1",
            "dst_port": 443,
            "protocol": "TCP",
            "host": "router01",
            "interface": "Gi0/1",
            "description": "outbound https",
            "severity": 3,
            "vendor": "Cisco",
            "product": "IOS",
            "@timestamp": iso(20),
            "raw": marker("network", sample="syslog_network.log"),
            "tags": ["demo", "seed"],
        },
        "api": {
            "tenant": "demoa",
            "source": "api",
            "event_type": "app_login_failed",
            "event_subtype": "wrong_password",
            "user": "svc-api",
            "src_ip": "203.0.113.40",
            "action": "LOGIN",
            "outcome": "failure",
            "description": "API login failed",
            "severity": 5,
            "@timestamp": iso(15),
            "raw": marker("api", request_id="demo-request-1"),
            "tags": ["demo", "seed"],
        },
        "crowdstrike": {
            "tenant": "demoa",
            "source": "crowdstrike",
            "event_type": "malware_detected",
            "user": "alice",
            "host": "WIN-ENG-01",
            "process": "invoice.exe",
            "src_ip": "10.0.0.42",
            "action": "alert",
            "description": "Malicious executable blocked by Falcon",
            "severity": 8,
            "vendor": "crowdstrike",
            "product": "falcon",
            "@timestamp": iso(10),
            "raw": marker(
                "crowdstrike",
                DetectName="MalwareDetected",
                FileName="invoice.exe",
            ),
            "tags": ["demo", "seed"],
        },
        "m365": {
            "tenant": "demoa",
            "source": "m365",
            "event_type": "UserLoggedIn",
            "user": "alice@example.com",
            "src_ip": "203.0.113.20",
            "action": "LOGIN",
            "outcome": "success",
            "status": "Success",
            "description": "UserLoggedIn",
            "severity": 2,
            "vendor": "microsoft",
            "product": "AzureActiveDirectory",
            "@timestamp": iso(8),
            "raw": marker(
                "m365",
                Operation="UserLoggedIn",
                Workload="AzureActiveDirectory",
            ),
            "tags": ["demo", "seed"],
        },
        "aws_createuser_demoa": {
            "tenant": "demoa",
            "source": "aws",
            "event_type": "CreateUser",
            "user": "alice",
            "src_ip": "203.0.113.10",
            "cloud": {
                "service": "iam.amazonaws.com",
                "account_id": "123456789012",
                "region": "us-east-1",
            },
            "action": "CREATE",
            "severity": 3,
            "@timestamp": iso(5),
            "raw": marker(
                "aws_createuser_demoa",
                eventName="CreateUser",
                requestParameters={"userName": "bob"},
            ),
            "tags": ["demo", "seed"],
        },
        "aws_createuser_demob": {
            "tenant": "demob",
            "source": "aws",
            "event_type": "CreateUser",
            "user": "admin",
            "cloud": {
                "service": "iam",
                "account_id": "123456789012",
                "region": "ap-southeast-1",
            },
            "action": "CREATE",
            "severity": 6,
            "@timestamp": iso(0),
            "raw": marker(
                "aws_createuser_demob",
                eventName="CreateUser",
                requestParameters={"userName": "temp-user"},
            ),
            "tags": ["demo", "seed"],
        },
    }

    for scenario, payload in scenarios.items():
        if scenario in seeded:
            print(f"  sample event '{scenario}' already exists, skipping")
            continue
        await ingest.ingest(payload, source=payload["source"], context={"tenant": payload["tenant"]})
        print(f"  seeded sample event '{scenario}'")


async def run_seed() -> None:
    ingest_key, key_generated = resolve_ingest_key()
    demob_key = os.environ.get("DEMOB_API_KEY") or None

    async with async_session_maker() as session:
        try:
            print("Seeding demo tenants...")
            demoa, demoa_created, _ = await ensure_tenant(
                session, "demoa", ingest_key, align_hash=True
            )
            demob, demob_created, demob_plaintext = await ensure_tenant(
                session, "demob", demob_key
            )
            await session.commit()

            # Passwords are resolved after we know which users already exist.
            existing_users = await session.execute(
                select(User.username, User.password).where(
                    User.username.in_(SEED_PASSWORD_ENV_VARS)
                )
            )
            usernames_with_passwords = {
                username for username, password in existing_users
                if password and password != PASSWORD_RESET_REQUIRED
            }
            passwords = resolve_seed_passwords(usernames_with_passwords)

            print("Seeding demo users...")
            created_users = []
            for spec in (
                ("admin", "admin@demo.local", "ADMIN", None),
                ("viewerA", "viewerA@demo.local", "VIEWER", "demoa"),
                ("viewerB", "viewerB@demo.local", "VIEWER", "demob"),
            ):
                username, email, role, tenant = spec
                _, created = await ensure_user(
                    session,
                    username=username,
                    email=email,
                    role=role,
                    tenant=tenant,
                    password=passwords.get(username),
                )
                created_users.append(username if created else None)
                print(f"  {username}: {'created' if created else 'already exists'}")
            await session.commit()

            print("Seeding demo alert rules...")
            rule_specs = {
                "Brute force: repeated failed logins": {
                    "description": "5+ failed logins from one src_ip within 5 minutes (all tenants)",
                    "tenant": "*",
                    "severity": "high",
                    "filter": {"outcome": "failure", "action": "login"},
                    "group_by": "src_ip",
                    "threshold": 5,
                    "window_minutes": 5,
                    "cooldown_minutes": 15,
                    "notify": {"cooldown_minutes": 15},
                    "conditions": [
                        {
                            "type": "repeated_failures",
                            "groupBy": "src_ip",
                            "threshold": 5,
                            "windowSeconds": 300,
                            "cooldownSeconds": 900,
                        }
                    ],
                },
                "CrowdStrike malware detected": {
                    "description": "CrowdStrike malware_detected with severity >= 8 (all tenants)",
                    "tenant": "*",
                    "severity": "critical",
                    "filter": {"event_type": "malware_detected", "severity_gte": 8},
                    "group_by": "src_ip",
                    "threshold": 1,
                    "window_minutes": 5,
                    "cooldown_minutes": 15,
                    "conditions": [
                        {
                            "type": "event_type",
                            "value": "malware_detected",
                            "groupBy": "src_ip",
                            "threshold": 1,
                            "windowSeconds": 300,
                            "filters": {"severity_gte": 8},
                        }
                    ],
                },
                "AWS sensitive IAM change": {
                    "description": "AWS CreateUser events (all tenants)",
                    "tenant": "*",
                    "severity": "high",
                    "filter": {"event_type": "CreateUser", "source": "aws"},
                    "group_by": "src_ip",
                    "threshold": 1,
                    "window_minutes": 5,
                    "cooldown_minutes": 15,
                    "conditions": [
                        {
                            "type": "event_type",
                            "value": "CreateUser",
                            "groupBy": "src_ip",
                            "threshold": 1,
                            "windowSeconds": 300,
                            "filters": {"source": "aws"},
                        }
                    ],
                },
            }
            for name, fields in rule_specs.items():
                _, created = await ensure_rule(session, name=name, enabled=True, **fields)
                print(f"  {name}: {'created' if created else 'already exists'}")
            await session.commit()

            seed_events_enabled = os.environ.get(
                "SEED_DEMO_EVENTS", "true"
            ).strip().lower() not in ("0", "false", "no", "off")
            if seed_events_enabled:
                print("Seeding sample events...")
                await seed_events(session)
                await session.commit()
            else:
                print("SEED_DEMO_EVENTS is disabled, skipping sample events")

            print("\n=== DEMO CREDENTIALS ===")
            if demoa_created or key_generated:
                print(f"  demoa API key: {ingest_key}")
            else:
                print("  demoa API key: unchanged (see INGEST_API_KEY in your env file)")
            if demob_created and demob_plaintext:
                print(f"  demob API key: {demob_plaintext}")
            else:
                print("  demob API key: unchanged")
            print(f"  admin: admin@demo.local / {passwords['admin'] or '<existing password unchanged>'}")
            print(f"  viewerA: viewerA@demo.local / {passwords['viewerA'] or '<existing password unchanged>'}")
            print(f"  viewerB: viewerB@demo.local / {passwords['viewerB'] or '<existing password unchanged>'}")
            print("=== END DEMO CREDENTIALS ===\n")

            print("Seed complete.")
        except Exception as exc:  # noqa: BLE001
            await session.rollback()
            print(f"Seed error: {exc}", file=sys.stderr)
            raise


def main() -> None:
    import asyncio

    asyncio.run(run_seed())


if __name__ == "__main__":
    main()
