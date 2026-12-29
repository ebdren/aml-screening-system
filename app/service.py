"""Business rules. The one rule above all others: Clear is returned only after a fresh, complete list
was checked without any error. Everything else becomes Possible match, Match or Manual review."""
import hashlib, json, re, shutil
from datetime import datetime, timedelta, timezone

from . import lists
from .db import DB, ROOT, now
from rapidfuzz import process
from rapidfuzz.fuzz import ratio

from .names import NONE, SIMILAR, STRONG, compare, joined_key, parse, token_sim

DATA = ROOT / "data"
MAX_DROP = 0.10      # proposed: reject an update that loses more than 10% of records
MAX_AGE_HOURS = 48   # proposed: no Clear from a list not confirmed for 48 hours
CLEAR, POSSIBLE, MATCH, MANUAL = "clear", "possible", "match", "manual"
BANNED = ("active", "lift_proposed")   # a proposed lift is still a ban until the officer approves it


class Bad(Exception):
    """A problem the user can fix. `code` is translated in the interface."""
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status


def digits(s):
    return (s or "").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))


def clean_id(id_type, id_no):
    v = re.sub(r"[\s\-/]", "", digits(id_no)).upper()
    if not v:
        return ""
    if id_type == "nid":
        ok = re.fullmatch(r"[23]\d{13}", v)
        if ok:
            try:
                datetime(int({"2": "19", "3": "20"}[v[0]] + v[1:3]), int(v[3:5]), int(v[5:7]))
            except ValueError:
                ok = None
        if not ok:
            raise Bad("bad_nid", 422)
    elif not re.fullmatch(r"[A-Z0-9]{4,20}", v):
        raise Bad("bad_id", 422)
    return v


def id_relation(id_no, person):
    """full | visible | dob | differ | missing. Only the digits the list actually shows are compared."""
    if not id_no:
        return "missing"
    docs = json.loads(person["docs"] or "[]")
    if id_no in docs:
        return "full"
    m = person["id_masked"] or ""
    vis = [(i, c) for i, c in enumerate(m) if c.isdigit()]
    if len(vis) >= 4 and len(id_no) == len(m) == 14:
        if all(id_no[i] == c for i, c in vis):
            return "full" if len(vis) == 14 else "visible"
        return "differ"
    if re.fullmatch(r"\d{4}-\d\d-\d\d", person["dob"] or "") and re.fullmatch(r"[23]\d{13}", id_no):
        born = {"2": "19", "3": "20"}[id_no[0]] + f"{id_no[1:3]}-{id_no[3:5]}-{id_no[5:7]}"
        return "dob" if born == person["dob"] else "differ"
    return "missing"


