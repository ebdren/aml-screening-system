"""The nine acceptance tests agreed in the Build Analysis, plus safety checks. Run: python -m pytest -v"""
import csv, json, sqlite3, time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

DATA = Path(__file__).resolve().parent.parent / "data"
rows = lambda f: list(csv.DictReader(open(DATA / f, encoding="utf-8-sig")))
H = {"x-aml": "1"}


class World:
    def __init__(self, path):
        self.app = create_app(path / "demo.db")
        self.svc = self.app.state.svc
        self.bd, self.of = self.client("bd"), self.client("officer")

    def client(self, role):
        c = TestClient(self.app, headers=H, raise_server_exceptions=False)
        c.post("/api/login", json={"role": role})
        return c

    def ask(self, name, **k):
        r = self.bd.post("/api/requests", json={"name": name, **k})
        assert r.status_code == 200, r.text
        return r.json()

    def cases(self):
        return self.of.get("/api/cases").json()


@pytest.fixture
def w(tmp_path):
    x = World(tmp_path)
    yield x
    x.svc.db.close()


def test_T1_different_spelling_is_never_clear(w):
    v = rows("test_name_variants.csv")
    assert len(v) == 100
    wrong = []
    for r in v:
        a = w.ask(r["typed"])
        d = json.loads(w.svc.db.one("SELECT detail FROM requests WHERE ref=?", a["ref"])["detail"])
        if a["result"] not in ("possible", "match") or r["list_no"] not in [c["list_no"] for c in d["candidates"]]:
            wrong.append((r["list_no"], r["typed"], a["result"]))
    assert not wrong, wrong


def test_T1b_every_listed_name_finds_itself(w):
    import random
    bad = []
    for p in random.Random(5).sample(w.svc.db.all("SELECT * FROM persons"), 400):
        found = w.svc.match([p["name_en"] or p["name_ar"]], "")[0]
        if p["id"] not in [f["person_id"] for f in found]:
            bad.append(p["name_en"])
    assert not bad, bad


@pytest.mark.parametrize("col", ["name_ar", "name_en"])
def test_T2_unlisted_customers_are_clear_and_fast(w, col):
    clear, slowest = 0, 0
    for r in rows("test_unlisted_customers.csv"):
        t = time.perf_counter()
        clear += w.ask(r[col], id_no=r["national_id"])["result"] == "clear"
        slowest = max(slowest, time.perf_counter() - t)
    print(f"\n{col}: clear {clear}/100, slowest {slowest:.2f}s")
    assert clear >= 90 and slowest < 3


def test_T3_same_name_without_id_goes_to_officer(w):
    p = next(r for r in rows("local_v1.csv") if not r["national_id_masked"])
    t = time.perf_counter()
    a = w.ask(p["name_ar"], id_no="28001019912345")
    assert a["result"] == "possible"
    assert a["ref"] in [c["subject"]["ref"] for c in w.cases()] and time.perf_counter() - t < 5


def test_T3b_visible_digits_decide_match(w):
    p = rows("local_v1.csv")[0]
    full = {r["list_no"]: r["national_id"] for r in rows("demo_full_ids.csv")}[p["list_no"]]
    assert w.ask(p["name_ar"], id_no=full)["result"] == "match"
    assert w.ask(p["name_ar"], id_no=full[:-1] + str((int(full[-1]) + 1) % 10))["result"] == "possible"


@pytest.mark.parametrize("name", ["incomplete", "broken"])
def test_T4_bad_file_changes_nothing(w, name):
    snap = lambda: (w.svc.db.all("SELECT * FROM persons"), w.svc.db.all("SELECT * FROM sources"))
    before = snap()
    r = w.of.post(f"/api/scenario/{name}").json()
    assert r["ok"] is False and snap() == before
    assert len(w.of.get("/api/errors").json()) == 1
    assert w.svc.db.error_file.read_text(encoding="utf-8").count("\n") == 1


