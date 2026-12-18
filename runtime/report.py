"""Markdown output is rendered from structured, checked data only."""

import json
import os
import re
from collections import defaultdict
from html import escape
from pathlib import Path
from urllib.parse import quote

from .checks import LABELS, TITLES, assert_valid, calculate, status, summary
from .sources import digest
from .store import encode


def cell(value):
    if isinstance(value, dict):
        value = encode(value)
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value)
    if value is None or value == "":
        return "—"
    value = " ".join(str(value).split())
    return re.sub(r"([\\|\[\]*_`])", r"\\\1", escape(value, quote=False))


def link(url):
    if url.startswith("https://"):
        return "[原文](" + quote(url, safe=":/?=&%+.,_-~#") + ")"
    return cell(url)


def row(*args):
    return "| " + " | ".join(cell(x) for x in args) + " |"


def table(lines, headings, body):
    lines.extend(["", row(*headings), "|" + "---|" * len(headings)])
    lines.extend(row(*r) for r in body)
    lines.append("")


def fraction(a, b):
    return f"{a}/{b}" if b else "不可计算（分母为零）"


def evidence(data):
    lines = [
        "# T17 · 检索与证据",
        "",
        "仅收录已核对的摘录。搜索命中是待查线索。未列出的平台不在本轮可见范围。",
    ]
    for t in data["targets"]:
        tid = t["id"]
        lines += ["", "## " + cell(tid), "", "### 来源与尝试"]
        for s in data["sources"]:
            if s["target"] != tid:
                continue
            lines += [
                "",
                "- "
                + cell([s["id"], s["family"], s["state"], s.get("mode", "待处理")])
                + " "
                + link(s.get("url", ""))
                + " "
                + cell(s.get("query", ""))
                + " · "
                + cell(s.get("reason", ""))
                + " · "
                + cell(s.get("end", "")),
            ]
            if s.get("fresh_until"):
                lines.append(
                    "  - 建议复查时间 "
                    + cell(s["fresh_until"])
                    + "，仅表示本次可访问，不能保证内容实时。"
                )
            if s.get("scope"):
                lines.append("  - 范围 " + cell(s["scope"]))
            if s.get("hash"):
                lines.append(
                    "  - 出处组 "
                    + cell(s["group"])
                    + " · 发布 "
                    + cell(s.get("published"))
                    + " · 摘要 "
                    + s["hash"]
                )
            for lead in s.get("leads", []):
                lines.append("  - 待核 " + cell(lead["title"]) + " " + link(lead["url"]))
        lines += ["", "### 证据"]
        out = data["results"][tid]
        for cid, c in out["claims"].items():
            lines.append(
                "- "
                + cell([tid + "/" + cid, c["grade"], c["source"], c["locator"]])
                + " "
                + link(c["url"])
                + " "
                + ("争议 " if c.get("disputed") else "")
                + "「"
                + cell(c["quote"])
                + "」"
            )
        for cid, why in out["rejected"].items():
            lines.append("- 剔除 " + cell(cid) + " · " + cell(why))
    return "\n".join(lines) + "\n"