class Service:
    def __init__(self, path):
        self.path = path
        self.db = DB(path)
        self._index = None
        if self.db.fresh:
            self.seed()

    # ---------- audit ----------
    def audit(self, actor, action, subject="", **detail):
        last = self.db.one("SELECT hash FROM audit ORDER BY id DESC LIMIT 1")
        prev = last["hash"] if last else ""
        at, d = now(), json.dumps(detail, ensure_ascii=False, sort_keys=True)
        h = hashlib.sha256("|".join((prev, at, actor, action, subject, d)).encode()).hexdigest()
        self.db.run("INSERT INTO audit(at,actor,action,subject,detail,prev,hash) VALUES(?,?,?,?,?,?,?)",
                    at, actor, action, subject, d, prev, h)

    def audit_ok(self):
        prev = ""
        for r in self.db.all("SELECT * FROM audit ORDER BY id"):
            h = hashlib.sha256("|".join((prev, r["at"], r["actor"], r["action"], r["subject"], r["detail"])).encode()).hexdigest()
            if r["prev"] != prev or r["hash"] != h:
                return False
            prev = h
        return True

    # ---------- setup ----------
    def seed(self):
        db = self.db
        with db.tx():
            for s in (("un", "قايمة مجلس الأمن (UN)", "UN Security Council list"),
                      ("eg", "القايمة المصرية الرسمية", "Official Egyptian list"),
                      ("local", "قايمة محلية وهمية", "Invented local list"),
                      ("manual", "منع يدوي (النيابة العامة)", "Manual bans (Public Prosecutor)")):
                db.run("INSERT INTO sources(id,label_ar,label_en) VALUES(?,?,?)", *s)
            import csv
            with open(DATA / "customers.csv", encoding="utf-8-sig") as f:
                for i, r in enumerate(csv.DictReader(f)):
                    cid = db.run("INSERT INTO customers(code,name_ar,name_en,id_no) VALUES(?,?,?,?)",
                                 r["code"], r["name_ar"], r["name_en"], r["national_id"])
                    for t in ("محفظة أسهم | Equity portfolio", "صندوق استثمار | Investment fund")[: 1 + (i % 2 == 0)]:
                        db.run("INSERT INTO deals(customer_id,title,status) VALUES(?,?,?)", cid, t, ("Negotiation", "Active")[i % 2])
            self.audit("system", "demo_started")
        self.update("un", (DATA / "un_consolidated.xml").read_bytes(), "system")
        self.update("eg", (DATA / "eg_official_2026-11-10.xlsx").read_bytes(), "system", file_date="2026-11-10")
        self.update("local", (DATA / "local_v1.csv").read_bytes(), "system")
        with db.tx():
            v = db.run("INSERT INTO list_versions(source,at,status,count,sha256) VALUES('manual',?,'applied',0,'')", now())
            db.run("UPDATE sources SET verified_at=?, version_id=? WHERE id='manual'", now(), v)

    def reset(self):
        self.db.close()
        for p in (self.path, str(self.path) + "-journal", self.db.error_file):
            try:
                __import__("os").remove(p)
            except FileNotFoundError:
                pass
        self.__init__(self.path)

    # ---------- matching ----------
    def index(self):
        if self._index is None:
            idx = []
            for p in self.db.all("SELECT * FROM persons WHERE status IN ('active','lift_proposed')"):
                co = p["kind"] == "company"
                seen, names = set(), []
                for n in [p["name_en"], p["name_ar"]] + [a[0] for a in json.loads(p["aliases"] or "[]")]:
                    if n and n not in seen:
                        seen.add(n)
                        q = parse(n, co)
                        if q.tokens:
                            names.append((q, n in (p["name_en"], p["name_ar"])))
                if not names:
                    raise RuntimeError(f"list record {p['list_no']} cannot be read by the matching rules")
                idx.append((p, names))
            self._index = idx
            self._build_shortlist(idx)
        return self._index

    def _build_shortlist(self, idx):
        self._names, self._where, self._keys = [], {}, []
        for i, (_, names) in enumerate(idx):
            for q, primary in names:
                n = len(self._names)
                self._names.append((i, q, primary))
                self._keys.append(joined_key(q.tokens))
                for t in q.tokens:
                    self._where.setdefault(t, []).append(n)

    def shortlist(self, a):
        """Numbers of the listed names that could possibly reach 'similar'. It only skips names that compare()
        must reject: at most one word may be unlike, and only in names of six words or more (checked by a test)."""
        hits = {}
        for t, where in self._where.items():
            if any(token_sim(x, t) >= 0.75 for x in a.tokens):
                for n in where:
                    hits[n] = hits.get(n, 0) + 1
        out = {n for n, h in hits.items() if h >= max(1, min(len(a.tokens), len(self._names[n][1].tokens)) - 1)}
        key = joined_key(a.tokens)
        if len(key) >= 5:
            out.update(m[2] for m in process.extract(key, self._keys, scorer=ratio, score_cutoff=94, limit=None))
        return out

    def match(self, names, id_no, only=None):
        """All listed persons that resemble any of the given names. Raises instead of guessing."""
        if self.db.get("break_matching") == "1":
            raise RuntimeError("matching service stopped (demo switch)")
        q = {co: [parse(n, co) for n in names if n and n.strip()] for co in (False, True)}
        if not any(x.tokens for x in q[False]) or any(x.unsupported for x in q[False]):
            raise Bad("unreadable_name", 422)
        found, coincidences = [], []
        idx, tops = self.index(), {}
        for co in (False, True):
            for a in q[co]:
                for n in self.shortlist(a) if a.tokens else ():
                    i, b, primary = self._names[n]
                    if (idx[i][0]["kind"] == "company") == co:
                        lv, sc = compare(a, b, primary)
                        if (lv, sc, b.raw) > tops.get(i, (NONE, 0, "")):
                            tops[i] = (lv, sc, b.raw)
        for i, (p, _) in enumerate(idx):
            if only is not None and p["id"] not in only:
                continue
            best = tops.get(i, (NONE, 0, ""))
            rel = id_relation(id_no, p)
            if best[0] == NONE:
                if rel == "full":
                    best = (SIMILAR, best[1], p["name_en"] or p["name_ar"])
                else:
                    if rel == "visible":
                        coincidences.append(p["list_no"])
                    continue
            level = MATCH if best[0] == STRONG and rel in ("full", "visible") else POSSIBLE
            found.append(dict(person_id=p["id"], list_no=p["list_no"], source=p["source"], level=level,
                              name_level="strong" if best[0] == STRONG else "similar", score=best[1], matched=best[2], id=rel))
        order = {"full": 0, "visible": 1, "dob": 2, "missing": 3, "differ": 4}
        found.sort(key=lambda f: (f["level"] != MATCH, order[f["id"]], f["name_level"] != "strong", -f["score"]))
        return found, coincidences

    def stale(self):
        """Sources that may not be used to clear anybody."""
        out = []
        for s in self.db.all("SELECT * FROM sources WHERE id<>'manual'"):
            v = s["verified_at"]
            if not v or datetime.now(timezone.utc) - datetime.fromisoformat(v) > timedelta(hours=MAX_AGE_HOURS):
                out.append(s["id"])
        return out

    def versions(self):
        return {s["id"]: s["version_id"] for s in self.db.all("SELECT id, version_id FROM sources")}

    # ---------- screening ----------
    def screen(self, name, name_alt="", kind="person", id_type="nid", id_no="", actor="bd"):
        db = self.db
        name, name_alt = " ".join((name or "").split())[:200], " ".join((name_alt or "").split())[:200]
        if kind not in ("person", "company") or id_type not in ("nid", "passport", "register"):
            raise Bad("bad_input", 422)
        if not name:
            raise Bad("need_name", 422)
        if kind == "person" and len(name.split()) < 2:
            raise Bad("short_name", 422)
        idn = clean_id(id_type, id_no)
        found, coincidence, why = [], [], ""
        try:
            stale = self.stale()
            found, coincidence = self.match([name, name_alt], idn)
            if any(f["level"] == MATCH for f in found):
                result = MATCH
            elif found:
                result = POSSIBLE
            elif stale:
                result, why = MANUAL, "stale:" + ",".join(stale)
            else:
                result = CLEAR
            if stale:
                db.error("screening", "STALE_LIST", "List not confirmed in the last 48 hours: " + ", ".join(stale))
        except Bad as e:
            result, why = MANUAL, e.code
            db.error("screening", "UNREADABLE_NAME", "A name uses a script the matching rules cannot read")
        except Exception as e:
            result, why = MANUAL, "failure"
            db.error("screening", "MATCH_FAILED", f"{type(e).__name__}: {e}")
        with db.tx():
            rid = db.run("INSERT INTO requests(ref,at,name,name_alt,kind,id_type,id_no,result,final,detail,versions) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         None, now(), name, name_alt, kind, id_type, idn, result, result,
                         json.dumps(dict(why=why, candidates=found[:20], total=len(found), coincidence=coincidence[:20])),
                         json.dumps(self.versions()))
            ref = f"AR-{1000 + rid}"
            db.run("UPDATE requests SET ref=? WHERE id=?", ref, rid)
            self.audit(actor, "screened", ref, result=result, why=why, versions=self.versions(),
                       candidates=[f["list_no"] for f in found[:20]], id_coincidence=coincidence[:20])
            if result != CLEAR:
                self._case("request", result, found, request_id=rid, actor=actor, why=why)
        return ref

    def screen_once(self, key, name, kind, id_type, id_no, actor):
        """For Zoho, which may send the same person many times. An unchanged person keeps the earlier check and the
        officer's decision. A changed name or number, a different match, an old list or an earlier failure means a new check."""
        key = "|".join((key, " ".join((name or "").split()), kind, id_type, id_no or ""))
        prev = self.db.one("SELECT * FROM requests WHERE src_key=? ORDER BY id DESC LIMIT 1", key)
        if prev and prev["result"] != MANUAL and not self.stale():
            if json.loads(prev["versions"]) == self.versions() and self.db.get("break_matching") != "1":
                return prev["ref"]
            try:
                now_ids = [f["person_id"] for f in self.match([name], clean_id(id_type, id_no))[0]]
                old = json.loads(prev["detail"])
                if len(now_ids) == old["total"] and now_ids[:20] == [c["person_id"] for c in old["candidates"]]:
                    return prev["ref"]
            except Exception:
                pass   # the full check below reports the problem and never answers Clear
        ref = self.screen(name, "", kind, id_type, id_no, actor=actor)
        self.db.run("UPDATE requests SET src_key=? WHERE ref=?", key, ref)
        return ref

    def _case(self, kind, level, found, request_id=None, customer_id=None, actor="system", why=""):
        cid = self.db.run("INSERT INTO cases(at,kind,request_id,customer_id,level,candidates,versions) VALUES(?,?,?,?,?,?,?)",
                          now(), kind, request_id, customer_id, level, json.dumps(dict(why=why, items=found[:20], total=len(found))),
                          json.dumps(self.versions()))
        ref = f"C-{100 + cid:04d}"
        self.db.run("UPDATE cases SET ref=? WHERE id=?", ref, cid)
        self.audit(actor, "case_opened", ref, kind=kind, level=level)
        return cid

    def decide(self, case_id, decision, note, actor):
        db = self.db
        note = (note or "").strip()
        if decision not in ("confirm", "clear"):
            raise Bad("bad_input", 422)
        if len(note) < 5:
            raise Bad("need_note", 422)
        with db.tx():
            c = db.one("SELECT * FROM cases WHERE id=?", case_id)
            if not c:
                raise Bad("not_found", 404)
            if c["status"] != "open":
                raise Bad("already_decided", 409)
            db.run("UPDATE cases SET status='closed', decision=?, note=?, decided_by=?, decided_at=? WHERE id=?",
                   decision, note[:2000], actor, now(), case_id)
            if c["request_id"]:
                db.run("UPDATE requests SET final=?, note=? WHERE id=?", MATCH if decision == "confirm" else CLEAR, note, c["request_id"])
            items = json.loads(c["candidates"])["items"]
            self.audit(actor, "decided", c["ref"], decision=decision, note=note, versions=json.loads(c["versions"]),
                       records=[i["list_no"] for i in items])
            for i in items:
                self._history(i["person_id"], "case_" + decision, actor, c["ref"])
            if c["customer_id"]:
                if decision == "clear":
                    for i in items:
                        db.run("INSERT OR IGNORE INTO cleared_pairs VALUES(?,?)", c["customer_id"], i["person_id"])
                self._settle_hold(c["customer_id"], actor)

    def _settle_hold(self, customer_id, actor):
        """Release only when no open case and no confirmed ban is left."""
        db = self.db
        cu = db.one("SELECT * FROM customers WHERE id=?", customer_id)
        if db.one("SELECT 1 FROM cases WHERE customer_id=? AND status='open'", customer_id):
            return
        last = db.one("SELECT 1 FROM cases WHERE customer_id=? AND decision='confirm' AND kind<>'superseded'", customer_id)
        if last:
            db.run("UPDATE customers SET flag='blocked' WHERE id=?", customer_id)
            self.audit(actor, "customer_blocked", cu["code"])
            return
        db.run("UPDATE deals SET status=prev_status, prev_status=NULL WHERE customer_id=? AND prev_status IS NOT NULL", customer_id)
        db.run("UPDATE customers SET flag='' WHERE id=?", customer_id)
        self.audit(actor, "hold_released", cu["code"])
        self._notify("release", cu["code"])

    def _notify(self, kind, code):
        for team in ("BD", "Operations"):
            for ch in ("email", "zoho"):
                self.db.run("INSERT INTO notifications(at,team,channel,kind,customer) VALUES(?,?,?,?,?)", now(), team, ch, kind, code)

    # ---------- bans ----------
    def _history(self, pid, action, actor, detail=""):
        self.db.run("INSERT INTO history(person_id,at,action,actor,detail) VALUES(?,?,?,?,?)", pid, now(), action, actor, detail)

    def check_customers(self, person_ids, actor):
        """Runs after every new or changed ban, whatever its source."""
        self._index = None
        if not person_ids:
            return 0
        held = 0
        for cu in self.db.all("SELECT * FROM customers"):
            skip = {r["person_id"] for r in self.db.all("SELECT person_id FROM cleared_pairs WHERE customer_id=?", cu["id"])}
            ids = set(person_ids) - skip
            found = self.match([cu["name_ar"], cu["name_en"]], cu["id_no"], ids)[0] if ids else []
            if found:
                held += 1
                self.db.run("UPDATE deals SET prev_status=status, status='On Hold' WHERE customer_id=? AND status<>'On Hold'", cu["id"])
                self.db.run("UPDATE customers SET flag='hold' WHERE id=?", cu["id"])
                self.audit("system", "customer_hold", cu["code"], records=[f["list_no"] for f in found])
                self._case("customer", found[0]["level"], found, customer_id=cu["id"])
                self._notify("hold", cu["code"])
        return held

    def add_ban(self, name_ar, name_en, id_no, reason, reference, actor):
        name_ar, name_en = (" ".join((x or "").split())[:200] for x in (name_ar, name_en))
        reason, reference = (reason or "").strip()[:1000], (reference or "").strip()[:100]
        if len((name_ar or name_en).split()) < 2:
            raise Bad("short_name", 422)
        if not reason or not reference:
            raise Bad("need_reason", 422)
        if any(n and (parse(n).unsupported or not parse(n).tokens) for n in (name_ar, name_en)):
            raise Bad("unreadable_name", 422)
        idn = clean_id("nid", id_no)
        with self.db.tx():
            n = self.db.one("SELECT COUNT(*) n FROM persons WHERE source='manual'")["n"] + 1
            pid = self.db.run("""INSERT INTO persons(source,list_no,kind,name_ar,name_en,aliases,docs,id_masked,dob,nationality,reason,reference,status,added_at)
                VALUES('manual',?,'person',?,?,'[]','[]',?,'','',?,?,'active',?)""", f"PP-{n:03d}", name_ar, name_en, idn, reason, reference, now())
            self._history(pid, "banned", actor, reference)
            v = self.db.run("INSERT INTO list_versions(source,at,status,count,sha256,added) VALUES('manual',?,'applied',?,'',1)", now(), n)
            self.db.run("UPDATE sources SET verified_at=?, version_id=? WHERE id='manual'", now(), v)
            self.audit(actor, "ban_added", f"PP-{n:03d}", reference=reference, reason=reason)
            return self.check_customers([pid], actor)

    def lift(self, person_id, approve, note, actor):
        note = (note or "").strip()
        if len(note) < 5:
            raise Bad("need_note", 422)
        with self.db.tx():
            p = self.db.one("SELECT * FROM persons WHERE id=?", person_id)
            if not p:
                raise Bad("not_found", 404)
            if p["status"] == "lifted" or (p["source"] != "manual" and p["status"] != "lift_proposed"):
                raise Bad("cannot_lift", 409)
            self.db.run("UPDATE persons SET status=? WHERE id=?", "lifted" if approve else "active", person_id)
            self._history(person_id, "lifted" if approve else "lift_refused", actor, note)
            self.audit(actor, "lift_approved" if approve else "lift_refused", p["list_no"], note=note)
            self._index = None
            if approve:   # customers blocked because of this person go back to the officer; nothing is released by itself
                for c in self.db.all("SELECT * FROM cases WHERE customer_id IS NOT NULL AND decision='confirm' AND kind='customer'"):
                    items = json.loads(c["candidates"])["items"]
                    if any(i["person_id"] == person_id for i in items):
                        self.db.run("UPDATE cases SET kind='superseded' WHERE id=?", c["id"])
                        self._case("customer", POSSIBLE, items, customer_id=c["customer_id"], why="lifted")
                        self.db.run("UPDATE customers SET flag='hold' WHERE id=?", c["customer_id"])

    # ---------- list updates ----------
    def update(self, source, raw, actor, file_date="", how=None):
        """Validate, compare, then apply everything or nothing."""
        try:
            recs, inside = lists.PARSERS[source](raw)
            file_date = inside or file_date
            nos = [r["list_no"] for r in recs]
            if len(set(nos)) != len(nos):
                raise lists.ListError("RECORD", "The file repeats a record number")
            old = {p["list_no"]: p for p in self.db.all("SELECT * FROM persons WHERE source=? AND status IN ('active','lift_proposed')", source)}
            gone = set(old) - set(nos)
            if not recs or (old and (len(gone) > MAX_DROP * len(old) or len(recs) < (1 - MAX_DROP) * len(old))):
                raise lists.ListError("INCOMPLETE", f"File has {len(recs)} records and {len(gone)} of the {len(old)} current ones are missing")
            with self.db.tx():
                added, changed = [], []
                for r in recs:
                    al, dc = json.dumps(r["aliases"], ensure_ascii=False), json.dumps(r["docs"])
                    ex = old.get(r["list_no"]) or self.db.one("SELECT * FROM persons WHERE source=? AND list_no=?", source, r["list_no"])
                    if not ex:
                        pid = self.db.run("""INSERT INTO persons(source,list_no,kind,name_ar,name_en,aliases,docs,id_masked,dob,nationality,reference,status,added_at)
                            VALUES(?,?,?,?,?,?,?,?,?,?,?,'active',?)""", source, r["list_no"], r["kind"], r["name_ar"], r["name_en"], al, dc,
                                          r["id_masked"], r["dob"], r["nationality"], r.get("reference", ""), now())
                        self._history(pid, "banned", actor)
                        added.append(pid)
                        continue
                    same = (ex["name_ar"], ex["name_en"], ex["aliases"], ex["docs"], ex["id_masked"], ex["kind"]) == \
                           (r["name_ar"], r["name_en"], al, dc, r["id_masked"], r["kind"])
                    if not same or ex["status"] != "active":
                        self.db.run("UPDATE persons SET kind=?,name_ar=?,name_en=?,aliases=?,docs=?,id_masked=?,dob=?,nationality=?,reference=?,status='active' WHERE id=?",
                                    r["kind"], r["name_ar"], r["name_en"], al, dc, r["id_masked"], r["dob"], r["nationality"], r.get("reference", ""), ex["id"])
                        self._history(ex["id"], "changed" if ex["status"] == "active" else "listed_again", actor)
                        self.db.run("DELETE FROM cleared_pairs WHERE person_id=?", ex["id"])
                        changed.append(ex["id"])
                for no in gone:
                    if old[no]["status"] == "active":
                        self.db.run("UPDATE persons SET status='lift_proposed' WHERE id=?", old[no]["id"])
                        self._history(old[no]["id"], "lift_proposed", actor)
                vid = self.db.run("INSERT INTO list_versions(source,at,status,count,sha256,added,changed,missing) VALUES(?,?,'applied',?,?,?,?,?)",
                                  source, now(), len(recs), lists.sha(raw), len(added), len(changed), len(gone))
                self.db.run("UPDATE sources SET verified_at=?, file_date=?, version_id=? WHERE id=?", now(), file_date, vid, source)
                self._index = None
                self.index()   # a record the rules cannot read must stop the update, not be skipped
                self.audit(actor, "list_updated", source, version=vid, records=len(recs), added=len(added), changed=len(changed), missing=len(gone), how=how or [])
                held = self.check_customers(added + changed, actor)
            return dict(ok=True, count=len(recs), added=len(added), changed=len(changed), missing=len(gone), held=held)
        except Exception as e:
            self._index = None
            code = getattr(e, "code", "UPDATE_FAILED")
            return self.reject(source, code, str(e) if isinstance(e, lists.ListError) else f"{type(e).__name__}: {e}", actor, raw)

    def reject(self, source, code, message, actor, raw=b""):
        with self.db.tx():
            self.db.run("INSERT INTO list_versions(source,at,status,count,sha256,reason) VALUES(?,?,'rejected',NULL,?,?)", source, now(), lists.sha(raw), code)
            self.audit(actor, "list_rejected", source, code=code, message=message)
            self.db.error("list update", code, message)
        return dict(ok=False, code=code, message=message)

    def scenario(self, name, actor):
        db = self.db
        if name in ("good", "incomplete", "broken"):
            f = {"good": "local_v2.csv", "incomplete": "local_incomplete.csv", "broken": "local_broken.csv"}[name]
            return self.update("local", (DATA / f).read_bytes(), actor)
        if name == "un_file":
            return self.update("un", (DATA / "un_consolidated.xml").read_bytes(), actor)
        if name == "stale":
            old = (datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS + 1)).isoformat(timespec="seconds")
            with db.tx():
                db.run("UPDATE sources SET verified_at=? WHERE id='local'", old)
                self.audit(actor, "demo_switch", "stale list")
            return dict(ok=True)
        if name in ("break", "repair"):
            with db.tx():
                db.set("break_matching", "1" if name == "break" else "0")
                self.audit(actor, "demo_switch", "matching " + ("stopped" if name == "break" else "restored"))
            return dict(ok=True)
        raise Bad("bad_input", 422)
