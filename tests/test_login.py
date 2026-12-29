"""Sign-in rules for the version on the internet."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app

H = {"x-aml": "1"}


def test_refuses_to_start_online_without_good_passwords(tmp_path, monkeypatch):
    monkeypatch.setenv("AML_PUBLIC", "1")
    for bd, of in (("", ""), ("short", "a" * 20), ("a" * 20, "a" * 20)):
        monkeypatch.setenv("BD_PASSWORD", bd)
        monkeypatch.setenv("OFFICER_PASSWORD", of)
        with pytest.raises(RuntimeError):
            create_app(tmp_path / "demo.db")


def test_password_sign_in(tmp_path, monkeypatch):
    monkeypatch.setenv("AML_PUBLIC", "1")
    monkeypatch.setenv("BD_PASSWORD", "b" * 20)
    monkeypatch.setenv("OFFICER_PASSWORD", "o" * 20)
    app = create_app(tmp_path / "demo.db")
    c = TestClient(app, base_url="https://testserver", headers=H)
    go = lambda r, p: c.post("/api/login", json={"role": r, "password": p})
    assert c.get("/api/mode").json() == {"password": True} and c.get("/health").status_code == 200
    assert go("officer", "").status_code == 401 and go("officer", "b" * 20).status_code == 401
    assert c.get("/api/me").status_code == 401
    r = go("officer", "o" * 20)
    assert r.status_code == 200 and all(x in r.headers["set-cookie"].lower() for x in ("secure", "httponly", "samesite=strict"))
    assert c.get("/api/me").json()["role"] == "officer"
    assert [a["action"] for a in c.get("/api/audit").json()["rows"]][:3] == ["login", "login_failed", "login_failed"]
    for _ in range(10):
        assert go("bd", "wrong").status_code == 401
    assert go("bd", "b" * 20).status_code == 429
