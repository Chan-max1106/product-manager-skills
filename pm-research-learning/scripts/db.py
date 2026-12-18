"""Project-local, single-user store. No network, raw pages or executable rules."""
import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DOMAINS = ("consumer", "hardware", "app", "platform")
TOPICS = ("imaging", "sync", "cloud", "creator")
PACKS = DOMAINS + TOPICS
KINDS = ("method", "domain", "dimension", "metric", "source", "framework",
         "case", "preference", "lesson", "rule")
DDL = """
CREATE TABLE IF NOT EXISTS cards(
 id TEXT PRIMARY KEY, rev INTEGER NOT NULL, state TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revisions(
 id TEXT, rev INTEGER, body TEXT NOT NULL, expires TEXT, created TEXT, approved TEXT,
 PRIMARY KEY(id,rev));
CREATE TABLE IF NOT EXISTS evidence(
 event TEXT PRIMARY KEY, id TEXT, rev INTEGER, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(
 seq INTEGER PRIMARY KEY, stamp TEXT, action TEXT, id TEXT, rev INTEGER, note TEXT);
CREATE TABLE IF NOT EXISTS usage(
 task TEXT, id TEXT, rev INTEGER, outcome TEXT, PRIMARY KEY(task,id,rev));
CREATE TABLE IF NOT EXISTS history(
 task TEXT PRIMARY KEY, plan TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS switches(pack TEXT PRIMARY KEY, enabled INTEGER);
PRAGMA user_version=1;
"""


