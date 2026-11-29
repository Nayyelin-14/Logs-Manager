import pytest

from app.integrations.syslog import parse_key_values, parse_syslog_message
from app.models.enums import Source
from app.parsers.router import NormalizationService


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """Syslog parsing and normalization do not require a database."""


def test_assignment_firewall_message_keeps_the_full_description():
    sample = (
        '<134>Aug 20 12:44:56 fw01 vendor=demo product=ngfw action=deny '
        'src=10.0.1.10 dst=8.8.8.8 spt=5353\n'
        'dpt=53 proto=udp msg=DNS blocked policy=Block-DNS'
    )
    parsed = parse_syslog_message(sample)
    assert parsed is not None
    assert parsed["msg"] == "DNS blocked"
    assert parsed["policy"] == "Block-DNS"
    assert parsed["dpt"] == "53"
    assert parsed["message"] == sample

    normalized = NormalizationService.normalize_event(parsed, Source.FIREWALL)
    assert normalized["description"] == "DNS blocked"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ('msg="DNS policy=test blocked" action=deny', "DNS policy=test blocked"),
        ("msg='DNS policy=test blocked' action=deny", "DNS policy=test blocked"),
        ("msg=DNS blocked", "DNS blocked"),
        ("msg= action=deny", ""),
    ],
)
def test_syslog_message_delimiters(message, expected):
    fields = parse_key_values(message)
    assert fields["msg"] == expected
    if message.endswith("action=deny"):
        assert fields["action"] == "deny"
