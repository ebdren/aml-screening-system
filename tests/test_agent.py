"""The list-fetching agent. Claude and Browser Use are replaced by stand-ins here: no key, no cost, no network."""
import json, sys, types
from pathlib import Path

import pytest

from app import agent
from app.lists import ListError, file_date_from_url, parse_eg
from test_acceptance import w  # noqa: F401

RAW = (Path(__file__).resolve().parent.parent / "data" / "eg_official_2026-11-10.xlsx").read_bytes()
FILE = "https://mlcu.org.eg/upload/uploadeditor/files/قائمة إدراج الكيانات الإرهابية والإرهابيين 10 نوفمبر 2026.xlsx"
PAGE = f'<a href="/ar/">home</a><a class="x" href="{FILE}">قائمة إدراج الكيانات الإرهابية والإرهابيين</a>'


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "BROWSER_USE_API_KEY"):
        monkeypatch.delenv(k, raising=False)


def site(monkeypatch, page=PAGE, raw=RAW):
    monkeypatch.setattr(agent, "get", lambda url, *a, **k: page.encode() if url == agent.EG_PAGE else raw)


def fake_claude(monkeypatch, n):
    seen = {}
    def create(**k):
        seen.update(k)
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="tool_use", input={"n": n})])
    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=lambda **k: types.SimpleNamespace(messages=types.SimpleNamespace(create=create))))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    return seen


def fake_browser(monkeypatch, output, status="completed"):
    """Patches httpx.Client so the browser route never touches the network.
    `output` is either an Exception (simulates a hang/failure) or a dict matching the SCHEMA,
    i.e. {"lists": [{"url": "..."}]} or the legacy {"file_url": "..."} (auto-wrapped)."""
    import httpx as _httpx
    calls = {}

    def _wrap_legacy(o):
        if isinstance(o, dict) and "lists" not in o and "file_url" in o:
            return {"lists": [{"url": o["file_url"], "title": o.get("link_text", "")}]}
        return o

    class FakeResp:
        def __init__(self, data, status_code=200):
            self._data = data
            self.status_code = status_code
            self.content = data if isinstance(data, (bytes, bytearray)) else b""
        def raise_for_status(self):
            if self.status_code >= 400:
                raise _httpx.HTTPStatusError("err", request=None, response=self)
        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def close(self): pass
        def post(self, url, **k):
            if url.endswith("/runs"):
                payload = k.get("json") or {}
                calls["task"] = payload.get("task")
                calls["max_cost_usd"] = payload.get("maxCostUsd")
                calls["output_schema"] = payload.get("outputSchema")
                calls["model"] = payload.get("model")
                calls["proxy"] = (payload.get("browserSettings") or {}).get("proxyCountryCode")
                if isinstance(output, Exception):
                    # simulate a run that never completes — force the polling loop to time out
                    return FakeResp({"id": "r1", "workspaceId": "w1", "status": "running"})
                return FakeResp({"id": "r1", "workspaceId": "w1", "status": "completed"})
            if url.endswith("/cancel"):
                calls["cancelled"] = "r1"
                return FakeResp({})
            raise AssertionError(f"unexpected POST {url}")
        def get(self, url, **k):
            if url.endswith("/status"):
                if isinstance(output, Exception):
                    return FakeResp({"status": "running"})
                return FakeResp({"status": status})
            if "/runs/" in url and not url.endswith("/status"):
                return FakeResp({"id": "r1", "workspaceId": "w1", "status": status,
                                 "totalCostUsd": "0.02",
                                 "output": _wrap_legacy(output if isinstance(output, dict) else {})})
            if "/files" in url:
                return FakeResp({"files": []})
            raise AssertionError(f"unexpected GET {url}")

    # make the polling loop fail fast when output is an Exception
    if isinstance(output, Exception):
        ticks = {"v": 0}
        def _tick():
            ticks["v"] += 500
            return ticks["v"]
        monkeypatch.setattr("time.monotonic", _tick)
        monkeypatch.setattr("time.sleep", lambda s: None)

    monkeypatch.setattr(_httpx, "Client", FakeClient)
    monkeypatch.setenv("BROWSER_USE_API_KEY", "x")
    return calls


def test_official_file_is_read_completely():
    recs, _ = parse_eg(RAW)
    assert len(recs) == 3723 and sum(r["kind"] == "company" for r in recs) == 49
    assert sum(bool(r["id_masked"]) for r in recs) == 3639 and all(sum(c.isdigit() for c in r["id_masked"]) in (0, 4) for r in recs)
    assert file_date_from_url(FILE) == "2026-11-10"