def deals(w, code):
    return next(c for c in w.bd.get("/api/customers").json()["customers"] if c["code"] == code)


def test_T5_existing_customer_is_held_after_list_update(w):
    assert deals(w, "C-007")["flag"] == ""
    t = time.perf_counter()
    assert w.of.post("/api/scenario/good").json()["held"] == 1
    c = deals(w, "C-007")
    assert c["flag"] == "hold" and all(d["status"] == "On Hold" for d in c["deals"]) and time.perf_counter() - t < 10
    assert len({(n["team"], n["channel"]) for n in w.bd.get("/api/customers").json()["notifications"]}) == 4
    assert all(d["flag"] == "" for d in w.bd.get("/api/customers").json()["customers"] if d["code"] != "C-007")


def test_T5b_existing_customer_is_held_after_manual_ban_then_released(w):
    before = deals(w, "C-002")["deals"]
    b = {"name_ar": "مصطفي يوسف صلاح النخلاوى", "reason": "demo notice", "reference": "PP-1"}
    assert w.of.post("/api/bans", json=b).json()["held"] == 1
    assert all(d["status"] == "On Hold" for d in deals(w, "C-002")["deals"])
    c = w.cases()[0]
    assert w.of.post(f"/api/cases/{c['id']}", json={"decision": "clear", "note": "different person"}).status_code == 200
    assert deals(w, "C-002")["deals"] == before and deals(w, "C-002")["flag"] == ""


def test_T5c_confirmed_ban_stays_until_officer_acts_after_lift(w):
    w.of.post("/api/bans", json={"name_ar": "مصطفى يوسف صلاح النخلاوي", "reason": "demo notice", "reference": "PP-1"})
    w.of.post(f"/api/cases/{w.cases()[0]['id']}", json={"decision": "confirm", "note": "same person"})
    assert deals(w, "C-002")["flag"] == "blocked"
    pid = w.svc.db.one("SELECT id FROM persons WHERE source='manual'")["id"]
    assert w.of.post(f"/api/persons/{pid}/lift", json={"approve": True, "note": "lift notice"}).status_code == 200
    assert deals(w, "C-002")["flag"] == "hold"
    w.of.post(f"/api/cases/{w.cases()[0]['id']}", json={"decision": "clear", "note": "ban was lifted"})
    assert deals(w, "C-002")["flag"] == "" and all(d["status"] != "On Hold" for d in deals(w, "C-002")["deals"])


def test_T6_decision_needs_note_and_cannot_be_changed(w):
    w.ask("هشام عادل وائل البرشومي")
    c = w.cases()[0]
    url = f"/api/cases/{c['id']}"
    assert w.of.post(url, json={"decision": "confirm", "note": "  "}).json()["error"] == "need_note"
    assert w.of.post(url, json={"decision": "confirm", "note": "checked passport copy"}).status_code == 200
    assert w.of.post(url, json={"decision": "clear", "note": "changed my mind"}).status_code == 409
    e = next(a for a in w.of.get("/api/audit").json()["rows"] if a["action"] == "decided")
    d = json.loads(e["detail"])
    assert e["actor"] == "officer" and e["at"] and d["decision"] == "confirm" and d["note"] == "checked passport copy" and d["versions"]["un"]
    for q in ("UPDATE audit SET actor='x'", "DELETE FROM audit"):
        with pytest.raises(sqlite3.IntegrityError):
            w.svc.db.run(q)
    assert w.of.get("/api/audit").json()["intact"] is True


def test_T7_bd_sees_result_only(w):
    p = rows("local_v1.csv")[0]
    a = w.ask(p["name_ar"])
    assert set(a) == {"ref", "at", "name", "kind", "result", "final", "waiting"}
    assert p["list_no"] not in json.dumps(w.bd.get("/api/requests").json())
    for u in ("cases", "persons", "lists", "audit", "errors", "persons/1/history"):
        assert w.bd.get(f"/api/{u}").status_code == 403, u
    for u in ("bans", "scenario/good", "reset", "cases/1", "persons/1/lift"):
        assert w.bd.post(f"/api/{u}", json={}).status_code == 403, u
    assert w.bd.get("/api/me").json()["sources"] == []
    assert TestClient(w.app).get("/api/requests").status_code == 401


