"""Explicit project-scoped companion for PM Skills v8.0.0."""
import argparse
import json
import sqlite3
import sys
import subprocess
from pathlib import Path

from adapter import reflect
from db import DOMAINS, PACKS, cards, change, database, ident, log, propose, require, safe
from route import plan, registry


def parser():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=Path.home()/".pm-learning")
    p.add_argument("--scope", type=ident)
    sub = p.add_subparsers(dest="op", required=True)
    s = sub.add_parser("plan")
    s.add_argument("--goal", required=True)
    s.add_argument("--task", type=ident, required=True)
    s.add_argument("--primary", choices=DOMAINS)
    s.add_argument("--related", nargs="*", choices=PACKS)
    s.add_argument("--omit", nargs="+", choices=PACKS, default=[])
    s.add_argument("--no-memory", action="store_true")
    s = sub.add_parser("reflect")
    s.add_argument("--research", type=Path, required=True)
    s.add_argument("--run", required=True)
    s.add_argument("--domains", nargs="+", choices=PACKS+("general",), required=True)
    for name in ("list", "audit", "stats", "validate"):
        sub.add_parser(name)
    for name in ("propose", "feedback"):
        s = sub.add_parser(name)
        s.add_argument("--input", type=Path, required=True)
        s.add_argument("--id")
        s.add_argument("--rev", type=int)
    for name in ("approve", "reject", "disable", "conflict", "rollback", "forget"):
        s = sub.add_parser(name)
        s.add_argument("--id", required=True)
        s.add_argument("--rev", type=int, required=True)
        s.add_argument("--reason", required=True)
        if name=="approve":
            s.add_argument("--days", type=int, default=90)
        if name=="rollback":
            s.add_argument("--previous", required=True, type=int)
    s = sub.add_parser("switch")
    s.add_argument("--pack", choices=PACKS, required=True)
    s.add_argument("--state", choices=["on", "off"], required=True)
    s = sub.add_parser("outcome")
    s.add_argument("--task", type=ident, required=True)
    s.add_argument("--id", required=True)
    s.add_argument("--rev", type=int, required=True)
    s.add_argument("--value", choices=["helpful", "harmful", "neutral", "skipped"], required=True)
    return p


def dispatch(db, a):
    if a.op == "plan":
        return plan(db, a.task, a.goal, a.primary, a.related, a.no_memory, a.omit)
    if a.op == "reflect":
        return reflect(db, a.research, a.run, a.domains)
    if a.op == "list":
        return list(cards(db))
    if a.op == "audit":
        return [dict(r) for r in db.execute("SELECT * FROM audit ORDER BY seq DESC LIMIT 100")]
    if a.op == "stats":
        return [dict(r) for r in db.execute(
            "SELECT id,rev,coalesce(outcome,'unrated') outcome,count(*) n FROM usage GROUP BY id,rev,outcome")]
    if a.op == "switch":
        db.execute("INSERT OR REPLACE INTO switches VALUES(?,?)", (a.pack, int(a.state=="on")))
        log(db, a.state, a.pack, 0)
        return dict(pack=a.pack, enabled=a.state=="on")
    if a.op == "outcome":
        cur = db.execute("UPDATE usage SET outcome=? WHERE task=? AND id=? AND rev=? AND outcome IS NULL",
                         (a.value, a.task, a.id, a.rev))
        require(cur.rowcount==1, "unknown or already rated exposure")
        log(db, "outcome", a.id, a.rev, a.value)
        return dict(outcome=a.value)
    if a.op in ("propose", "feedback"):
        f = safe(a.input)
        require(f.stat().st_size <= 8192, "input too large")
        body = json.loads(f.read_text(encoding="utf-8-sig"))
        ref = body.pop("reference")
        if a.op == "feedback":
            require(body.pop("confirmed", None) is True and body["kind"]=="preference",
                    "explicitly confirmed project preferences only")
        else:
            require(body["kind"]!="preference", "use feedback")
        require((a.id is None)==(a.rev is None), "id and rev required together")
        if a.id:
            old = next((c for c in cards(db) if c["id"]==a.id), None)
            require(old and old["kind"]==body["kind"], "cannot change kind")
        return propose(db, body, ref, key=a.id, expected=a.rev)
    return change(db, a.op, a.id, a.rev, a.reason, getattr(a,"days",90), getattr(a,"previous",None))


def main():
    a = parser().parse_args()
    if a.op=="validate":
        result = {k:len(v["checks"]) for k,v in registry().items()}
    elif a.op=="plan" and a.no_memory:
        result = dispatch(None, a)
    else:
        require(a.scope, "explicit --scope required")
        with database(a.root, a.scope) as db:
            result = dispatch(db, a)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__=="__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, OSError, subprocess.SubprocessError) as e:
        print("Operation refused:", type(e).__name__, str(e) if type(e) is ValueError else "", file=sys.stderr)
        sys.exit(1)
