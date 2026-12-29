import json, os, secrets, threading, time
from datetime import datetime
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import agent
from .db import LOCK, ROOT
from .lists import ListError, file_date_from_url
from .service import MATCH, POSSIBLE, Bad, Service


def create_app(path=None):
    app = FastAPI(title="AML Screening Demo", docs_url=None, redoc_url=None, openapi_url=None)
    svc = Service(path or os.environ.get("AML_DB", ROOT / "var" / "demo.db"))
    app.state.svc = svc
    agent.load_env()
    fetching = threading.Lock()   # one download at a time; screening keeps working meanwhile

    def fetch_list(source, mode, actor):
        if not fetching.acquire(blocking=False):
            raise Bad("busy", 409)
        try:
            try:
                raw, url, steps = agent.fetch(source, mode)
            except ListError as e:
                with LOCK:
                    return svc.reject(source, e.code, str(e), actor) | {"steps": str(e).split(" | ")}
            except Exception as e:
                with LOCK:
                    return svc.reject(source, "AGENT_FAILED", type(e).__name__, actor) | {"steps": []}
            with LOCK:
                return svc.update(source, raw, actor, file_date_from_url(url) if source == "eg" else "", steps) | {"steps": steps}
        finally:
            fetching.release()
    app.state.fetch_list = fetch_list

    def daily(hour):
        done = None
        while True:
            t = datetime.now()
            if t.hour >= hour and done != t.date():
                done = t.date()
                for s in ("un", "eg"):
                    try:
                        fetch_list(s, "os" if s == "eg" and agent.connections()["opensanctions"] else "auto", "system")
                    except Exception as e:
                        with LOCK:
                            svc.db.error("daily update", "UPDATE_FAILED", f"{s}: {type(e).__name__}")
            time.sleep(60)
    if os.environ.get("DAILY_UPDATE_HOUR", "").isdigit():
        threading.Thread(target=daily, args=(int(os.environ["DAILY_UPDATE_HOUR"]) % 24,), daemon=True).start()
    sessions = {}   # token -> (role, expiry)
    # On the internet passwords are compulsory. On one laptop (127.0.0.1) the demo may stay open.
    public = bool(os.environ.get("RAILWAY_ENVIRONMENT_NAME") or os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("AML_PUBLIC"))
    passwords = {"bd": os.environ.get("BD_PASSWORD", ""), "officer": os.environ.get("OFFICER_PASSWORD", "")}
    locked = public or any(passwords.values())
    if locked and (min(map(len, passwords.values())) < 12 or passwords["bd"] == passwords["officer"]):
        raise RuntimeError("Set BD_PASSWORD and OFFICER_PASSWORD: two different passwords of 12 characters or more")
    failures = {"bd": [], "officer": []}

    @app.middleware("http")
    async def headers(req, call_next):
        try:
            r = await call_next(req)
        except Exception as e:   # nothing fails silently
            with LOCK:
                svc.db.error("app", "UNEXPECTED", f"{req.method} {req.url.path}: {type(e).__name__}: {e}")
            r = JSONResponse({"error": "unexpected"}, 500)
        r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        r.headers["X-Content-Type-Options"] = "nosniff"
        if public:
            r.headers["Strict-Transport-Security"] = "max-age=31536000"
        r.headers["X-Robots-Tag"] = "noindex, nofollow"
        r.headers["Referrer-Policy"] = "no-referrer"
        r.headers["Cache-Control"] = "no-store"
        return r

    @app.exception_handler(Bad)
    async def bad(_, e):
        return JSONResponse({"error": e.code}, e.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, e):
        return JSONResponse({"error": "bad_input"}, 422)

    def role(req: Request):
        r, until = sessions.get(req.cookies.get("aml_session", ""), (None, 0))
        if not r or until < time.time():
            raise HTTPException(401)
        if req.method != "GET" and req.headers.get("x-aml") != "1":
            raise HTTPException(403)
        return r

    def officer(r=Depends(role)):
        if r != "officer":
            raise HTTPException(403)
        return r

    class Login(BaseModel):
        role: Literal["bd", "officer"]
        password: str = Field("", max_length=200)

    @app.get("/api/mode")
    def mode():
        return {"password": locked}

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/api/login")
    def login(b: Login):
        if locked:
            now_ = time.time()
            with LOCK:
                failures[b.role] = [x for x in failures[b.role] if now_ - x < 600]
                if len(failures[b.role]) >= 10:
                    raise Bad("too_many", 429)
                if not secrets.compare_digest(b.password.encode(), passwords[b.role].encode()):
                    failures[b.role].append(now_)
                    with svc.db.tx():
                        svc.audit("system", "login_failed", b.role)
                    raise Bad("bad_password", 401)
                failures[b.role] = []
                with svc.db.tx():
                    svc.audit(b.role, "login")
        for k in [k for k, v in sessions.items() if v[1] < time.time()]:
            sessions.pop(k, None)
        t = secrets.token_urlsafe(32)
        sessions[t] = (b.role, time.time() + 8 * 3600)
        res = JSONResponse({"role": b.role})
        res.set_cookie("aml_session", t, httponly=True, samesite="strict", secure=public)
        return res

    @app.post("/api/logout")
    def logout(req: Request, r=Depends(role)):
        sessions.pop(req.cookies.get("aml_session"), None)
        return {"ok": True}

    # ---------- both roles ----------
    def bd_view(r):
        """What a BD manager may know: the result, never the reason, source or record."""
        return {k: r[k] for k in ("ref", "at", "name", "kind", "result", "final")} | {
            "waiting": bool(r["result"] != "clear" and not r["decided"])}

    REQ = """SELECT r.*, (SELECT COUNT(*) FROM cases c WHERE c.request_id=r.id AND c.status='closed') decided FROM requests r"""

    @app.get("/api/me")
    def me(r=Depends(role)):
        with LOCK:
            out = {"role": r, "stale": bool(svc.stale())}
            out["sources"] = [{k: s[k] for k in ("id", "label_ar", "label_en", "verified_at", "file_date")} for s in svc.db.all("SELECT * FROM sources")] if r == "officer" else []
            if r == "officer":
                out["open_cases"] = svc.db.one("SELECT COUNT(*) n FROM cases WHERE status='open'")["n"]
                out["open_errors"] = svc.db.one("SELECT COUNT(*) n FROM errors WHERE status='open'")["n"]
                out["lifts"] = svc.db.one("SELECT COUNT(*) n FROM persons WHERE status='lift_proposed'")["n"]
                out["keys"] = agent.connections()
                out["eg_page"] = agent.EG_PAGE
                out["broken"] = svc.db.get("break_matching") == "1"
            return out

    class Req(BaseModel):
        name: str = Field(max_length=300)
        name_alt: str = Field("", max_length=300)
        kind: str = "person"
        id_type: str = "nid"
        id_no: str = Field("", max_length=40)

    @app.post("/api/requests")
    def new_request(b: Req, r=Depends(role)):
        with LOCK:
            ref = svc.screen(b.name, b.name_alt, b.kind, b.id_type, b.id_no, actor=r)
            return bd_view(svc.db.one(REQ + " WHERE ref=?", ref))

    @app.get("/api/requests")
    def requests(r=Depends(role)):
        with LOCK:
            return [bd_view(x) for x in svc.db.all(REQ + " ORDER BY r.id DESC LIMIT 200")]

    @app.get("/api/customers")
    def customers(r=Depends(role)):
        with LOCK:
            out = svc.db.all("SELECT id,code,name_ar,name_en,flag FROM customers ORDER BY flag='' , id")
            for c in out:
                c["deals"] = svc.db.all("SELECT title,status FROM deals WHERE customer_id=?", c["id"])
            return {"customers": out, "notifications": svc.db.all("SELECT * FROM notifications ORDER BY id DESC LIMIT 40")}

    # ---------- officer only ----------
    @app.get("/api/cases")
    def cases(status: str = "open", _=Depends(officer)):
        with LOCK:
            rows = svc.db.all("SELECT * FROM cases WHERE status=? ORDER BY id " + ("ASC" if status == "open" else "DESC") + " LIMIT 200", status)
            for c in rows:
                box = json.loads(c["candidates"])
                c["why"], c["total"] = box["why"], box["total"]
                c["candidates"] = [i | {"person": svc.db.one("SELECT source,list_no,kind,name_ar,name_en,id_masked,docs,dob,nationality,status,reference FROM persons WHERE id=?", i["person_id"])} for i in box["items"]]
                c["subject"] = (svc.db.one("SELECT ref,name,name_alt,kind,id_type,id_no FROM requests WHERE id=?", c["request_id"]) if c["request_id"]
                                else svc.db.one("SELECT code ref,name_ar name,name_en name_alt,'person' kind,'nid' id_type,id_no FROM customers WHERE id=?", c["customer_id"]))
            return rows

    class Decision(BaseModel):
        decision: str
        note: str = Field("", max_length=2000)

    @app.post("/api/cases/{cid}")
    def decide(cid: int, b: Decision, r=Depends(officer)):
        with LOCK:
            svc.decide(cid, b.decision, b.note, r)
        return {"ok": True}

    @app.get("/api/persons")
    def persons(q: str = "", status: str = "", _=Depends(officer)):
        with LOCK:
            like = "%" + q.replace("%", "").replace("_", "") + "%"
            w, a = "(name_ar LIKE ? OR name_en LIKE ? OR list_no LIKE ? OR aliases LIKE ?)", [like] * 4
            if status:
                w, a = w + " AND status=?", a + [status]
            total = svc.db.one(f"SELECT COUNT(*) n FROM persons WHERE {w}", *a)["n"]
            rows = svc.db.all(f"SELECT id,source,list_no,kind,name_ar,name_en,id_masked,status,added_at,reference FROM persons WHERE {w} ORDER BY status='active', source='un', id LIMIT 60", *a)
            return {"total": total, "rows": rows}

    @app.get("/api/persons/{pid}/history")
    def history(pid: int, _=Depends(officer)):
        with LOCK:
            return svc.db.all("SELECT at,action,actor,detail FROM history WHERE person_id=? ORDER BY id", pid)

    class Ban(BaseModel):
        name_ar: str = Field("", max_length=300)
        name_en: str = Field("", max_length=300)
        id_no: str = Field("", max_length=40)
        reason: str = Field("", max_length=1000)
        reference: str = Field("", max_length=100)

    @app.post("/api/bans")
    def ban(b: Ban, r=Depends(officer)):
        with LOCK:
            return {"ok": True, "held": svc.add_ban(b.name_ar, b.name_en, b.id_no, b.reason, b.reference, r)}

    class Lift(BaseModel):
        approve: bool
        note: str = Field("", max_length=2000)

    @app.post("/api/persons/{pid}/lift")
    def lift(pid: int, b: Lift, r=Depends(officer)):
        with LOCK:
            svc.lift(pid, b.approve, b.note, r)
        return {"ok": True}

    @app.get("/api/lists")
    def lists_(_=Depends(officer)):
        with LOCK:
            return svc.db.all("SELECT id,source,at,status,count,added,changed,missing,reason FROM list_versions ORDER BY id DESC LIMIT 50")

    @app.post("/api/scenario/{name}")
    def scenario(name: str, r=Depends(officer)):
        with LOCK:
            return svc.scenario(name, r)

    @app.post("/api/fetch/{source}")
    def fetch(source: Literal["un", "eg"], mode: Literal["auto", "agent", "os"] = "auto", r=Depends(officer)):
        return fetch_list(source, mode, r)

    @app.post("/api/upload/eg")
    async def upload(req: Request, date: str = "", r=Depends(officer)):
        """The officer's way in when the official site is down or refuses the system."""
        raw = b""
        async for part in req.stream():
            raw += part
            if len(raw) > 20_000_000:
                raise Bad("too_big", 413)
        with LOCK:
            return svc.update("eg", raw, r, date if len(date) == 10 else "", ["uploaded by hand"])

    @app.post("/api/reset")
    def reset(_=Depends(officer)):
        with LOCK:
            svc.reset()
        return {"ok": True}

    @app.get("/api/audit")
    def audit(_=Depends(officer)):
        with LOCK:
            return {"intact": svc.audit_ok(), "rows": svc.db.all("SELECT id,at,actor,action,subject,detail FROM audit ORDER BY id DESC LIMIT 300")}

    @app.get("/api/errors")
    def errors(_=Depends(officer)):
        with LOCK:
            return svc.db.all("SELECT * FROM errors ORDER BY status='open' DESC, id DESC LIMIT 300")

    @app.post("/api/errors/{eid}")
    def close_error(eid: int, b: Decision, r=Depends(officer)):
        if len(b.note.strip()) < 5:
            raise Bad("need_note", 422)
        with LOCK, svc.db.tx():
            if not svc.db.one("SELECT 1 FROM errors WHERE id=? AND status='open'", eid):
                raise Bad("not_found", 404)
            svc.db.run("UPDATE errors SET status='closed', note=? WHERE id=?", b.note.strip(), eid)
            svc.audit(r, "error_closed", f"E-{eid}", note=b.note.strip())
        return {"ok": True}

    # ---------- Zoho CRM ----------
    def zoho(req: Request):
        key = os.environ.get("ZOHO_SHARED_SECRET", "")
        if len(key) < 24 or not secrets.compare_digest(req.headers.get("x-aml-key", "").encode(), key.encode()):
            raise HTTPException(401)

    class ZohoReq(Req):
        record_id: str = Field("", max_length=40)

    @app.post("/api/zoho/screen")
    def zoho_screen(b: ZohoReq, _=Depends(zoho)):
        """Called by the Zoho function when an AML Request is saved. Answers with the result only."""
        with LOCK:
            ref = svc.screen(b.name, b.name_alt, b.kind, b.id_type, b.id_no, actor="zoho")
            if b.record_id:
                with svc.db.tx():
                    svc.audit("zoho", "zoho_record", ref, note=b.record_id)
            return bd_view(svc.db.one(REQ + " WHERE ref=?", ref))

    class Person(BaseModel):
        row_id: str = Field("", max_length=40)
        name: str = Field("", max_length=300)
        kind: str = "person"
        id_type: str = "nid"
        id_no: str = Field("", max_length=40)

    class Batch(BaseModel):
        record_id: str = Field("", max_length=40)
        people: list[Person] = Field(max_length=100)

    @app.post("/api/zoho/screen-batch")
    def zoho_batch(b: Batch, _=Depends(zoho)):
        """Every person of one AML Request. The whole request is Clear only when every single person is Clear."""
        out = []
        for p in b.people:
            row = {"row_id": p.row_id, "name": p.name, "ref": "", "result": "manual", "error": "", "decided": False}
            with LOCK:
                try:
                    ref = svc.screen_once(f"{b.record_id}/{p.row_id}", p.name, p.kind, p.id_type, p.id_no, "zoho")
                    q = svc.db.one("SELECT result, final FROM requests WHERE ref=?", ref)
                    decided = bool(svc.db.one("SELECT 1 FROM cases c JOIN requests r ON r.id=c.request_id WHERE r.ref=? AND c.status='closed'", ref))
                    row |= {"ref": ref, "result": q["final"], "decided": decided}
                except Bad as e:   # a wrong number or name: this person waits until it is corrected, the others are still checked
                    row["error"] = e.code
                except Exception as e:
                    row["error"] = "unexpected"
                    svc.db.error("zoho", "UNEXPECTED", f"{type(e).__name__}: {e}")
            out.append(row)
        got = {r["result"] for r in out}
        overall = "clear" if got == {"clear"} else next((k for k in ("match", "manual", "possible") if k in got), "manual")
        with LOCK, svc.db.tx():
            svc.audit("zoho", "zoho_record", b.record_id, note=f"{len(out)} people: {overall}")
        return {"overall": overall, "count": len(out), "people": out}

    class Refs(BaseModel):
        refs: list[str] = Field(max_length=100)

    @app.post("/api/zoho/status-batch")
    def zoho_status_batch(b: Refs, _=Depends(zoho)):
        with LOCK:
            rows = [svc.db.one(REQ + " WHERE ref=?", r) for r in b.refs]
        return {"people": [bd_view(r) for r in rows if r]}

    @app.get("/api/zoho/requests/{ref}")
    def zoho_status(ref: str, _=Depends(zoho)):
        """Lets Zoho read the officer's decision later."""
        with LOCK:
            r = svc.db.one(REQ + " WHERE ref=?", ref)
        if not r:
            raise Bad("not_found", 404)
        return bd_view(r)

    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.get("/favicon.ico")
    def favicon():
        return Response(status_code=204)

    @app.get("/")
    def home():
        return FileResponse(ROOT / "static" / "index.html")

    return app
