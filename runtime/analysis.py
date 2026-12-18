"""Pure checks. No network, secret reading or model calls."""

import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from .sources import FAMILIES, norm, public

SCOPES = {
    "quick": {"tiers"},
    "single_deep": {"tiers", "features", "value", "technical", "reviews", "compliance"},
    "compare": {"tiers", "features", "value", "technical", "reviews", "compliance"},
    "technical": {"features", "value", "technical"},
    "strategy": {"tiers", "features", "value", "reviews"},
}
MODS = SCOPES["single_deep"]
STEPS = dict(
    tiers="S05", features="S06", value="S06", technical="S07", reviews="S08", compliance="S09"
)
ACTIONS = ("追平", "超越", "差异化", "跟进", "不做", "暂缓")
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")
PRIVATE = re.compile(
    r"(?i)(?:[a-z]:[\\/]|[/\\]users[/\\]|@|token=|password=|api[_ -]?key|gh[pousr]_|https?:|[\\<>]|\d{10,})"
)


def need(test, msg):
    if not test:
        raise ValueError(msg)


def filled(obj, fields):
    return all(
        isinstance(obj.get(k), str)
        and obj[k].strip() not in ("", "未知", "待定", "待测", "?", "N/A")
        for k in fields.split()
    )


def unique(rows):
    ids = [item["id"] for item in rows]
    need(all(ID.fullmatch(s) for s in ids) and len(ids) == len(set(ids)), "invalid or duplicate id")