@pytest.mark.parametrize("switch", ["stale", "break"])
def test_Edge1_old_list_or_failure_is_never_clear(w, switch):
    clean = rows("test_unlisted_customers.csv")[0]["name_ar"]
    assert w.ask(clean)["result"] == "clear"
    w.of.post(f"/api/scenario/{switch}")
    assert w.ask(clean)["result"] == "manual"
    assert [e["status"] for e in w.of.get("/api/errors").json()] == ["open"]
    assert w.cases()[-1]["level"] == "manual"


def test_Edge2_company_and_foreigner_without_national_id(w):
    assert w.ask("Korea Kwangsong Trading Corp", kind="company")["result"] == "possible"
    assert w.ask("شركة النخيل الذهبي للديكور", kind="company")["result"] == "clear"
    assert w.ask("Marco Bellandi Trevisani", id_type="passport", id_no="YA1234567")["result"] == "clear"
    assert w.ask("Marco Bellandi Trevisani")["result"] == "clear"


def test_unreadable_script_is_not_clear(w):
    assert w.ask("Шамиль Измайлов")["result"] == "manual"
    assert w.ask("김 철수")["result"] == "manual"


def test_full_document_number_alone_is_enough_for_review(w):
    p = next(p for p in w.svc.db.all("SELECT * FROM persons WHERE source='un' AND docs<>'[]'")
             if 5 <= len(json.loads(p["docs"])[0]) <= 12 and json.loads(p["docs"])[0].isascii())
    assert w.ask("Totally Different Traveller", id_type="passport", id_no=json.loads(p["docs"])[0])["result"] == "possible"


def test_missing_name_waits_for_officer_before_lift(w):
    w.of.post("/api/scenario/good")
    p = w.svc.db.one("SELECT * FROM persons WHERE list_no='DL-014'")
    assert p["status"] == "lift_proposed" and w.ask(p["name_ar"])["result"] == "possible"
    assert w.of.post(f"/api/persons/{p['id']}/lift", json={"approve": True, "note": "delisting confirmed"}).status_code == 200
    assert w.ask(p["name_ar"])["result"] == "clear"


def test_live_download_failure_is_logged_and_keeps_the_list(w, monkeypatch):
    from app import lists
    def fail(*a, **k):
        raise lists.ListError("DOWNLOAD", "no network")
    monkeypatch.setattr(lists, "download_un", fail)
    assert w.of.post("/api/fetch/un").json()["code"] == "DOWNLOAD"
    assert w.svc.db.one("SELECT COUNT(*) n FROM persons WHERE source='un' AND status='active'")["n"] == 1008
    assert len(w.of.get("/api/errors").json()) == 1


def test_unexpected_crash_is_logged(w, monkeypatch):
    monkeypatch.setattr(w.svc, "audit_ok", lambda: 1 / 0)
    assert w.of.get("/api/audit").status_code == 500
    assert w.of.get("/api/errors").json()[0]["code"] == "UNEXPECTED"


def test_bad_inputs_are_explained_not_guessed(w):
    p = lambda **k: w.bd.post("/api/requests", json=k)
    assert p(name="محمد").json()["error"] == "short_name"
    assert p(name="محمد احمد علي", id_no="123").json()["error"] == "bad_nid"
    assert p(name="محمد احمد علي النجار", id_no="٢٨٠٠١٠١٩٩١٢٣٤٥").status_code == 200
    assert w.bd.post("/api/requests", json={"name": "a b"}, headers={"x-aml": "0"}).status_code == 403