def test_plain_code_is_enough_today(w, monkeypatch):
    site(monkeypatch)
    r = w.of.post("/api/fetch/eg").json()
    assert r["ok"] and r["count"] == 3723 and r["added"] == r["missing"] == 0 and r["steps"][0].startswith("code: found")


def test_claude_takes_over_when_the_page_changes(monkeypatch):
    site(monkeypatch, PAGE.replace("قائمة إدراج الكيانات الإرهابية والإرهابيين", "النسخة الأخيرة"))
    seen = fake_claude(monkeypatch, 1)
    raw, url, steps = agent.fetch_eg()
    assert raw == RAW and steps[-1].startswith("claude: found") and "tools" in seen


def test_browser_agent_returns_only_a_link_and_has_a_cost_cap(monkeypatch):
    site(monkeypatch)
    calls = fake_browser(monkeypatch, {"file_url": FILE, "link_text": "x"})
    raw, url, steps = agent.fetch_eg("agent")
    assert raw == RAW and calls["max_cost_usd"] == 0.5 and calls["output_schema"] == agent.SCHEMA


def test_browser_run_is_cancelled_when_it_hangs(monkeypatch):
    site(monkeypatch)
    calls = fake_browser(monkeypatch, TimeoutError())
    with pytest.raises(ListError):
        agent.fetch_eg("agent")
    assert calls["cancelled"] == "r1"


@pytest.mark.parametrize("bad", ["https://evil.example/upload/a.xlsx", "http://mlcu.org.eg/upload/a.xlsx", "https://mlcu.org.eg.evil.example/upload/a.xlsx",
                                 "https://mlcu.org.eg@evil.example/upload/a.xlsx", "https://mlcu.org.eg/upload/../a.xlsx", "https://mlcu.org.eg/upload/a.exe", "file:///etc/passwd", ""])
def test_agent_cannot_bring_a_file_from_anywhere_else(w, monkeypatch, bad):
    site(monkeypatch)
    fake_browser(monkeypatch, {"file_url": bad, "link_text": "x"})
    before = w.svc.db.all("SELECT * FROM persons")
    r = w.of.post("/api/fetch/eg?mode=agent").json()
    assert r["ok"] is False and w.svc.db.all("SELECT * FROM persons") == before and len(w.of.get("/api/errors").json()) == 1


def test_missing_keys_and_blocked_site_are_logged(w, monkeypatch):
    assert w.of.post("/api/fetch/eg?mode=agent").json()["code"] == "NO_KEYS"
    site(monkeypatch, raw=b"<html>The requested URL was rejected</html>")
    assert w.of.post("/api/fetch/eg").json()["code"] == "UNREADABLE"
    assert len(w.of.get("/api/errors").json()) == 2


def test_officer_can_upload_by_hand_and_bd_cannot(w):
    assert w.of.post("/api/upload/eg", content=RAW).json()["count"] == 3723
    assert w.of.post("/api/upload/eg", content=b"junk").json()["ok"] is False
    assert w.bd.post("/api/upload/eg", content=RAW).status_code == 403 and w.bd.post("/api/fetch/eg").status_code == 403


