"""Deterministic routing, with explicit overrides and budgeted recall."""
import json
import re
from db import BASE, DOMAINS, TOPICS, PACKS, cards, digest, encode, require, stamp

ALIASES = {
    "consumer": ["运动相机", "全景相机", "智能眼镜", "消费电子", "新品立项"],
    "hardware": ["设备", "智能硬件", "相机", "智能眼镜", "固件"],
    "app": ["app", "移动应用", "手机端"],
    "platform": ["平台", "权限体系", "多租户"],
    "imaging": ["相机", "拍摄", "录像", "录制", "影像"],
    "sync": ["同步", "重连"], "cloud": ["云服务", "云端"], "creator": ["创作者", "剪辑"]
}


def hit(term, text):
    if term.isascii() and term.isalnum():
        return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text) is not None
    return term in text


def registry():
    packs = {}
    for k in PACKS:
        path = BASE / "references" / ("domains" if k in DOMAINS else "topics") / (k+".json")
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
        require(obj["id"] == k and obj["version"] == "0.1.0" and obj["keywords"], "invalid pack")
        require(all(set(c) == {"id", "question", "metric", "conditions"} for c in obj["checks"]),
                "invalid check")
        require(len({c["id"] for c in obj["checks"]}) == len(obj["checks"]), "duplicate check")
        packs[k] = obj
    return packs


def plan(db, task, goal, primary=None, related=None, no_memory=False, omit=()):
    require(0 < len(goal.strip()) <= 2000, "goal required")
    packs = registry()
    parts = re.split(r"(?:不含|不要|不包括|不考虑|不涉及|不需要|不关注|排除|忽略|无需|不分析|不研究|不看|不评估|不讨论|跳过|\bexclude\b|\bwithout\b)", goal.lower())
    positive, negative = [parts[0]], []
    for part in parts[1:]:
        fragments = re.split(r"[，。；,;\n]", part, maxsplit=1)
        negative.append(fragments[0])
        positive.extend(fragments[1:])
    query = " ".join(positive)
    excluded = " ".join(negative)
    off = {r[0] for r in db.execute("SELECT pack FROM switches WHERE enabled=0")} if db else set()
    off.update(omit)
    off.update(k for k in PACKS if any(hit(w,excluded) for w in ALIASES[k])
               and not any(hit(w,query) for w in ALIASES[k]))
    matches = {k: sorted({w.lower() for w in ALIASES[k]+v["keywords"] if hit(w.lower(),query)})
               for k, v in packs.items() if k not in off}
    if primary:
        require(primary in matches and primary in DOMAINS, "primary disabled or unsupported")
    else:
        primary = next((d for d in ("platform", "app", "consumer", "hardware")
                        if d in matches and any(w in matches[d] for w in ALIASES[d])), None)
        if not primary:
            primary = max((d for d in DOMAINS if matches.get(d)), key=lambda d: len(matches[d]), default=None)
    if related is None:
        related = sorted((k for k in matches if matches[k] and k != primary),
                         key=lambda k: -len(matches[k]))[:2]
    require(len(set(related)) == len(related) <= 2 and primary not in related
            and all(k in matches for k in related), "unsupported related packs")
    selected = ([primary] if primary else []) + related
    checks = {}
    for k in selected:
        for c in packs[k]["checks"]:
            require(c["id"] not in checks, "duplicate id")
            checks[c["id"]] = c
    suggestions = []
    if db and not no_memory:
        for card in cards(db, active=True):
            overlap = set(card["domains"]) & set(selected)
            if not overlap and "general" not in card["domains"]:
                continue
            hits = [w for w in card["tags"] if hit(w,query)]
            if any(hit(w,excluded) for w in card["tags"]):
                continue
            if any(hit(w,query) for w in card["exclude"]) or (card["tags"] and not hits):
                continue
            rank = 4 * bool(hits) + 2 * (primary in overlap) + bool(overlap) + min(3,len(hits))
            suggestions.append(dict(id=card["id"], rev=card["rev"], kind=card["kind"],
                text=card["text"], boundary=card["boundary"], matched=hits, score=rank))
    chosen = []
    remaining = 2500
    for c in sorted(suggestions,key=lambda x: (-x["score"], x["id"])):
        if len(chosen) < 8 and len(encode(chosen + [c])) <= remaining:
            chosen.append(c)
    output = dict(task=task, primary=primary or "general", omitted=sorted(off),
                  packs={k:matches[k] or ["explicit"] for k in selected},
                  extra_checks=list(checks.values()), advisory_only=chosen,
                  deferred=[k for k in matches if matches[k] and k not in selected],
                  registry_hash=digest(packs))
    if db and not no_memory:
        trace = dict(packs=selected, registry_hash=output["registry_hash"],
                     cards=[[c["id"], c["rev"]] for c in chosen])
        db.execute("INSERT INTO history VALUES(?,?,?)", (task, encode(trace), stamp()))
        db.executemany("INSERT INTO usage VALUES(?,?,?,NULL)",
                       [(task,c["id"],c["rev"]) for c in chosen])
    return output