def validate(r):
    need(r.get("mode") in SCOPES and filled(r, "decision"), "mode and decision required")
    need(r.get("network", "offline") in ("offline", "public_only"), "bad network mode")
    need(0 < r.get("deadline_seconds", 1800) <= 1800, "bad deadline")
    need(
        set(r.get("required", [])) <= MODS | {"industry_db", "coverage"}, "unknown required module"
    )
    need(set(r.get("providers", [])) <= {"github", "brave"}, "unsupported search provider")
    need(r.get("visibility", "private") == "private", "private output only")
    targets = r["targets"]
    need(0 < len(targets) <= 12, "split into batches of 1-12")
    unique(targets)
    need(
        len(
            {
                tuple(t.get(k) for k in ("public_name", "model", "market", "version", "bundle"))
                for t in targets
            }
        )
        == len(targets),
        "duplicate product variant",
    )
    for t in targets:
        need(filled(t, "public_name"), "public_name required")
        name = t["public_name"]
        need(
            len(name) <= 100 and not PRIVATE.search(name) and name.isprintable(),
            "invalid public label",
        )
        if t.get("public_repo"):
            need(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", t["public_repo"]), "bad repo")
        for key in ("sources", "claims", "features", "reviews"):
            unique(t.get(key, []))
        need(len(t.get("sources", [])) <= 60, "source plan too large")
        for s in t.get("sources", []):
            need(s["family"] in FAMILIES, "bad source family")
            need(
                not set(s)
                - {
                    "id",
                    "family",
                    "url",
                    "text",
                    "origin",
                    "published",
                    "locator",
                    "scope",
                    "provider",
                    "query",
                    "result",
                    "ttl_hours",
                },
                "unknown source fields",
            )
            need(0 < s.get("ttl_hours", 24) <= 8760, "invalid TTL")
            if s.get("url"):
                public(s["url"])
            if s.get("provider"):
                need(
                    s["provider"] == "host"
                    and s.get("result") in ("BLOCKED", "EMPTY", "LEADS")
                    and filled(s, "query")
                    and not s.get("text"),
                    "invalid host log",
                )
            else:
                need(
                    s.get("url") or filled(s, "text locator"), "need url or local text with locator"
                )
            if s.get("published"):
                need(date.fromisoformat(s["published"][:10]) <= date.today(), "future source date")
            if s.get("text"):
                need(
                    len(s["text"]) <= 250000 and filled(s, "locator"),
                    "supply a short located extract",
                )
        for c in t.get("claims", []):
            need(
                filled(c, "source quote locator")
                and len(c["quote"]) <= 400
                and c["grade"] in ("A", "B", "C"),
                "bad quote or grade",
            )
    return r


def evidence(t, rows):
    accepted, rejected, origins = {}, {}, {}
    # A repost must not count as independent. Merge on content, canonical URL or stated origin.
    for row in rows:
        if row["state"] != "OPEN":
            continue
        keys = [row["hash"], row["url"]]
        if row.get("origin"):
            keys.append(row["origin"])
        groups = {origins[k] for k in keys if k in origins}
        group = min(groups) if groups else row["id"]
        for k, v in list(origins.items()):
            if v in groups:
                origins[k] = group
        origins.update(dict.fromkeys(keys, group))
    for row in rows:
        if row["state"] == "OPEN":
            row["group"] = origins[row["url"]]
    by_id = {r["id"]: r for r in rows}
    for c in t.get("claims", []):
        s = by_id.get(c["source"])
        q = norm(c["quote"])
        reason = None
        if not s or s["state"] != "OPEN":
            reason = "原文不可用"
        elif not q or q not in s["text"]:
            reason = "原文不含该摘录"
        elif (
            c.get("reviewed") is not True
            or c.get("variant") != t.get("model")
            or not t.get("model")
        ):
            reason = "型号或原意待复核"
        elif s.get("published") and s["published"][:10] > date.today().isoformat():
            reason = "来源日期异常"
        elif c["grade"] == "A" and s["family"] not in ("registry", "technical"):
            reason = "证据等级与来源不符"
        if reason:
            rejected[c["id"]] = reason
        else:
            accepted[c["id"]] = dict(
                c, family=s["family"], group=s["group"], url=s["url"], hash=s["hash"]
            )
    return accepted, rejected


def refs(item, claims):
    ids = item.get("refs")
    return bool(
        isinstance(ids, list)
        and ids
        and all(k in claims and not claims[k].get("disputed") for k in ids)
    )


def classify(card, claims):
    tier = "待定"
    if refs(card, claims) and filled(card, "relationship use"):
        if (
            filled(card, "task buyer replacement")
            and card.get("available") is True
            and card.get("substitutable") is True
            and card.get("replacement_ref") in card["refs"]
            and not re.search(r"无法|不能|不支持|不可|not replaceable", card["replacement"], re.I)
        ):
            tier = "T1"
        elif filled(card, "overlap constraint"):
            tier = "T2"
        elif filled(card, "reference"):
            tier = "T3"
    impact = card.get("impact", {})
    criteria = ["attention", "adoption", "reuse", "persistence"]
    matched = [
        claims[impact[k]]
        for k in criteria
        if impact.get(k) in claims and not claims[impact[k]].get("disputed")
    ]
    qualifies = (
        len(matched) == 4
        and filled(impact, "cohort window threshold countercheck")
        and len({x["family"] for x in matched}) >= 2
        and len({x["group"] for x in matched}) >= 2
    )
    return {
        "tier": tier,
        "use": card.get("use", "未知") if refs(card, claims) else "未知",
        "impact": "行业现象级候选（需复核）" if qualifies else "未证实",
    }


def review_stats(t, claims):
    counts, seen, events, topics = Counter(), set(), defaultdict(dict), defaultdict(Counter)
    rows = []
    for item in t.get("reviews", []):
        bucket = item.get("bucket", "uncertain")
        c = claims.get(item.get("ref"))
        if not c or c.get("disputed") or c["family"] != "reviews":
            bucket = "uncertain"
        elif bucket in ("off_model", "promotion", "question", "uncertain"):
            pass
        elif bucket != "valid" or not filled(item, "event platform"):
            bucket = "uncertain"
        elif norm(c["quote"]) in seen:
            bucket = "duplicate"
        elif not item.get("topics") or not set(item["topics"].values()) <= {
            "positive",
            "negative",
            "neutral",
            "mixed",
            "unknown",
        }:
            bucket = "uncertain"
        else:
            seen.add(norm(c["quote"]))
            themes = events[item["event"]]
            if themes:
                bucket = "merged"
            for topic, mood in item["topics"].items():
                old = themes.get(topic, "unknown")
                if old == "unknown":
                    themes[topic] = mood
                elif mood not in ("unknown", old):
                    themes[topic] = "mixed"
        counts[bucket] += 1
        rows.append(dict(id=item["id"], bucket=bucket, ref=item.get("ref")))
    for themes in events.values():
        for topic, mood in themes.items():
            topics[topic][mood] += 1
    return {
        "raw": len(rows),
        "buckets": dict(counts),
        "valid": counts["valid"],
        "ledger": rows,
        "themes": {
            k: dict(
                moods=dict(v),
                mentions=sum(v.values()),
                classified=sum(v.values()) - v["unknown"],
                negative=v["negative"],
            )
            for k, v in topics.items()
        },
    }


def verify_document(t, doc, claims, today):
    c = claims.get(doc.get("ref"))
    if not c or c.get("disputed"):
        return "待核查"
    if c["family"] != "registry" or c["grade"] != "A":
        return "仅来源声明"
    if (
        doc.get("scope") != "product"
        or doc.get("name") != t.get("model")
        or doc.get("market") != t.get("market")
    ):
        return "范围不匹配"
    if doc.get("holder") != t.get("holder") or not filled(
        doc, "holder issuer number kind checked status"
    ):
        return "主体或字段待核查"
    quote = c["quote"]
    if re.search(
        r"(?i)暂停|撤[销回]|注销|过期|吊销|作废|失效|无效|未生效|否决|不适用|不可用|未获|不再有效|expired|cancelled|revoked|suspended|invalid|inactive|not\s+(?:currently\s+)?(?:active|valid)",
        quote,
    ):
        return "状态冲突待复核"
    if not all(
        re.search(r"(?<![A-Za-z0-9_.-])" + re.escape(doc[k]) + r"(?![A-Za-z0-9_.-])", quote)
        for k in ("name", "number", "holder", "status")
    ):
        return "编号、主体或状态缺少原文"
    if doc["status"] == "有效" and "有效" not in quote.replace("有效期", ""):
        return "状态待核查"
    try:
        if date.fromisoformat(doc["checked"]) > today:
            return "日期待核查"
        if doc.get("expires") and date.fromisoformat(doc["expires"]) < today:
            return "已过期"
    except ValueError:
        return "日期待核查"
    if not doc.get("expires") and re.search(r"有效期|expires|valid until", quote, re.I):
        return "日期待核查"
    if doc.get("expires") and doc["expires"] not in c["quote"]:
        return "日期待核查"
    if not re.search(r"(?<![\w.-])" + re.escape(doc["name"]) + r"(?![\w.-])", c["quote"]):
        return "型号后缀待核查"
    if doc["status"] not in ("有效", "Active", "Valid"):
        return "状态待复核"
    return "记录匹配（仅限所列文件）"


def costs(t, claims):
    """Subtotal only, never turn an incomplete bill into a total or profit."""
    groups = defaultdict(Decimal)
    missing = []
    for line in t.get("bom", []):
        c = claims.get(line.get("ref"))
        if (
            not c
            or c.get("disputed")
            or c["family"] != "trade"
            or not filled(line, "part currency scenario unit_price")
            or type(line.get("qty")) != int
            or not 0 < line["qty"] <= 1_000_000
            or not re.fullmatch(r"\d{1,12}(?:\.\d{1,6})?", line["unit_price"])
            or not re.fullmatch(r"[A-Z]{3}", line["currency"])
        ):
            missing.append(line.get("part", "未知项"))
            continue
        price = re.escape(line["unit_price"])
        currency = line["currency"]
        if not re.search(
            r"(?<![0-9.,])(?:"
            + price
            + r"\s*"
            + currency
            + "|"
            + currency
            + r"\s*"
            + price
            + r")(?![0-9.])",
            c["quote"],
        ):
            missing.append(line["part"])
            continue
        groups[(line["scenario"], currency)] += Decimal(line["unit_price"]) * line["qty"]
    return {"known": [[k[0], k[1], str(v)] for k, v in groups.items()], "missing": missing}


def stage(step, t, rows, out, today):
    if step == "S04":
        out["claims"], out["rejected"] = evidence(t, rows)
        return
    claims = out["claims"]
    if step == "S05":
        out["ranking"] = classify(t.get("tier", {}), claims)
    elif step == "S06":
        features = {}
        for f in t.get("features", []):
            verified = refs(f, claims)
            features[f["id"]] = {
                "path": verified and filled(f, "task module action rule entry result"),
                "recovery": verified
                and filled(f, "failure recovery")
                and f.get("recovery_ref") in f["refs"],
                "value": verified
                and filled(f, "actor baseline mechanism metric side_effect alternative test stop"),
            }
        out["features"] = features
    elif step == "S07":
        out["costs"] = costs(t, claims)
        metrics = []
        for m in t.get("observations", []):
            c = claims.get(m.get("ref"))
            if (
                c
                and not c.get("disputed")
                and filled(m, "metric value unit conditions statistic")
                and re.fullmatch(r"-?\d+(?:\.\d+)?", m["value"])
                and re.search(
                    r"(?<![0-9.,+-])"
                    + re.escape(m["value"])
                    + r"\s*"
                    + re.escape(m["unit"])
                    + r"(?![a-zA-Z0-9/])",
                    c["quote"],
                )
            ):
                metrics.append(m)
        # Quarantine conflicting values rather than selecting the last measurement.
        grouped = defaultdict(list)
        for m in metrics:
            grouped[tuple(m[k] for k in ("metric", "unit", "conditions", "statistic"))].append(m)
        out["observations"] = [v[0] for v in grouped.values() if len({m["value"] for m in v}) == 1]
        out["conflicts"] = [v for v in grouped.values() if len({m["value"] for m in v}) > 1]
    elif step == "S08":
        out["reviews"] = review_stats(t, claims)
    elif step == "S09":
        out["documents"] = [
            dict(doc=d, match=verify_document(t, d, claims, today)) for d in t.get("documents", [])
        ]
    elif step == "S10":
        decisions = []
        for d in t.get("decisions", []):
            feature = out["features"].get(d.get("feature"), {})
            strong = (
                refs(d, claims)
                and feature.get("value")
                and feature.get("path")
                and filled(d, "why counter cost test stop acceptance")
                and d.get("action") in ACTIONS
            )
            if d.get("action") == "追平":
                strong = (
                    strong
                    and filled(d, "our_baseline procurement_gate")
                    and d.get("gap_ref") in d["refs"]
                    and d.get("gate_ref") in d["refs"]
                    and d["gap_ref"] != d["gate_ref"]
                    and claims[d["gap_ref"]]["family"] == "technical"
                    and claims[d["gate_ref"]]["family"] == "trade"
                )
            decisions.append(
                {"action": d["action"] if strong else "暂缓", "ok": bool(strong), "item": d}
            )
        out["decisions"] = decisions
