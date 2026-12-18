"""Process deadline, progress snapshots, explicit watch and recovery."""

import json
import multiprocessing
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import store
from .analysis import stage, validate
from .checks import TITLES, make_plan
from .report import atomic, publish, verify
from .sources import collect, digest, now


def private_root(root):
    root = Path(root).expanduser().resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("choose a private output folder outside the skill checkout")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root


def checkpoint(folder, data, detail):
    lines = ["# 研究检查点", "", "BLOCKED · " + detail, "", "仅保留进度，不作为完整结论。", ""]
    for i, title in enumerate(TITLES, 1):
        k = f"S{i:02}"
        log = data["steps"].get(k)
        lines.append("- " + k + " " + title + " · " + (log["detail"] if log else "NOT_RUN"))
    atomic(folder / "checkpoint.md", "\n".join(lines) + "\n")


def process(request, root, folder, started):
    budget = request.get("deadline_seconds", 1800)
    data = {
        "run": folder.name,
        "captured": now(),
        "deadline_seconds": budget,
        "steps": {},
        "request_hash": digest(store.encode(request)),
        "prior": {},
        "targets": [],
        "results": {},
        **{
            k: request[k]
            for k in ("mode", "required", "decision", "network", "reviewed")
            if k in request
        },
    }
    targets = request["targets"]

    def record(k, start, detail):
        data["steps"][k] = dict(start=start, end=now(), detail=detail)
        checkpoint(folder, data, "进行中")

    record("S01", data["captured"], "已校验范围与输入，网络 " + request.get("network", "offline"))
    tick = now()
    data["plan"] = make_plan(request)
    for target in targets:
        tid = target["id"]
        data["targets"].append({k: v for k, v in target.items() if k not in ("sources", "claims")})
        data["results"][tid] = {}
        try:
            data["prior"][tid] = store.recent(root, target)
        except (sqlite3.Error, OSError):
            data["prior"][tid] = "库不可用"
    record("S02", tick, f"{len(targets)} 个对象，冻结 {len(data['plan'])} 项检查")
    tick = now()
    rows = collect(
        request,
        started + budget * 0.8,
        lambda i, n: checkpoint(folder, data, f"原文检索进度 {i}/{n}"),
    )
    data["sources"] = rows
    record(
        "S03", tick, f"来源计划 {len(rows)} 项，打开 {sum(s['state'] == 'OPEN' for s in rows)} 项"
    )
    for i in range(4, 11):
        k = f"S{i:02}"
        tick = now()
        for t in targets:
            tid = t["id"]
            stage(
                k,
                t,
                [s for s in rows if s["target"] == tid],
                data["results"][tid],
                datetime.fromisoformat(data["captured"]).date(),
            )
        if k == "S04":
            by_quote = {}
            for result in data["results"].values():
                for c in result["claims"].values():
                    if c["family"] == "reviews":
                        by_quote.setdefault(" ".join(c["quote"].split()), []).append(c)
            for group in by_quote.values():
                if len({c["variant"] for c in group}) > 1:
                    for c in group:
                        c["disputed"] = True
        record(k, tick, "已逐对象检查，详见下表")
    for s in rows:
        s.pop("text", None)
    tick = now()
    data["timed_out"] = any(s["state"] == "NOT_RUN" for s in rows)
    persisted = False
    try:
        store.save(root, data)
        persisted = True
    except (OSError, sqlite3.Error):
        atomic(folder / "pending.json", store.encode(data))
    record("S11", tick, "已入库" if persisted else "写库失败，待重放")
    tick = now()
    data["elapsed"] = time.monotonic() - started
    data["steps"]["S12"] = dict(start=tick, end=now(), detail="检查输出前预检")
    # Validate the full draft from disk before recording the final receipt.
    publish(folder, data, persisted)
    record("S12", tick, "草稿回读通过，最终回执见 receipt.json")
    data["elapsed"] = time.monotonic() - started
    result = publish(folder, data, persisted)
    result["online"] = any(
        s.get("mode") == "network" and s["state"] in ("OPEN", "LEADS", "EMPTY") for s in rows
    )
    result["persisted"] = persisted
    return result