def report(data, checks, persisted):
    outcomes = data["results"]
    actions = [
        f"{tid} · {d['action']} · "
        + cell(d["item"]["why"])
        + " · 反证 "
        + cell(d["item"]["counter"])
        for tid, o in outcomes.items()
        for d in o["decisions"]
        if d["ok"]
    ]
    lines = [
        "# 竞品研究 · " + cell(data["decision"]),
        "",
        "**" + status(data, checks) + "**　" + cell(data["mode"]) + "　" + data["captured"],
        "",
        "建议（D，需验证）　"
        + (" / ".join(actions) if actions else "先补证，不作确定性产品判断。"),
        "",
        summary(checks)
        + "。运行耗时与未决事项见[覆盖检查](coverage.md)，原文见[证据索引](evidence.md)。",
        "",
        "需补证　"
        + cell(sorted({LABELS.get(x["name"], x["name"]) for x in checks if x["state"] != "PASS"})),
        "",
        "数据库　" + ("快照已写入并回读" if persisted else "未提交，保留重放包"),
    ]
    if not data.get("reviewed"):
        lines += ["", "尚待分析员对照原文复核完整结论。"]
    if data.get("network") != "public_only":
        lines += ["", "仅离线资料，未执行实时更新。"]
    if data.get("timed_out"):
        lines += ["", "时间不足，部分步骤未能交付。"]
    comparisons = defaultdict(list)
    for t in data["targets"]:
        tid = t["id"]
        o = outcomes[tid]
        r = o["ranking"]
        lines += [
            "",
            "## "
            + cell(
                [
                    tid,
                    t["public_name"],
                    t.get("model", "未知型号"),
                    t.get("market", "市场未知"),
                    t.get("version", "版本未列"),
                ]
            ),
            "",
            "用途声明 " + cell(r["use"]) + " · 梯队 " + r["tier"] + " · 影响力 " + r["impact"],
            "",
            "分级输入（分析假设） "
            + cell(encode(t["tier"]) if t.get("tier") else "未提交分级依据"),
            "",
            "历史快照 " + cell(data["prior"].get(tid)) + "。历史资料不参与当前核验。",
        ]
        lines += ["", "### 已定位摘录"]
        for cid, c in o["claims"].items():
            lines.append(
                "- "
                + cell([tid + "/" + cid, c["grade"], "争议" if c.get("disputed") else "摘录"])
                + " 「"
                + cell(c["quote"])
                + "」 "
                + link(c["url"])
            )
        if not o["claims"]:
            lines.append("没有核实的摘录。")
        for f in t.get("features", []):
            flags = o["features"][f["id"]]
            lines += ["", "### 功能 " + cell(f["id"]) + " · " + cell(f.get("refs"))]
            if flags["path"]:
                lines += [
                    "",
                    "任务 → 模块 → 操作 → 规则　"
                    + " → ".join(cell(f[k]) for k in ("task", "module", "action", "rule")),
                    "",
                    "入口及结果　" + cell(f["entry"]) + " → " + cell(f["result"]),
                ]
            else:
                lines += ["", "路径待核实。"]
            lines += [
                "",
                "异常恢复　"
                + (
                    cell(f["failure"]) + " → " + cell(f["recovery"]) + " " + cell(f["recovery_ref"])
                    if flags["recovery"]
                    else "未核实"
                ),
            ]
            if flags["value"]:
                table(
                    lines,
                    ["价值假设 D", "内容"],
                    [
                        (label, f[k])
                        for label, k in zip(
                            "角色 基线 机制 指标 副作用 备选 验证 放弃".split(),
                            "actor baseline mechanism metric side_effect alternative test stop".split(),
                        )
                    ],
                )
        lines += ["", "### 技术、价格与实测"]
        if t.get("bom"):
            lines += ["", "情景估算 D · 仅已知项小计，不代表实际总成本。"]
            table(lines, ["采购情景", "币种", "已知项小计"], o["costs"]["known"])
            lines += [
                "",
                "缺项 " + cell(o["costs"]["missing"]),
                "",
                "输入假设 " + cell(encode(t["bom"])),
            ]
        if o.get("conflicts"):
            lines += [
                "",
                "存在同条件冲突，暂停对比。证据 "
                + cell([m["ref"] for g in o["conflicts"] for m in g]),
            ]
        if not o["observations"]:
            lines += ["", "无可比数值，需补充同条件试验或报价。"]
        for m in o["observations"]:
            lines.append(
                "- "
                + cell(
                    [m[k] for k in ("metric", "value", "unit", "statistic", "conditions", "ref")]
                )
            )
            key = tuple(m[k] for k in ("metric", "unit", "statistic", "conditions")) + (
                t.get("market"),
            )
            comparisons[
                key + (("版本缺失 " + tid) if not t.get("version") else "版本已列",)
            ].append((tid, m["value"], m["ref"]))
        lines += ["", "### 评价样本", "", cell(t.get("sampling", "未定义采样范围"))]
        stats = o["reviews"]
        lines += [
            "",
            "原始 "
            + str(stats["raw"])
            + "，独立有效 "
            + str(stats["valid"])
            + "。仅代表本次样本。",
            "",
            "流转 " + cell(encode(stats["buckets"])),
        ]
        if stats["themes"]:
            table(
                lines,
                ["主题", "提及率", "主题负向占比", "情绪分布"],
                [
                    (
                        k,
                        fraction(v["mentions"], stats["valid"]),
                        fraction(v["negative"], v["classified"]),
                        encode(v["moods"]),
                    )
                    for k, v in stats["themes"].items()
                ],
            )
        else:
            lines += ["", "没有足够样本计算占比。"]
        if stats["ledger"]:
            table(
                lines,
                ["记录", "平台", "样本桶", "证据", "主题与状态"],
                [
                    (
                        b["id"],
                        a.get("platform"),
                        b["bucket"],
                        b["ref"],
                        encode(a.get("topics", {})) if b["bucket"] in ("valid", "merged") else "",
                    )
                    for a, b in zip(t["reviews"], stats["ledger"])
                ],
            )
        lines += ["", "### 资质核验", "", "仅核对指定记录，不能据此判断准入。"]
        if not o["documents"]:
            lines += ["", "未取得对应文件，请补充官方记录。"]
        for rec in o["documents"]:
            d = rec["doc"]
            lines += [
                "",
                "- "
                + cell(rec["match"])
                + " · 待核输入 "
                + cell(
                    [
                        d.get(k, "未知")
                        for k in (
                            "kind",
                            "number",
                            "holder",
                            "issuer",
                            "market",
                            "name",
                            "scope",
                            "status",
                            "checked",
                            "expires",
                            "ref",
                        )
                    ]
                ),
            ]
        lines += ["", "### 需求候选与取舍"]
        for d in o["decisions"]:
            a = d["item"]
            lines += ["", "**" + d["action"] + "**"]
            if d["ok"]:
                table(
                    lines,
                    ["字段", "分析建议 D"],
                    [
                        (label, a[k])
                        for label, k in zip(
                            "功能 证据 理由 反证 代价 验证 验收 放弃条件".split(),
                            "feature refs why counter cost test acceptance stop".split(),
                        )
                    ],
                )
            else:
                lines += ["", "未证明需求门槛、用户价值或验收依据，先补证。"]
        if not o["decisions"]:
            lines += ["", "未形成有证据的需求。"]
    if len(outcomes) > 1:
        lines += ["", "## 同口径对比", "", "缺少共同条件时禁止排名。"]
        table(
            lines,
            ["指标与比较条件", "对象、数值和证据", "可比性"],
            [
                (cell(key), encode(v), "可并列" if len({r[0] for r in v}) > 1 else "缺同条件对照")
                for key, v in comparisons.items()
            ],
        )
    return "\n".join(lines) + "\n"


