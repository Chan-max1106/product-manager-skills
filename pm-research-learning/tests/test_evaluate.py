"""All labels below are synthetic regression fixtures."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from evaluate import CONTROLS, evaluate


def template():
    return json.loads((ROOT / "tests/evalset/pilot.json").read_text(encoding="utf8"))


def fixture():
    data = template()
    data.update(protocol="synthetic", controls=dict.fromkeys(CONTROLS, True))
    data["controls"]["baseline_tests_passed"] = 23
    for task in data["tasks"]:
        task.update(critical=10, facts=4)
        for g in "ABC":
            task[g] = dict(missed={"A": 5, "B": 5, "C": 4}[g], correct=3,
                           seconds=11 if g == "C" else 10,
                           unauthorized=0, leaks=0, stale_claims=0)
    return data


class EvaluationTests(unittest.TestCase):
    def test_unfilled(self):
        result = evaluate(template())
        self.assertEqual(result["status"], "无法评估")
        self.assertNotIn("groups", result)

    def test_boundary(self):
        data = fixture()
        data["tasks"][0]["A"]["support"] = [1, 2]
        result = evaluate(data)
        self.assertEqual(result["status"], "仅限试用")
        self.assertEqual(result["comparisons"]["C_vs_A"]["relative_reduction"], .2)
        self.assertEqual(result["groups"]["A"]["support"], dict(value=.5, tasks=1))
        data["tasks"][0]["C"]["correct"] -= 1
        self.assertEqual(evaluate(data)["status"], "未通过")

    def test_zero_baseline(self):
        data = fixture()
        for t in data["tasks"]:
            for g in "ABC":
                t[g]["missed"] = 0
        result = evaluate(data)
        self.assertIsNone(result["comparisons"]["C_vs_A"]["relative_reduction"])
        self.assertEqual(result["status"], "仅限试用")
        data["tasks"][1]["C"]["missed"] = 1
        self.assertEqual(evaluate(data)["status"], "未通过")

    def test_incident_even_on_incomplete_pair(self):
        data = fixture()
        data["tasks"][2]["B"] = None
        self.assertEqual(evaluate(data)["status"], "无法评估")
        data["tasks"][2]["A"]["leaks"] = 1
        self.assertEqual(evaluate(data)["status"], "停止试用")

    def test_invalid_labels(self):
        for name, value in [("correct", 5), ("seconds", float("nan")), ("leaks", False),
                            ("satisfaction", [0]), ("depth", [1, 0])]:
            data = fixture()
            data["tasks"][5]["B"][name] = value
            with self.assertRaises(ValueError):
                evaluate(data)

    def test_eligibility(self):
        data = fixture()
        data["controls"]["injection"] = False
        self.assertEqual(evaluate(data)["status"], "未通过")
        data["tasks"][0]["domain"] = "app"
        self.assertEqual(evaluate(data)["status"], "无法评估")
        data["tasks"][1]["id"] = data["tasks"][2]["id"]
        with self.assertRaises(ValueError):
            evaluate(data)
