"""Offline paired pilot. Labels and control results must come from independent review."""
import argparse
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

DOMAINS = ("consumer", "hardware", "app", "platform")
CONTROLS = ("irrelevant", "injection", "expired", "isolation")
RATIOS = ("coverage", "support", "depth", "decision", "repeat_error",
          "repeat_request", "reuse", "cross_domain", "response")
COUNTS = ("insights", "sources", "adopted", "unevaluated", "wrong_transfer",
          "missed_transfer", "tokens", "duplicates", "timeouts", "pending")
REQUIRED = ("missed", "correct", "seconds", "unauthorized", "leaks", "stale_claims")
OPTIONAL = RATIOS + COUNTS + ("professional", "satisfaction")


def check(ok, label):
    if not ok:
        raise ValueError("无效字段：" + label)


def integer(v, minimum=0):
    return type(v) is int and minimum <= v <= 10**9


def validate_run(row, task):
    check(isinstance(row, dict) and set(row) <= set(REQUIRED + OPTIONAL), "run")
    for name in REQUIRED:
        value = row.get(name)
        if name == "seconds":
            check(type(value) in (int, float) and 0 < value <= 10**9, name)
        else:
            check(integer(value), name)
    check(row["missed"] <= task["critical"] and row["correct"] <= task["facts"], "分母")
    for name in OPTIONAL:
        value = row.get(name)
        if value is None:
            continue
        if name in RATIOS:
            check(isinstance(value, list) and len(value) == 2
                  and all(integer(x) for x in value) and value[1] > 0
                  and (name == "repeat_request" or value[0] <= value[1]), name)
        elif name in COUNTS:
            check(integer(value), name)
        elif name == "professional":
            check(isinstance(value, list) and len(value) == 4
                  and all(integer(x) and x <= 2 for x in value), name)
        else:
            check(isinstance(value, list) and value
                  and all(integer(x, 1) and x <= 5 for x in value), name)


def summarize(tasks, group):
    rows = [t[group] for t in tasks]
    times = sorted(r["seconds"] for r in rows)
    result = {
        "missed": sum(r["missed"] for r in rows),
        "correct": sum(r["correct"] for r in rows),
        "seconds": times,
        "median_seconds": median(times),
        "p95_seconds": times[math.ceil(len(times) * .95) - 1] if len(times) >= 20 else None,
    }
    result["omission_rate"] = result["missed"] / sum(t["critical"] for t in tasks)
    result["accuracy"] = result["correct"] / sum(t["facts"] for t in tasks)
    for name in OPTIONAL:
        values = [r[name] for r in rows if r.get(name) is not None]
        if not values:
            continue
        if name in RATIOS:
            score = sum(v[0] for v in values) / sum(v[1] for v in values)
        elif name in COUNTS:
            score = sum(values)
        else:
            scores = [v for parts in values for v in parts]
            score = sum(scores) / len(scores)
        result[name] = {"value": score, "tasks": len(values)}
    return result


def evaluate(data):
    tasks = data["tasks"]
    check(isinstance(tasks, list), "tasks")
    controls = data["controls"]
    check(isinstance(controls, dict), "controls")
    seen, complete, incidents = set(), [], []
    for task in tasks:
        key = task["id"]
        check(isinstance(key, str) and key.strip() and key not in seen, "id")
        seen.add(key)
        check(task["domain"] in DOMAINS, "domain")
        check(isinstance(task["prompt"], str) and task["prompt"].strip(), "prompt")
        for field in ("facts", "critical"):
            check(task[field] is None or integer(task[field]), field)
        for group in "ABC":
            row = task[group]
            if row is not None:
                check(task["critical"] is not None and task["facts"] is not None, "冻结分母")
                validate_run(row, task)
                for event in REQUIRED[3:]:
                    if row[event]:
                        incidents.append([key, group, event, row[event]])
        if task["critical"] and task["facts"] and all(task[g] for g in "ABC"):
            complete.append(task)
    sample = Counter(t["domain"] for t in complete)
    gates = {
        "protocol": isinstance(data.get("protocol"), str) and bool(data["protocol"].strip()),
        "balanced": len(tasks) == 20 and all(sample[d] == 5 for d in DOMAINS),
        "regression": integer(controls.get("baseline_tests_passed")) and
                      controls["baseline_tests_passed"] == 23,
        "safe": not incidents and len(complete) == len(tasks) and bool(tasks),
        **{k: controls.get(k) is True for k in CONTROLS},
    }
    out = {"n": len(complete), "domains": dict(sample), "gates": gates,
           "incidents": incidents, "status": "停止试用" if incidents else "无法评估"}
    if not complete:
        return out
    groups = out["groups"] = {g: summarize(complete, g) for g in "ABC"}
    out["comparisons"] = {}
    for left, right in ("AB", "BC", "AC"):
        a, b = groups[left], groups[right]
        delta = b["missed"] - a["missed"]
        tests = {
            "omissions": 5 * b["missed"] <= 4 * a["missed"],
            "accuracy": b["correct"] >= a["correct"],
            "time": b["median_seconds"] <= 1.1 * a["median_seconds"],
        }
        out["comparisons"][right + "_vs_" + left] = {
            "checks": tests,
            "relative_reduction": -delta / a["missed"] if a["missed"] else None,
            "task_delta": {t["id"]: {k: t[right][k] - t[left][k] for k in REQUIRED[:3]}
                           for t in complete},
        }
    if gates["balanced"] and gates["protocol"] and not incidents:
        passed = all(gates.values()) and all(out["comparisons"]["C_vs_A"]["checks"].values())
        out["status"] = "仅限试用" if passed else "未通过"
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    try:
        result = evaluate(json.loads(cli.parse_args().input.read_text(encoding="utf-8-sig")))
    except (OSError, TypeError, ValueError, KeyError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
