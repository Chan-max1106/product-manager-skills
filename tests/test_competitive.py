"""v8 release gates. Synthetic fixtures only, no network or persistent writes."""

import json
import sqlite3
import tempfile
import time
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path
from unittest.mock import patch

from runtime import analysis as a
from runtime import checks, report, runner, sources, store

ROOT = Path(__file__).resolve().parents[1]


def sample():
    return json.loads((ROOT / "examples/competitive/whiteboard-offline.json").read_text(encoding="utf-8"))


def copied_source(t, n, family, text, grade="C"):
    t["sources"].append(dict(id=n, family=family, text=text, locator="p1"))
    t["claims"].append(
        dict(
            id=n, source=n, quote=text, grade=grade, reviewed=True, variant=t["model"], locator="p1"
        )
    )


def inspect(t):
    out = {}
    rows = [sources.fetch(s, False) for s in t["sources"]]
    for i in range(4, 11):
        a.stage(f"S{i:02}", t, rows, out, date.today())
    return out


def stuck(*args):
    time.sleep(20)


class Intelligence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.r = sample()
        self.t = self.r["targets"][0]

    def render(self, r=None):
        folder = self.root / "runs" / sources.digest(str(time.monotonic()))
        folder.mkdir(parents=True)
        r = a.validate(r or self.r)
        report.atomic(folder / "plan.json", store.encode(checks.make_plan(r)))
        out = runner.process(r, self.root, folder, time.monotonic())
        report.verify(folder)
        return out, folder, json.loads((folder / "manifest.json").read_text(encoding="utf-8"))

    def test_A01_model_separation(self):
        t = deepcopy(self.t)
        t.update(id="pro", model="Other Pro")
        self.r["targets"].append(t)
        _, _, m = self.render()
        self.assertFalse(m["snapshot"]["results"]["pro"]["claims"])
        self.assertNotEqual(store.key(t), store.key(self.t))

    def test_A02_shared_origin_and_counterevidence(self):
        copied_source(self.t, "copy", "adoption", self.t["sources"][0]["text"])
        out = inspect(self.t)
        self.assertEqual(out["claims"]["demo"]["group"], out["claims"]["copy"]["group"])
        for c in self.t["claims"]:
            c["disputed"] = True
        self.assertEqual(self.render()[0]["status"], "BLOCKED")

    def test_A03_no_promotion_on_advertising(self):
        self.t["tier"] = dict(
            refs=["demo"],
            use="医疗级",
            relationship="间接",
            task="导出图片",
            buyer="医院",
            available="否",
            replacement="无法替换",
            replacement_ref="demo",
        )
        out = inspect(self.t)
        self.assertEqual(out["ranking"]["tier"], "待定")
        self.assertEqual(out["ranking"]["impact"], "未证实")

    def test_A04_no_inferred_recovery(self):
        out = inspect(self.t)
        self.assertFalse(out["features"]["export"]["recovery"])
        self.assertTrue(out["features"]["export"]["path"])

    def test_A05_sample_conservation(self):
        t = self.t
        t["reviews"] = []
        for i, bucket in enumerate(["valid"] * 6 + ["promotion", "question"]):
            k = "x" + str(i)
            copied_source(t, k, "reviews", f"体验 {i}")
            topic = "重量" if i < 3 else "界面"
            t["reviews"].append(
                dict(
                    id=k,
                    ref=k,
                    event=k,
                    platform="test",
                    bucket=bucket,
                    topics={topic: "negative" if i < 2 else "positive"},
                )
            )
        for i in range(2):
            t["reviews"].append(dict(t["reviews"][i], id=f"dupe{i}"))
        r = inspect(t)["reviews"]
        self.assertEqual((r["raw"], r["valid"], r["buckets"]["duplicate"]), (10, 6, 2))
        self.assertEqual(
            [r["themes"]["重量"][k] for k in ("mentions", "negative", "classified")], [3, 2, 3]
        )

    def test_merge_updated_review(self):
        copied_source(self.t, "update", "reviews", "updated")
        self.t["reviews"].append(
            dict(
                self.t["reviews"][0],
                ref="update",
                id="more",
                topics={"图片导出": "positive", "重量": "unknown"},
            )
        )
        stats = inspect(self.t)["reviews"]
        self.assertEqual(stats["valid"], 1)
        self.assertEqual(stats["themes"]["图片导出"]["moods"], {"mixed": 1})
        self.assertEqual(stats["themes"]["重量"]["classified"], 0)

    def test_A06_blocked_is_not_empty(self):
        self.t["reviews"] = []
        self.t["sources"] += [
            dict(id="a", family="reviews", url="https://example.org/"),
            dict(id="b", family="reviews", query="test", provider="host", result="EMPTY"),
        ]
        _, _, m = self.render()
        self.assertEqual([s["state"] for s in m["snapshot"]["sources"][-2:]], ["BLOCKED", "EMPTY"])
        self.assertNotIn("0%", report.fraction(0, 0))

    def test_A07_certificate_scope_and_status(self):
        t = dict(model="A100", holder="厂商", market="CN")
        d = dict(
            name="A100",
            holder="厂商",
            market="CN",
            status="有效",
            issuer="test",
            checked="2025-03-01",
            ref="e",
            kind="登记",
            number="CERT-1",
            scope="product",
        )

        def ok(q, **kw):
            return a.verify_document(
                t, dict(d, **kw), {"e": dict(quote=q, grade="A", family="registry")}, date.today()
            ).startswith("记录匹配")

        q = "厂商 A100 CERT-1 有效"
        self.assertTrue(ok(q))
        self.assertFalse(ok(q, scope="module"))
        self.assertFalse(ok(q, expires="2000-01-01"))
        for bad in (
            "厂商 A100 CERT-1 注销，有效期至 2020-01-01",
            "厂商 A100 CERT-11 有效",
            "厂商 A100-Pro CERT-1 有效",
        ):
            self.assertFalse(ok(bad))
        self.assertFalse(ok("厂商 A100 CERT-1 Not Active", status="Active"))

    def test_A08_change_history_only_once(self):
        t = self.t
        for v in ("40", "40", "32"):
            t["sources"] = t["sources"][:2]
            t["claims"] = t["claims"][:2]
            copied_source(t, "metric", "technical", v + " ms", "A")
            t["observations"] = [
                dict(
                    metric="delay",
                    value=v,
                    unit="ms",
                    statistic="avg",
                    conditions="lab",
                    ref="metric",
                )
            ]
            self.render()
        self.assertEqual(len(store.query(self.root, changes=True)), 1)
        self.assertEqual(len(store.query(self.root, as_of="2000")), 0)
        t["sources"].pop()
        self.render()
        self.assertEqual(len(store.query(self.root, kind="measurement")), 3)

    def test_A09_no_silent_network(self):
        with patch("runtime.sources.get", side_effect=AssertionError) as get:
            self.assertEqual(self.render()[0]["status"], "DONE_WITH_CONCERNS")
            get.assert_not_called()

    def test_A10_denominator_frozen(self):
        _, folder, m = self.render()
        for change in ("step", "check", "na"):
            d = deepcopy(m)
            if change == "step":
                del d["snapshot"]["steps"]["S07"]
            elif change == "check":
                d["checks"].pop()
            else:
                d["checks"][1]["state"] = "NA"
            with self.assertRaises(ValueError):
                checks.assert_valid(d["snapshot"], d["checks"], True)
        (folder / "plan.json").write_text("[]")
        with self.assertRaises(ValueError):
            report.verify(folder)

    def test_A11_reject_fabricated_number_and_edit(self):
        self.t["claims"][0]["quote"] = "fabricated 1024"
        _, folder, m = self.render()
        self.assertIn("demo", m["snapshot"]["results"]["whiteboard"]["rejected"])
        self.assertNotIn("1024", (folder / "report.md").read_text(encoding="utf-8"))
        (folder / "report.md").write_text("altered")
        with self.assertRaises(ValueError):
            report.verify(folder)

    def test_A12_deadline(self):
        self.r["deadline_seconds"] = 1
        result = runner.run(self.r, self.root, stuck)
        self.assertEqual(result["reason"], "deadline")
        self.assertLess(result["elapsed_seconds"], 2)
        self.assertIn("S12", (Path(result["path"]) / "report.md").read_text(encoding="utf8"))

    def test_A13_replay(self):
        with patch("runtime.store.save", side_effect=sqlite3.OperationalError):
            out, folder, _ = self.render()
        self.assertFalse(out["persisted"])
        runner.replay(self.root, folder)
        runner.replay(self.root, folder)
        self.assertEqual(len(store.query(self.root, kind="claims")), 1)

    def test_A14_public_queries_only(self):
        self.r.update(network="public_only", providers=["github", "brave"])
        self.r["decision"] = "secret-quotation"
        self.t["sources"][0]["text"] = "upload files"
        queries = [s["query"] for s in sources.plan(self.r) if "query" in s]
        self.assertNotIn("secret-quotation", str(queries))
        self.assertNotIn("upload files", str(queries))
        for url in (
            "http://example.org",
            "https://user@example.org",
            "https://example.org?token=a",
        ):
            with self.assertRaises(ValueError):
                sources.public(url)
        with self.assertRaises(ValueError):
            sources.get("https://127.0.0.1/")

    def test_A15_units_and_conditions(self):
        copied_source(self.t, "metric", "technical", "实测 50 次，平均 200 ms。", "A")
        m = dict(
            metric="delay", value="50", unit="ms", conditions="lab", statistic="avg", ref="metric"
        )
        self.t["observations"] = [m]
        self.assertFalse(inspect(self.t)["observations"])
        m["value"] = "200"
        self.assertEqual(len(inspect(self.t)["observations"]), 1)
        m["unit"] = "m"
        self.assertFalse(inspect(self.t)["observations"])

    def test_bom_no_imputed_prices(self):
        copied_source(self.t, "quote", "trade", "12.50 CNY")
        line = dict(
            part="cable", scenario="100", qty=2, currency="CNY", unit_price="12.50", ref="quote"
        )
        self.t["bom"] = [line, dict(line, part="sensor", unit_price="99")]
        out = inspect(self.t)["costs"]
        self.assertEqual(out, dict(known=[["100", "CNY", "25.00"]], missing=["sensor"]))

    def test_A16_no_parity_from_single_complaint(self):
        self.t["decisions"][0].update(action="追平", gate_ref="demo", gap_ref="failure")
        self.assertEqual(inspect(self.t)["decisions"][0]["action"], "暂缓")

    def test_A17_success_with_reviewed_fixture(self):
        self.r.update(mode="single_deep", network="public_only", providers=[], reviewed=True)
        t = self.t
        t["holder"] = "Test"
        t["features"][0].update(failure="missing", recovery="check", recovery_ref="failure")
        t["tier"] = dict(refs=["demo"], reference="workflow", relationship="参考", use="研究")
        copied_source(t, "metric", "technical", "20 ms", "A")
        t["observations"] = [
            dict(
                metric="delay",
                value="20",
                unit="ms",
                conditions="lab",
                statistic="avg",
                ref="metric",
            )
        ]
        copied_source(t, "reg", "registry", "Test Excalidraw Web R-1 Active", "A")
        t["documents"] = [
            dict(
                ref="reg",
                holder="Test",
                scope="product",
                name=t["model"],
                market=t["market"],
                kind="test",
                issuer="Sample",
                status="Active",
                checked="2024-01-01",
                number="R-1",
            )
        ]
        t["sources"].append(dict(id="trade", url="https://example.org/price", family="trade"))
        copied_source(t, "usage", "adoption", "deployed")
        with patch("runtime.sources.get", return_value="price page"):
            self.assertEqual(self.render()[0]["status"], "DONE")

    def test_A18_package_and_original_entry(self):
        pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["version"], "8.0.0")
        self.assertIn("runtime/", pkg["files"])
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        for s in (
            "PM Sprint Workflow",
            "PRD Development",
            "Company Research Framework",
            "competitive-intelligence.md",
        ):
            self.assertIn(s, skill)
        self.assertEqual(len(list((ROOT / "templates").glob("*.md"))), 12)

    def test_A19_watch_opt_in_and_idempotence(self):
        self.assertEqual(runner.watch(self.r, self.root)["watch"], "disabled")
        self.r.update(network="public_only", watch={"enabled": True})
        with patch(
            "runtime.runner.run", return_value=dict(online=True, persisted=True, path="stub")
        ) as run:
            runner.watch(self.r, self.root, "once")
            self.assertEqual(runner.watch(self.r, self.root, "once")["watch"], "duplicate")
            self.assertEqual(runner.watch(self.r, self.root)["watch"], "not_due")
            self.assertEqual(run.call_count, 1)
        self.t["sources"][0]["published"] = "2999-11-01"
        with self.assertRaises(ValueError):
            a.validate(self.r)

    def test_A20_whiteboard_and_reordered_replay(self):
        self.render()
        self.t["claims"].reverse()
        out, folder, m = self.render()
        self.assertEqual(out["status"], "DONE_WITH_CONCERNS")
        self.assertEqual(len(m["snapshot"]["steps"]), 12)
        self.assertEqual(m["snapshot"]["results"]["whiteboard"]["reviews"]["valid"], 1)
        self.assertIn("仅代表本次样本", (folder / "report.md").read_text(encoding="utf8"))

    def test_same_review_two_models(self):
        t = deepcopy(self.t)
        t.update(id="pro", model="Other Pro")
        for claim in t["claims"]:
            claim["variant"] = t["model"]
        self.r["targets"].append(t)
        _, _, m = self.render()
        for res in m["snapshot"]["results"].values():
            self.assertEqual(res["reviews"]["valid"], 0)
