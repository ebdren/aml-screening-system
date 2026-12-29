"""OpenSanctions as a second source for the Egyptian list. No network: the answers are stand-ins."""
import hashlib, json
from datetime import datetime, timedelta, timezone

import pytest

from app import agent
from app.lists import ListError
from test_acceptance import w  # noqa: F401
from test_agent import RAW

NOW = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)
URL = "https://data.opensanctions.org/artifacts/eg_terrorists/v1/list.xlsx"


def answers(monkeypatch, raw=RAW, url=URL, made=NOW - timedelta(hours=1), sha=None, issues=None, on="yes"):
    monkeypatch.setenv("OPENSANCTIONS_LICENSED", on)
    j = {"updated_at": made.strftime("%Y-%m-%dT%H:%M:%S"), "issue_levels": issues or {}, "resources": [{"name": "list.xlsx", "url": url, "checksum": sha or hashlib.sha1(raw).hexdigest()}]}
    monkeypatch.setattr(agent, "_os_get", lambda u, n: json.dumps(j).encode() if u == agent.OS_INDEX else raw)


def test_good_copy_is_accepted(monkeypatch):
    answers(monkeypatch)
    raw, url, steps = agent.fetch_opensanctions(lambda: NOW)
    assert raw == RAW and url == URL and "correct" in steps[1]


@pytest.mark.parametrize("change,code", [(dict(on=""), "OS_OFF"), (dict(made=NOW - timedelta(hours=49)), "OS_STALE"), (dict(issues={"error": 2}), "OS_STALE"),
                                         (dict(sha="0" * 40), "OS_CHANGED"), (dict(url="https://evil.example/eg_terrorists/list.xlsx"), "BAD_LINK")])
def test_bad_copy_is_refused(monkeypatch, change, code):
    answers(monkeypatch, **change)
    with pytest.raises(ListError) as e:
        agent.fetch_opensanctions(lambda: NOW)
    assert e.value.code == code