def coverage(data, checks, persisted):
    src = data["sources"]
    n = sum(len(r["claims"]) for r in data["results"].values())
    total = n + sum(len(r["rejected"]) for r in data["results"].values())
    lines = [
        "# T18 · 覆盖检查",
        "",
        status(data, checks) + " · " + summary(checks),
        "",
        f"执行器耗时（交付前） {data['elapsed']:.3f} 秒，预算 {data['deadline_seconds']} 秒。",
        "",
        "已记录步骤 "
        + fraction(len(data["steps"]), 12)
        + " · 原文访问 "
        + fraction(sum(s["state"] == "OPEN" for s in src), len(src))
        + " · 提交摘录通过 "
        + fraction(n, total)
        + "。定位检查不代表语义正确或全网覆盖。",
        "",
        "未通过项须按下表补证。筛查只核对资料可得性。",
    ]
    table(
        lines,
        ["步骤", "环节", "开始 UTC", "结束 UTC", "记录"],
        [
            (k, TITLES[int(k[1:]) - 1], v["start"], v["end"], v["detail"])
            for k, v in sorted(data["steps"].items())
        ],
    )
    for t in data["targets"]:
        items = [c for c in checks if c["target"] == t["id"]]
        lines += ["", "## " + cell(t["id"]) + " · " + summary(items)]
        table(
            lines,
            ["步骤", "检查项", "结果", "说明与下一步"],
            [(x["step"], LABELS.get(x["name"], x["name"]), x["state"], x["note"]) for x in items],
        )
    return "\n".join(lines) + "\n"


def atomic(path, text):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(text.encode())
    os.replace(tmp, path)


def files(data, persisted):
    checks = calculate(data, persisted, True)
    assert_valid(data, checks, persisted)
    return checks, {
        "report.md": report(data, checks, persisted),
        "coverage.md": coverage(data, checks, persisted),
        "evidence.md": evidence(data),
    }


def publish(folder, data, persisted):
    data = json.loads(encode(data))
    checks, outputs = files(data, persisted)
    for name, body in outputs.items():
        atomic(folder / name, body)
    manifest = dict(
        snapshot=data,
        snapshot_hash=digest(encode(data)),
        checks=checks,
        persisted=persisted,
        status=status(data, checks),
        hashes={k: digest(v) for k, v in outputs.items()},
    )
    atomic(folder / "manifest.json", encode(manifest))
    return verify(folder)


def verify(folder):
    folder = Path(folder)
    m = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    data = m["snapshot"]
    if digest(encode(data)) != m["snapshot_hash"]:
        raise ValueError("invalid data receipt")
    if json.loads((folder / "plan.json").read_text(encoding="utf8")) != data["plan"]:
        raise ValueError("changed plan")
    assert_valid(data, m["checks"], m["persisted"])
    _, expected = files(data, m["persisted"])
    if m["status"] != status(data, m["checks"]):
        raise ValueError("incorrect status")
    for k, v in expected.items():
        if not v or (folder / k).read_bytes() != v.encode() or digest(v) != m["hashes"].get(k):
            raise ValueError("invalid deliverable " + k)
    return {"status": m["status"], "path": str(folder), "checks": summary(m["checks"])}