def test_keys_never_reach_the_screen_or_logs(w, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret-value")
    site(monkeypatch, "<a href='/upload/x.pdf'>x</a>")
    w.of.post("/api/fetch/eg")
    text = json.dumps([w.of.get(f"/api/{u}").json() for u in ("me", "errors", "audit")])
    assert "sk-secret" not in text and w.of.get("/api/me").json()["keys"]["claude"] is True


def test_every_egyptian_record_finds_itself_in_arabic(w):
    import random
    ps = w.svc.db.all("SELECT * FROM persons WHERE source='eg'")
    for p in random.Random(1).sample(ps, 250) + [p for p in ps if p["kind"] == "company"]:
        assert p["id"] in [f["person_id"] for f in w.svc.match([p["name_ar"]], "")[0]], p["list_no"]


def test_zoho_route_needs_the_secret_and_returns_result_only(w, monkeypatch):
    b = {"name": "هشام عادل وائل البرشومي", "record_id": "55"}
    assert w.of.post("/api/zoho/screen", json=b).status_code == 401
    monkeypatch.setenv("ZOHO_SHARED_SECRET", "s" * 30)
    k = {"x-aml-key": "s" * 30}
    r = w.bd.post("/api/zoho/screen", json=b, headers=k).json()
    assert r["result"] == "possible" and "candidates" not in json.dumps(r)
    assert w.bd.post("/api/zoho/screen", json=b, headers={"x-aml-key": "wrong"}).status_code == 401
    c = w.of.get("/api/cases").json()[0]
    w.of.post(f"/api/cases/{c['id']}", json={"decision": "clear", "note": "different person"})
    g = w.bd.get(f"/api/zoho/requests/{r['ref']}", headers=k).json()
    assert g["final"] == "clear" and g["waiting"] is False


def test_fast_search_gives_the_same_answer_as_comparing_everything(w):
    import csv, random
    from app.names import compare, parse
    from test_acceptance import DATA, rows
    asks = [r["typed"] for r in rows("test_name_variants.csv")] + [r["name_ar"] for r in rows("test_unlisted_customers.csv")]
    for text in random.Random(3).sample(asks, 60):
        slow = set()
        for p, names in w.svc.index():
            a = parse(text, p["kind"] == "company")
            if any(compare(a, b, pr)[0] for b, pr in names):
                slow.add(p["id"])
        assert {f["person_id"] for f in w.svc.match([text], "")[0]} == slow, text


@pytest.mark.parametrize("mode", ["auto", "agent"])
def test_refusal_by_the_site_is_respected(monkeypatch, mode):
    import io
    class Opener:
        def open(self, *a, **k):
            return io.BytesIO(b"<html><title>Request Rejected</title>The requested URL was rejected. Please consult with your administrator.</html>")
    monkeypatch.setattr(agent.urllib.request, "build_opener", lambda *a: Opener())
    seen, calls = fake_claude(monkeypatch, 0), fake_browser(monkeypatch, {"file_url": FILE, "link_text": "x"})
    with pytest.raises(ListError) as e:
        agent.fetch_eg(mode)
    assert e.value.code == "SITE_REFUSED" and not seen and not calls


def test_zoho_batch_checks_every_person(w, monkeypatch):
    monkeypatch.setenv("ZOHO_SHARED_SECRET", "s" * 30)
    k = {"x-aml-key": "s" * 30}
    go = lambda *names: w.bd.post("/api/zoho/screen-batch", headers=k, json={"record_id": "9", "people": [{"row_id": str(i), "name": n, "id_no": d} for i, (n, d) in enumerate(names)]}).json()
    good, bad = ("نورهان سامح فتحي الياقوتي", ""), ("هشام عادل وائل البرشومي", "")
    assert go(good)["overall"] == "clear"
    r = go(good, good, bad)
    assert r["overall"] == "possible" and [p["result"] for p in r["people"]] == ["clear", "clear", "possible"]
    r = go(good, ("نورهان سامح فتحي الياقوتي", "123"))
    assert r["overall"] == "manual" and r["people"][1]["error"] == "bad_nid"
    assert go()["overall"] == "manual"                       # nobody was sent, so nobody was cleared
    assert "candidates" not in json.dumps(r) and "DL-" not in json.dumps(r)
    assert w.bd.post("/api/zoho/screen-batch", json={"people": []}).status_code == 401
    st = w.bd.post("/api/zoho/status-batch", headers=k, json={"refs": ["AR-1001", "AR-9999"]}).json()
    assert len(st["people"]) == 1 and st["people"][0]["final"] == "clear"


def test_zoho_resend_keeps_decision_but_rechecks_changes(w, monkeypatch):
    monkeypatch.setenv("ZOHO_SHARED_SECRET", "s" * 30)
    def go(name, no=""):
        return w.bd.post("/api/zoho/screen-batch", headers={"x-aml-key": "s" * 30}, json={"record_id": "7", "people": [{"row_id": "a", "name": name, "id_no": no}]}).json()["people"][0]
    bad = "هشام عادل وائل البرشومي"
    first = go(bad)
    assert first["result"] == "possible" and go(bad)["ref"] == first["ref"] and len(w.cases()) == 1
    w.of.post(f"/api/cases/{w.cases()[0]['id']}", json={"decision": "clear", "note": "different person"})
    again = go(bad)
    assert again["ref"] == first["ref"] and again["result"] == "clear" and again["decided"] is True
    assert go("ماهر هشام سعيد الفنارجي")["result"] == "possible"        # the name was changed after the check
    clean = "أحمد عبد الرحمن إبراهيم الصفصافي"
    assert go(clean)["result"] == "clear"
    w.of.post("/api/scenario/good")                                      # this person is banned by the new list
    assert go(clean)["result"] == "possible"
    ok = "نورهان سامح فتحي الياقوتي"
    assert go(ok)["result"] == "clear"
    w.of.post("/api/scenario/stale")
    assert go(ok)["result"] == "manual"
