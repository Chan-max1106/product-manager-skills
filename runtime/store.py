"""Private, append-only research history. Store short extracts, never raw downloads."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .sources import digest


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


DDL = """
CREATE TABLE IF NOT EXISTS runs(
 id TEXT PRIMARY KEY, captured TEXT NOT NULL, request_hash TEXT NOT NULL, snapshot TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources(
 run TEXT, variant TEXT, source TEXT, status TEXT, accessed TEXT, fingerprint TEXT,
 PRIMARY KEY(run,variant,source));
CREATE TABLE IF NOT EXISTS records(
 run TEXT, variant TEXT, kind TEXT, item TEXT, body TEXT,
 PRIMARY KEY(run,variant,kind,item));
CREATE INDEX IF NOT EXISTS record_filter ON records(variant,kind,item);
CREATE TABLE IF NOT EXISTS changes(
 run TEXT, variant TEXT, item TEXT, old_value TEXT, new_value TEXT,
 PRIMARY KEY(run,variant,item));
CREATE TABLE IF NOT EXISTS watch(
 key TEXT PRIMARY KEY, success TEXT, attempted TEXT, failures INTEGER);
CREATE TABLE IF NOT EXISTS events(
 id TEXT PRIMARY KEY, run TEXT);
"""


def connect(root):
    db = sqlite3.connect(Path(root) / "industry.sqlite", timeout=2)
    db.row_factory = sqlite3.Row
    db.executescript(DDL)
    return db


def key(t):
    return encode([t.get(k) for k in ("public_name", "model", "version", "market", "bundle")])


def compact(out):
    return {
        k: out[k]
        for k in (
            "ranking",
            "claims",
            "features",
            "reviews",
            "documents",
            "decisions",
            "observations",
            "costs",
        )
    }


def save(root, data):
    run = data["run"]
    with closing(connect(root)) as db, db:
        existing = db.execute("SELECT snapshot FROM runs WHERE id=?", (run,)).fetchone()
        if existing:
            if existing[0] != digest(encode(data)):
                raise ValueError("run id collision")
            return
        db.execute(
            "INSERT INTO runs VALUES(?,?,?,?)",
            (run, data["captured"], data["request_hash"], digest(encode(data))),
        )
        for t in data["targets"]:
            tid = t["id"]
            variant = key(t)
            for s in data["sources"]:
                if s["target"] == tid:
                    db.execute(
                        "INSERT INTO sources VALUES(?,?,?,?,?,?)",
                        (run, variant, s["id"], s["state"], s.get("end"), s.get("hash")),
                    )
            out = data["results"][tid]
            for kind, body in compact(out).items():
                db.execute(
                    "INSERT INTO records VALUES(?,?,?,?,?)",
                    (run, variant, kind, "summary", encode(body)),
                )
            for source in data["sources"]:
                if source["target"] != tid or source["state"] != "OPEN":
                    continue
                item = encode([source["url"], source.get("locator", "")])
                db.execute(
                    "INSERT OR IGNORE INTO records VALUES(?,?,?,?,?)",
                    (run, variant, "snapshot", item, encode(source)),
                )
            for obs in out["observations"]:
                item = encode([obs[k] for k in ("metric", "unit", "conditions", "statistic")])
                # Do not infer market changes across different measurement protocols.
                old = db.execute(
                    """SELECT body FROM records r JOIN runs a ON a.id=r.run
                         WHERE variant=? AND kind='measurement' AND item=? AND captured<?
                         ORDER BY captured DESC LIMIT 1""",
                    (variant, item, data["captured"]),
                ).fetchone()
                if old and json.loads(old[0])["value"] != obs["value"]:
                    db.execute(
                        "INSERT INTO changes VALUES(?,?,?,?,?)",
                        (run, variant, item, old[0], encode(obs)),
                    )
                db.execute(
                    "INSERT INTO records VALUES(?,?,?,?,?)",
                    (run, variant, "measurement", item, encode(obs)),
                )
        if db.execute("SELECT count(*) FROM sources WHERE run=?", (run,)).fetchone()[0] != len(
            data["sources"]
        ):
            raise sqlite3.IntegrityError("snapshot mismatch")


def query(root, product="", kind=None, as_of="9999", since="", changes=False, limit=100):
    table = "changes" if changes else "records"
    sql = f"""SELECT b.*, a.captured FROM {table} b JOIN runs a ON b.run=a.id
            WHERE instr(lower(b.variant),lower(?))>0 AND a.captured<=? AND a.captured>?"""
    args = [product, as_of, since]
    if kind and not changes:
        sql += " AND kind=?"
        args.append(kind)
    with closing(connect(root)) as db:
        rows = db.execute(sql + " ORDER BY a.captured DESC,b.item LIMIT ?", args + [limit])
        return [dict(row) for row in rows]


def recent(root, t):
    with closing(connect(root)) as db:
        prior = db.execute(
            """SELECT run,captured FROM records JOIN runs ON run=id WHERE variant=?
                  AND kind='claims' AND body!='{}' ORDER BY captured DESC LIMIT 1""",
            (key(t),),
        ).fetchone()
        return dict(prior) if prior else None


def watch_state(root, token, event=None, success=None, stamp=None, run=None):
    with closing(connect(root)) as db, db:
        if event and db.execute("SELECT 1 FROM events WHERE id=?", (event,)).fetchone():
            return {"duplicate": True}
        if stamp:
            db.execute(
                """INSERT INTO watch VALUES(?,?,?,?)
                ON CONFLICT(key) DO UPDATE SET success=COALESCE(excluded.success,success),
                attempted=excluded.attempted,failures=CASE WHEN excluded.failures=0 THEN 0 ELSE failures+1 END""",
                (token, stamp if success else None, stamp, 0 if success else 1),
            )
            if event and success:
                db.execute("INSERT INTO events VALUES(?,?)", (event, run))
        row = db.execute("SELECT * FROM watch WHERE key=?", (token,)).fetchone()
        return dict(row) if row else {}
