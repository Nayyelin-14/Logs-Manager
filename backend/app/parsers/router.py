from typing import Optional
from app.models.enums import Source
from app.parsers.canonical import infer_source_from_event, resolve_canonical_event_type
from app.parsers.helpers import normalize_event_type_name
from app.parsers.structured import (
    normalize_syslog,
    normalize_network,
    normalize_api,
    normalize_unknown,
)
from app.parsers.cloud import normalize_aws, normalize_crowdstrike
from app.parsers.identity import normalize_ad, normalize_m365
class NormalizationService:

    @staticmethod
    def normalize_event(raw_event: dict, source: Optional[Source] = None) -> dict:

        if source is None:
            source = infer_source_from_event(raw_event)
        if source == Source.FIREWALL:
            normalized = normalize_syslog(raw_event)
        elif source == Source.NETWORK:
            normalized = normalize_network(raw_event)
        elif source == Source.API:
            normalized = normalize_api(raw_event)
        elif source == Source.CROWDSTRIKE:
            normalized = normalize_crowdstrike(raw_event)
        elif source == Source.AWS:
            normalized = normalize_aws(raw_event)
        elif source == Source.M365:
            normalized = normalize_m365(raw_event)
        elif source == Source.AD:
            normalized = normalize_ad(raw_event)
        else:
            normalized = normalize_unknown(raw_event)

        # Store event_type in one canonical form (lower snake case). Keep the
        # vendor spelling so the original value is still available for audits
        # and for rules that intentionally match a vendor-specific name.
        vendor_event_type = normalized.get("original_event_type") or normalized.get("event_type")
        normalized["original_event_type"] = vendor_event_type
        normalized["event_type"] = normalize_event_type_name(normalized.get("event_type"))
        return normalized
