"""Independent, per-object coverage. A missing row never reduces the denominator."""

from collections import Counter

from .analysis import MODS, SCOPES, STEPS, filled
from .sources import FAMILIES

TITLES = [
    "范围与权限",
    "对象与历史",
    "来源计划",
    "证据核对",
    "定位分级",
    "功能及价值",
    "技术成本",
    "口碑",
    "资质",
    "决策",
    "持久化",
    "交付检查",
]
LABELS = dict(
    tiers="分级依据",
    features="任务路径",
    value="价值假设",
    technical="同条件技术资料",
    reviews="评价样本",
    compliance="资质范围",
)


def required(r):
    return SCOPES[r["mode"]] | (set(r.get("required", [])) & MODS)


def make_plan(r):
    plan = []
    for t in r["targets"]:
        tid = t["id"]

        def add(step, name):
            plan.append([tid, step, name])

        add("S01", "范围与权限")
        add("S02", "型号和市场")
        for family in FAMILIES:
            add("S03", family)
        add("S04", "原文定位")
        for mod in sorted(MODS):
            add(STEPS[mod], mod)
        for f in t.get("features", []):
            for sub in ("path", "recovery", "value"):
                add("S06", f["id"] + "/" + sub)
        for i, _ in enumerate(t.get("documents", [])):
            add("S09", "file/" + str(i))
        add("S10", "决策可追溯")
        add("S11", "快照回读")
        add("S12", "文件校验")
    return sorted(plan, key=lambda x: (x[1], x[0], x[2]))


def calculate(data, persisted, verified):
    needed = required(data)
    checks = []
    for tid, step, name in make_plan(data):
        t = next(t for t in data["targets"] if t["id"] == tid)
        res = data["results"][tid]
        sources = [s for s in data["sources"] if s["target"] == tid]
        f = res["features"]
        claims = res["claims"]
        state = "PASS"
        attempted = True
        note = ""
        if step == "S02" and not filled(t, "model market"):
            state, note = "PARTIAL", "需要准确型号和市场"
        elif step == "S02" and not filled(t, "version"):
            state, note = "PARTIAL", "版本未列，不能直接对标"
        elif step == "S03":
            hits = [s for s in sources if s["family"] == name]
            attempted = any(s["attempted"] for s in hits)
            if not hits or all(s["state"] == "NOT_RUN" for s in hits):
                state, note = "NOT_RUN", "补充检索或访问受阻记录"
            elif not any(s["state"] == "OPEN" for s in hits):
                state, note = "BLOCKED", "没有打开原文，补查其他来源"
            elif any(s["state"] in ("BLOCKED", "NOT_RUN") for s in hits):
                state, note = "PARTIAL", "计划中的来源未全部访问"
        elif step == "S04":
            if res["rejected"]:
                state, note = "FAIL", "有摘录未通过，已从结论剔除"
            elif not claims:
                state, note = "BLOCKED", "需核对原文和版本"
            elif any(c.get("disputed") for c in claims.values()):
                state, note = "PARTIAL", "存在冲突，保留反证"
        elif name in MODS:
            adequate = {
                "tiers": res["ranking"]["tier"] != "待定",
                "features": bool(f) and all(x["path"] and x["recovery"] for x in f.values()),
                "value": bool(f) and all(x["value"] for x in f.values()),
                "technical": not res["costs"]["missing"]
                and bool(res["observations"])
                and len(res["observations"]) == len(t.get("observations", [])),
                "reviews": bool(res["reviews"]["valid"]) and filled(t, "sampling"),
                "compliance": bool(res["documents"])
                and all(x["match"].startswith("记录匹配") for x in res["documents"]),
            }[name]
            if name not in needed:
                note = "仅筛查，" + ("有材料" if adequate else "证据不足，不作专项结论")
            elif not adequate:
                state, note = "PARTIAL", "补充" + LABELS[name] + "并核实"
        elif step == "S06":
            fid, sub = name.split("/")
            if not f[fid][sub]:
                state, note = "PARTIAL", "缺少功能原文、恢复路径或价值验证字段"
        elif step == "S09":
            match = res["documents"][int(name.split("/")[1])]["match"]
            if not match.startswith("记录匹配"):
                state = "FAIL" if match in ("范围不匹配", "已过期") else "PARTIAL"
                note = match + "，复查签发方与适用范围"
        elif step == "S10" and (not res["decisions"] or not all(d["ok"] for d in res["decisions"])):
            state, note = "PARTIAL", "仅作探索，补充反证、成本与停止条件"
        elif step == "S11" and not persisted:
            state, note = "FAIL", "未入库，核对重放包"
        elif step == "S12" and not verified:
            state, note = "NOT_RUN", "尚未核验交付文件"
            attempted = False
        checks.append(
            dict(target=tid, step=step, name=name, state=state, note=note, attempted=attempted)
        )
    return checks


def status(data, checks):
    if any(not filled(t, "market model") for t in data["targets"]):
        return "NEEDS_CONTEXT"
    if not any(
        not c.get("disputed") for o in data["results"].values() for c in o["claims"].values()
    ):
        return "BLOCKED"
    if (
        not all(x["state"] == "PASS" for x in checks)
        or data.get("timed_out")
        or data.get("reviewed") is not True
        or data.get("network") != "public_only"
        or not any(s.get("mode") == "network" and s["state"] == "OPEN" for s in data["sources"])
    ):
        return "DONE_WITH_CONCERNS"
    return "DONE"


def summary(checks):
    passed = sum(c["state"] == "PASS" for c in checks)
    tried = sum(c["attempted"] for c in checks)
    return f"已尝试 {tried}/{len(checks)}，通过 {passed}/{len(checks)}"


def assert_valid(data, checks, persisted):
    if make_plan(data) != data["plan"] or checks != calculate(data, persisted, True):
        raise ValueError("coverage differs from frozen plan or results")
    if set(data["steps"]) != {f"S{i:02}" for i in range(1, 13)}:
        raise ValueError("missing step log")
    for tid, result in data["results"].items():
        r = result["reviews"]
        if (
            sum(r["buckets"].values()) != r["raw"]
            or r["raw"] != len(r["ledger"])
            or Counter(i["bucket"] for i in r["ledger"]) != r["buckets"]
        ):
            raise ValueError("invalid review totals")
        for v in r["themes"].values():
            if not (0 <= v["negative"] <= v["classified"] <= v["mentions"] <= r["valid"]):
                raise ValueError("invalid theme denominator")
        src = {s["id"]: s for s in data["sources"] if s["target"] == tid}
        for c in result["claims"].values():
            s = src[c["source"]]
            if s["state"] != "OPEN" or s["hash"] != c["hash"] or not c["locator"].strip():
                raise ValueError("broken source")
