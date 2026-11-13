from typing import Any, Dict, Optional
from app.models.enums import Source, Action
from app.parsers.helpers import (
    as_record, pick, safe_string, safe_number, safe_severity, safe_timestamp, safe_tags,
    get_firewall_event_type, map_aws_verb, map_m365_action, map_ad_event_type, map_ad_action,
    SecurityEventInput, determine_outcome, explicit_outcome,
)
from app.parsers.canonical import resolve_canonical_event_type





CROWDSTRIKE_ACTION_MAP: Dict[str, str] = {
    "quarantine": "alert",
    "blocked": "deny",
    "block": "deny",
    "detected": "alert",
    "detection": "alert",
    "prevented": "deny",
    "allowed": "allow",
    "notify": "alert",
    "": "alert",
    None: "alert",
}

# CloudTrail's ``eventSource`` is a DNS suffix (``iam.amazonaws.com``) while
# documented API payloads use a short name (``iam``). Normalize both so events
# from the API and file ingestion group under the same service.
AWS_SERVICE_ALIASES: Dict[str, str] = {
    "monitoring": "cloudwatch",
    "events": "eventbridge",
    "logs": "cloudwatch_logs",
    "email": "ses",
}


def normalize_aws_service(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    service = str(value).strip().lower()
    if service.endswith(".amazonaws.com"):
        service = service[: -len(".amazonaws.com")]
    service = service.strip(" .")
    return AWS_SERVICE_ALIASES.get(service, service) or None


def normalize_aws(event: Dict[str, Any]) -> Dict[str, Any]:
    payload = as_record(event.get("raw")) or event
    original_event_type = (
        safe_string(pick(event, ["eventType", "event_type", "eventName", "event_name"])) or
        safe_string(pick(payload, ["eventName", "event_name"]))
    )
    canonical_event_type = resolve_canonical_event_type(original_event_type, Source.AWS)
    error_code = safe_string(pick(event, ["errorCode", "error_code"])) or pick(payload, ["errorCode", "error_code"])
    cloud_service = normalize_aws_service(
        safe_string(pick(event, ["cloudService", "cloud.service"]))
        or safe_string(pick(payload, ["eventSource", "event_source"]))
    )

    status = safe_string(pick(event, ["status"])) or safe_string(pick(payload, ["errorCode"]))

    outcome = explicit_outcome(event, payload) or determine_outcome(
        event_type=original_event_type,
        canonical_event_type=canonical_event_type,
        status=status,
        action=None,
        severity=None,
        event_id=None,
        source=Source.AWS
    )

    return {
        "tenant": safe_string(pick(event, ["tenant", "Tenant"])),
        "source": Source.AWS,
        "event_type": original_event_type or "aws_event",
        "canonical_event_type": canonical_event_type,
        "original_event_type": original_event_type,
        "user": safe_string(pick(event, ["user", "username", "user_name", "userId"])) or safe_string(
            pick(payload, [
                "userIdentity.userName", "userIdentity.user_name",
                "user_identity.user_name", "user_name",
                "userIdentity.arn",
                "requestParameters.userName", "requestParameters.user_name"
            ])
        ),
        "src_ip": safe_string(pick(event, ["srcIp", "src_ip", "ip", "sourceIp", "source_ip"])) or safe_string(
            pick(payload, ["sourceIPAddress", "source_ip_address"])
        ),
        "cloud_account_id": safe_string(pick(event, [
            "cloudAccountId", "cloud.account_id", "cloud.accountId"
        ])) or safe_string(pick(payload, [
            "recipientAccountId", "recipient_account_id",
            "userIdentity.accountId", "userIdentity.account_id"
        ])),
        "cloud_region": safe_string(pick(event, ["cloudRegion", "cloud.region", "region"])) or safe_string(
            pick(payload, ["awsRegion", "aws_region", "region"])
        ),
        "cloud_service": cloud_service,
        "action": safe_string(pick(event, ["action", "Action"])).upper() if safe_string(pick(event, ["action", "Action"])) else map_aws_verb(original_event_type),
        "severity": safe_severity(pick(event, ["severity"])) or (7 if error_code else 3),
        "status": status,
        "outcome": outcome,
        "description": safe_string(pick(event, ["description", "message"])) or (error_code and f"AWS {original_event_type or 'event'} failed: {error_code}") or safe_string(pick(payload, ["eventName", "eventType"])),
        "vendor": "aws",
        "product": cloud_service,
        "raw": event,
        "timestamp": safe_timestamp(
            pick(event, ["@timestamp", "timestamp"]) or pick(payload, [
                "eventTime", "event_time", "awsEventTime", "time_created"
            ])
        ),
        "tags": safe_tags(event.get("tags")),
    }


def normalize_crowdstrike(event: Dict[str, Any]) -> Dict[str, Any]:
    payload = (
        as_record(event.get("raw")) or
        as_record(event.get("event")) or
        as_record(event.get("detect")) or
        event
    )

    original_event_type = (
        safe_string(pick(event, ["eventType", "event_type"])) or
        safe_string(pick(payload, [
            "EventType", "eventType", "DetectName", "detect_name",
            "event_simpleName", "event_simple_name"
        ])) or "crowdstrike_event"
    )

    canonical_event_type = resolve_canonical_event_type(original_event_type, Source.CROWDSTRIKE)

    raw_action = (
        safe_string(pick(event, ["action", "Action"])) or
        safe_string(pick(payload, ["action", "Action"]))
    )

    action_key = raw_action.lower() if raw_action else ""
    mapped_action = CROWDSTRIKE_ACTION_MAP.get(action_key, "alert")
    unmapped = raw_action is not None and action_key not in CROWDSTRIKE_ACTION_MAP
    sha256 = (
        safe_string(pick(event, ["sha256"])) or
        safe_string(pick(payload, ["SHA256String", "SHA256", "sha256"]))
    )
    tags = safe_tags(event.get("tags"))
    if sha256:
        # NormalizedEvent has no sha256 column; keep the hash searchable.
        tags.append(f"sha256:{sha256}")
    if unmapped:
        tags.append("action_unmapped")
    outcome = explicit_outcome(event, payload) or determine_outcome(
        event_type=original_event_type,
        canonical_event_type=canonical_event_type,
        status=None,
        action=mapped_action,
        severity=None,
        event_id=None,
        source=Source.CROWDSTRIKE,
    )

    return {
        "tenant": safe_string(pick(event, ["tenant", "Tenant"])),
        "source": Source.CROWDSTRIKE,
        "event_type": original_event_type,
        "canonical_event_type": canonical_event_type,
        "original_event_type": original_event_type,
        "event_subtype": raw_action if raw_action else None,
        "user": (
            safe_string(pick(event, ["user", "username"])) or
            safe_string(pick(payload, ["UserName", "user_name", "UserNameString"]))
        ),
        "src_ip": (
            safe_string(pick(event, ["srcIp", "src_ip", "ip"])) or
            safe_string(pick(payload, [
                "SourceIpAddress", "source_ip_address", "LocalAddressIP4", "RemoteAddressIP4"
            ])) or
            safe_string(pick(event, ["SourceIpAddress", "source_ip_address", "LocalAddressIP4", "RemoteAddressIP4"]))
        ),
        "host": (
            safe_string(pick(event, ["host", "hostname"])) or
            safe_string(pick(payload, ["ComputerName", "computer_name", "Hostname", "host.name"]))
        ),
        "process": (
            safe_string(pick(event, ["process", "processName"])) or
            safe_string(pick(payload, [
                "FileName", "file_name", "ImageFileName",
                "CommandLine", "command_line", "process_name"
            ]))
        ),
        "action": mapped_action,
        "severity": safe_severity(pick(event, ["severity"])) or safe_severity(
            pick(payload, ["Severity", "severity", "SeverityName"])
        ) or 0,
        "sha256": sha256,
        "description": (
            safe_string(pick(event, ["description", "message"])) or
            safe_string(pick(payload, [
                "DetectName", "detect_name", "Description", "description",
                "CommandLine", "command_line"
            ])) or original_event_type
        ),
        "outcome": outcome,
        "vendor": "crowdstrike",
        "product": "falcon",
        "raw": event,
        "timestamp": safe_timestamp(
            pick(event, ["@timestamp", "timestamp"]) or pick(payload, [
                "timestamp", "ProcessStartTime", "process_start_time",
                "UtcTime", "utc_time", "CreationTime", "creation_time"
            ])
        ),
        "tags": tags,
    }