def worker(request, root, folder, started):
    try:
        result = process(request, root, folder, started)
        atomic(folder / "receipt.json", store.encode(result))
    except Exception as error:
        # Do not leak document contents, paths or tokens via exception text.
        atomic(folder / "failure.json", store.encode({"error": type(error).__name__}))


def run(request, root, worker_fn=worker):
    start = time.monotonic()
    validate(request)
    root = private_root(root)
    budget = float(request.get("deadline_seconds", 1800))
    if request.get("started_at"):
        age = (
            datetime.now(timezone.utc) - datetime.fromisoformat(request["started_at"])
        ).total_seconds()
        if age < 0 or age >= budget:
            raise ValueError("invalid or exhausted original deadline")
        start -= age
    folder = root / "runs" / uuid.uuid4().hex
    folder.mkdir(parents=True, mode=0o700)
    checkpoint(folder, {"steps": {}}, "已受理")
    atomic(folder / "plan.json", store.encode(make_plan(request)))
    proc = multiprocessing.get_context("spawn").Process(
        target=worker_fn, args=(request, root, folder, start)
    )
    proc.start()
    receipt = folder / "receipt.json"
    reserve = min(2.0, budget * 0.1)
    limit = start + budget - reserve
    try:
        while proc.is_alive() and time.monotonic() < limit and not receipt.exists():
            proc.join(timeout=0.05)
    finally:
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=0.4)
    if receipt.exists() and time.monotonic() <= start + budget:
        result = json.loads(receipt.read_text(encoding="utf-8"))
        result["elapsed_seconds"] = round(time.monotonic() - start, 3)
        atomic(receipt, store.encode(result))
        return result
    reason = "deadline" if time.monotonic() >= limit else "worker error"
    fallback = (
        (folder / "checkpoint.md").read_text(encoding="utf-8") + "\n停止原因 " + reason + "\n"
    )
    for name in ("coverage.md", "report.md"):
        atomic(folder / name, fallback)
    atomic(folder / "evidence.md", "# 本次未完成核验，不发布证据。\n")
    out = {
        "status": "BLOCKED",
        "reason": reason,
        "path": str(folder),
        "plan": make_plan(request),
        "elapsed_seconds": round(time.monotonic() - start, 3),
    }
    atomic(folder / "manifest.json", store.encode(out))
    return out


def replay(root, folder):
    folder = Path(folder).resolve()
    root = private_root(root)
    if folder.parent != root / "runs":
        raise ValueError("not a run in this private root")
    verify(folder)
    data = json.loads((folder / "pending.json").read_text(encoding="utf-8"))
    snapshot = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["snapshot"]
    for key in ("run", "request_hash", "targets", "results", "sources", "captured"):
        if snapshot[key] != data[key]:
            raise ValueError("replay package mismatch")
    store.save(root, data)
    atomic(folder / "replayed.json", store.encode({"run": data["run"], "at": now()}))
    return {"replayed": data["run"], "original_report": "unchanged"}


def watch(request, root, event=None):
    """One opt-in scheduler tick. Event IDs must come from an authenticated upstream."""
    cfg = request.get("watch", {})
    if cfg.get("enabled") is not True:
        return {"watch": "disabled"}
    if request.get("network") != "public_only":
        raise ValueError("watch requires an explicit online plan")
    root = private_root(root)
    token = digest(store.encode(request))
    event = digest(token + event) if event else None
    current = store.watch_state(root, token, event)
    if current.get("duplicate"):
        return {"watch": "duplicate"}
    if current.get("success") and not event:
        elapsed = (
            datetime.now(timezone.utc) - datetime.fromisoformat(current["success"])
        ).total_seconds()
        if elapsed < max(60, float(cfg.get("interval_seconds", 86400))):
            return {"watch": "not_due", **current}
    result = run(request, root)
    ok = bool(result.get("online") and result.get("persisted"))
    state = store.watch_state(root, token, event, ok, now(), Path(result["path"]).name)
    return dict(result, watch=state)