def require(ok, why):
    if not ok:
        raise ValueError(why)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def encode(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(x):
    return hashlib.sha256(encode(x).encode()).hexdigest()


def ident(s):
    require(isinstance(s, str) and re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", s)
            and not re.fullmatch("con|prn|aux|nul|com[0-9]|lpt[0-9]", s), "invalid identifier")
    return s


def safe(path):
    p = Path(path).expanduser().absolute()
    require(".." not in p.parts, "invalid path")
    for part in (p, *p.parents):
        if part.exists() or part.is_symlink():
            require(not part.is_symlink() and not (getattr(part.lstat(), "st_file_attributes", 0) & 1024),
                    "links and junctions are not allowed")
    return p.resolve()


@contextmanager
def database(root, scope):
    folder = safe(Path(root) / ident(scope))
    require(not folder.is_relative_to(BASE) and not folder.is_relative_to(BASE.parent / "product-manager-skills")
            and not folder.is_relative_to(Path.home() / ".codex/skills"), "private folder required")
    require(not any((p / ".git").exists() for p in (folder, *folder.parents)), "use a non-repository root")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = safe(folder / "learning.sqlite")
    require(not path.exists() or path.stat().st_nlink == 1, "unexpected file alias")
    con = sqlite3.connect(path, timeout=3)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA trusted_schema=OFF")
        con.execute("PRAGMA secure_delete=ON")
        version = con.execute("PRAGMA user_version").fetchone()[0]
        require(version == 1 or (version == 0 and not con.execute(
            "SELECT 1 FROM sqlite_master LIMIT 1").fetchone()), "incompatible database")
        con.executescript(DDL)
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.commit()
    finally:
        con.close()


def log(db, action, key, rev, note=""):
    db.execute("INSERT INTO audit VALUES(NULL,?,?,?,?,?)", (stamp(), action, key, rev, note))


def current(db, key):
    row = db.execute("SELECT * FROM cards WHERE id=?", (key,)).fetchone()
    require(row, "unknown card")
    return row


def propose(db, body, ref, *, key=None, expected=None):
    require(set(body) == {"kind", "text", "domains", "tags", "exclude", "boundary"}, "invalid card fields")
    require(body["kind"] in KINDS, "unknown kind")
    for field in ("text", "boundary"):
        require(isinstance(body[field], str) and 0 < len(body[field].strip()) <= 300, "missing text or boundary")
    for field in ("domains", "tags", "exclude"):
        values = body[field]
        require(isinstance(values, list) and len(values) <= 12 and all(
            isinstance(x, str) and 0 < len(x.strip()) <= 48 for x in values), "invalid tags")
        body[field] = sorted(set(v.strip().lower() for v in values))
    require(body["domains"] and set(body["domains"]) <= set(PACKS) | {"general"}, "invalid domains")
    require(body["tags"] or body["kind"] == "preference", "task tags required")
    require(isinstance(ref, str) and 0 < len(ref.strip()) <= 512, "reference required")
    event = digest([body, ref, key, expected])
    old = db.execute("SELECT id,rev FROM evidence WHERE event=?", (event,)).fetchone()
    if old:
        return dict(old, duplicate=True)
    if key is not None:
        row = current(db, key)
        require(row["rev"] == expected, "stale revision")
        rev = expected + 1
    else:
        key = digest(body)[:20]
        row = db.execute("SELECT rev FROM cards WHERE id=?", (key,)).fetchone()
        rev = 1
        if row:
            original = db.execute("SELECT body FROM revisions WHERE id=? AND rev=1", (key,)).fetchone()[0]
            require(original == encode(body), "hash collision")
            db.execute("INSERT INTO evidence VALUES(?,?,?,?)", (event, key, rev, ref))
            return dict(id=key, rev=rev, duplicate=True)
    db.execute("INSERT INTO revisions VALUES(?,?,?,NULL,?,NULL)", (key, rev, encode(body), stamp()))
    db.execute("INSERT OR REPLACE INTO cards VALUES(?,?,?,?)", (key, rev, "pending", stamp()))
    db.execute("INSERT INTO evidence VALUES(?,?,?,?)", (event, key, rev, ref))
    log(db, "propose", key, rev)
    return dict(id=key, rev=rev, state="pending")


def change(db, action, key, rev, reason, days=90, previous=None):
    row = current(db, key)
    require(row["rev"] == rev and reason.strip() and len(reason) <= 240, "stale revision or missing reason")
    state = {"approve": "active", "disable": "disabled", "reject": "rejected",
             "conflict": "disputed", "rollback": "pending", "forget": "removed"}[action]
    if action == "forget":
        for table in ("usage", "evidence", "audit", "cards", "revisions"):
            db.execute(f"DELETE FROM {table} WHERE id=?", (key,))
        db.execute("DELETE FROM history WHERE instr(plan,?)>0", (key,))
        return {"state": state}
    if action == "approve":
        require(row["state"] == "pending" and 1 <= days <= 365, "only pending cards, 1-365 days")
        expires = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
        db.execute("UPDATE revisions SET expires=?,approved=? WHERE id=? AND rev=?",
                   (expires, stamp(), key, rev))
    if action == "rollback":
        require(previous and 0 < previous < rev, "previous revision required")
        prior = db.execute("SELECT body FROM revisions WHERE id=? AND rev=? AND approved IS NOT NULL",
                           (key, previous)).fetchone()
        require(prior, "previous revision must have been approved")
        return propose(db, json.loads(prior[0]), f"rollback:{previous} {reason}", key=key, expected=rev)
    db.execute("UPDATE cards SET state=?,updated=? WHERE id=?", (state, stamp(), key))
    log(db, action, key, rev, reason)
    return dict(id=key, rev=rev, state=state)


def cards(db, active=False):
    sql = "SELECT id,rev,state,body,expires FROM cards JOIN revisions USING(id,rev)"
    if active:
        sql += " WHERE state='active' AND expires>?"
    for row in db.execute(sql+" ORDER BY id", (stamp(),) if active else ()):
        item = dict(row)
        item.update(json.loads(item.pop("body")))
        if item["state"] == "active" and item["expires"] <= stamp():
            item["state"] = "expired"
            if active:
                continue
        item["references"] = [r[0] for r in db.execute(
            "SELECT body FROM evidence WHERE id=? AND rev=? ORDER BY event LIMIT 3", (item["id"], item["rev"]))]
        yield item
