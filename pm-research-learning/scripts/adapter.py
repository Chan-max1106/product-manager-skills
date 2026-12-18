"""Read only completed v8 runs. No import of code from the research folder."""
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from db import BASE, digest, propose, require, safe

RULES = {
    "recovery": ("核对中断信号、用户动作、恢复结果及逐型号证据。", "恢复 中断 停录 重试 断连 录制 保存 同步 导出 故障"),
    "path": ("按目标任务逐步核对入口、操作、状态与输出。", "流程 旅程 拆解"),
    "value": ("对照目标角色、基线、代价和可测结果。", "价值 立项"),
    "technical": ("先统一工况、版本、单位和统计量，再比较性能。", "性能 参数 续航 实测"),
    "reviews": ("记录抽样范围和分母，分别列出激励评价与重复事件。", "口碑 评价 评论"),
    "compliance": ("逐项核验主体、市场、具体型号和证件时效。", "认证 资质 合规"),
    "trade": ("核对同市场、同套餐、税费与成交条件。", "报价 定价 价格 成本"),
    "adoption": ("核查实际采用证据与反例，避免由关注度推断份额。", "采用 梯队 份额"),
    "registry": ("查原始登记文件，保留访问受阻或未找到的状态。", "资质 登记 认证"),
}


def verify(root, run):
    require(re.fullmatch("[0-9a-f]{32}", run), "invalid run")
    folder = safe(safe(root) / "runs" / run)
    for filename in ("manifest.json", "receipt.json", "plan.json", "report.md", "coverage.md", "evidence.md"):
        f = safe(folder / filename)
        require(f.is_file() and f.stat().st_size <= 32_000_000, "missing or oversized run artifact")
    core = BASE.parent / "product-manager-skills"
    if not core.exists():
        core = Path.home() / ".codex/skills/product-manager-skills"
    require((core / "VERSION").read_text().strip() == "8.0.0", "unsupported core")
    receipt = json.loads((folder / "receipt.json").read_text(encoding="utf8"))
    raw = (folder / "manifest.json").read_bytes()
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c",
        "import sys;sys.path.insert(0,sys.argv.pop(1));from runtime.__main__ import main;main()",
        str(core), "verify", str(folder)], cwd=core, capture_output=True, timeout=15)
    require(result.returncode == 0, "v8 verification failed")
    verified = json.loads(result.stdout)
    require(raw == (folder / "manifest.json").read_bytes(), "manifest changed")
    m = json.loads(raw)
    require(m["snapshot"]["run"] == run and m["persisted"] and receipt["persisted"]
            and verified["status"] == m["status"] == receipt["status"]
            and receipt["checks"] == verified["checks"]
            and m["status"] in ("DONE", "DONE_WITH_CONCERNS"), "incomplete or inconsistent receipt")
    return m


def reflect(db, root, run, domains):
    m = verify(root, run)
    gaps = defaultdict(list)
    rows = [r for r in m["checks"] if r["state"] != "PASS"]
    details = {r["target"] for r in rows if r["step"] == "S06" and "/" in r["name"]}
    for r in rows:
        if r["name"] == "features" and r["target"] in details:
            continue
        key = r["name"].split("/")[-1]
        gaps[(r["step"], key)].append(r)
    groups = []
    for (step, key), entries in sorted(gaps.items()):
        item = dict(step=step, check=key, objects=len({r["target"] for r in entries}),
                    states=sorted({r["state"] for r in entries}))
        if key in RULES:
            text, tags = RULES[key]
            body = dict(kind="lesson", domains=domains, text=text, tags=tags.split(),
                        exclude=["仅品牌认知", "只看市场规模", "仅市场规模"],
                        boundary="仅提示补查。需区分未提交、未检索与证据不足，不能推断产品缺陷。")
            ref = f"v8:{run}/{step}/{key}#{digest(entries)}"
            item["proposal"] = propose(db, body, ref)
        groups.append(item)
    return dict(status=m["status"], checks=len(m["checks"]), incomplete=len(rows),
                groups=groups, source_hash=m["snapshot_hash"])
