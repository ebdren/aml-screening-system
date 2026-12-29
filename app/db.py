import json, os, sqlite3, threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = threading.RLock()

SCHEMA = """
CREATE TABLE sources(id TEXT PRIMARY KEY, label_ar TEXT, label_en TEXT, verified_at TEXT, file_date TEXT, version_id INTEGER);
CREATE TABLE list_versions(id INTEGER PRIMARY KEY, source TEXT, at TEXT, status TEXT, count INTEGER, sha256 TEXT,
  added INTEGER DEFAULT 0, changed INTEGER DEFAULT 0, missing INTEGER DEFAULT 0, reason TEXT);
CREATE TABLE persons(id INTEGER PRIMARY KEY, source TEXT, list_no TEXT, kind TEXT, name_ar TEXT, name_en TEXT,
  aliases TEXT, docs TEXT, id_masked TEXT, dob TEXT, nationality TEXT, reason TEXT, reference TEXT,
  status TEXT, added_at TEXT, UNIQUE(source, list_no));
CREATE TABLE history(id INTEGER PRIMARY KEY, person_id INTEGER, at TEXT, action TEXT, actor TEXT, detail TEXT);
CREATE TABLE requests(id INTEGER PRIMARY KEY, ref TEXT UNIQUE, at TEXT, name TEXT, name_alt TEXT, kind TEXT, id_type TEXT, id_no TEXT,
  result TEXT, final TEXT, detail TEXT, versions TEXT, note TEXT, src_key TEXT DEFAULT '');
CREATE TABLE customers(id INTEGER PRIMARY KEY, code TEXT, name_ar TEXT, name_en TEXT, id_no TEXT, flag TEXT DEFAULT '');
CREATE TABLE deals(id INTEGER PRIMARY KEY, customer_id INTEGER, title TEXT, status TEXT, prev_status TEXT);
CREATE TABLE cases(id INTEGER PRIMARY KEY, ref TEXT, at TEXT, kind TEXT, request_id INTEGER, customer_id INTEGER,
  level TEXT, candidates TEXT, versions TEXT, status TEXT DEFAULT 'open', decision TEXT, note TEXT, decided_by TEXT, decided_at TEXT);
CREATE TABLE cleared_pairs(customer_id INTEGER, person_id INTEGER, PRIMARY KEY(customer_id, person_id));
CREATE TABLE notifications(id INTEGER PRIMARY KEY, at TEXT, team TEXT, channel TEXT, kind TEXT, customer TEXT);
CREATE TABLE errors(id INTEGER PRIMARY KEY, at TEXT, area TEXT, code TEXT, message TEXT, status TEXT DEFAULT 'open', note TEXT);
CREATE TABLE settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE audit(id INTEGER PRIMARY KEY, at TEXT, actor TEXT, action TEXT, subject TEXT, detail TEXT, prev TEXT, hash TEXT);
CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path):
        self.path = Path(path)
        self.error_file = self.path.with_name("errors.log")
        self.fresh = not self.path.exists()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.c = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        if self.fresh:
            self.c.executescript(SCHEMA)
        elif "src_key" not in [r[1] for r in self.c.execute("PRAGMA table_info(requests)")]:
            self.c.execute("ALTER TABLE requests ADD COLUMN src_key TEXT DEFAULT ''")

    def all(self, q, *a):
        return [dict(r) for r in self.c.execute(q, a)]

    def one(self, q, *a):
        r = self.c.execute(q, a).fetchone()
        return dict(r) if r else None

    def run(self, q, *a):
        return self.c.execute(q, a).lastrowid

    def tx(self):
        return _Tx(self.c)

    def close(self):
        self.c.close()

    def get(self, k, default=""):
        r = self.one("SELECT v FROM settings WHERE k=?", k)
        return r["v"] if r else default

    def set(self, k, v):
        self.run("INSERT INTO settings VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, v)

    def error(self, area, code, message):
        """One place for every failure: the table shown in the app and a plain text file."""
        at = now()
        i = self.run("INSERT INTO errors(at,area,code,message) VALUES(?,?,?,?)", at, area, code, message)
        try:
            with open(self.error_file, "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": at, "id": i, "area": area, "code": code, "message": message}, ensure_ascii=False) + "\n")
        except OSError as e:
            self.run("INSERT INTO errors(at,area,code,message) VALUES(?,?,?,?)", at, "log", "LOG_FILE", str(e))
        return i


class _Tx:
    """All or nothing. Nested use joins the outer transaction."""
    def __init__(self, c):
        self.c = c

    def __enter__(self):
        self.outer = not self.c.in_transaction
        if self.outer:
            self.c.execute("BEGIN IMMEDIATE")

    def __exit__(self, t, *_):
        if self.outer:
            self.c.execute("ROLLBACK" if t else "COMMIT")
        return False
