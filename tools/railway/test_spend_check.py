"""Tests for spend_check.py, replaying fixtures/spend.json (recorded from Railway, read-only).

    python -m unittest tools/railway/test_spend_check.py
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import spend_check as s

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "spend.json").read_text(encoding="utf-8"))


def run(spend: float | None = None, fx: dict | None = None) -> dict:
    return s.check(s.Api(None, fx or FIXTURE), spend)


class Levels(unittest.TestCase):
    def test_boundaries(self) -> None:
        self.assertEqual(s.level(47.99, 60), "ok")
        self.assertEqual(s.level(48.00, 60), "warn")   # 80%
        self.assertEqual(s.level(56.99, 60), "warn")
        self.assertEqual(s.level(57.00, 60), "urgent")  # 95%
        self.assertEqual(s.level(61, 60), "urgent")

    def test_simulated_80_and_95(self) -> None:
        self.assertEqual(run(40)["level"], "ok")
        warn, urgent = run(49), run(57.5)
        self.assertEqual((warn["level"], urgent["level"]), ("warn", "urgent"))
        self.assertTrue(warn["simulated"])
        self.assertIn("(simulated", s.markdown(warn))
        self.assertIn("URGENT: over 95%", s.markdown(urgent))

    def test_real_figure_is_used_without_simulation(self) -> None:
        r = run()
        self.assertFalse(r["simulated"])
        self.assertEqual(r["spend"], round(FIXTURE["limit"]["workspace"]["customer"]["currentUsage"], 2))


class Report(unittest.TestCase):
    def test_projection_is_spend_plus_last_day_times_days_left(self) -> None:
        r = run(50)
        self.assertAlmostEqual(r["projected"], round(50 + r["last_24h"] * r["days_left"], 2), delta=0.02)
        self.assertGreater(r["days_left"], 0)

    def test_projection_over_the_limit_is_called_out(self) -> None:
        r = run(59)
        self.assertGreaterEqual(r["projected"], 60)
        self.assertIn("over the hard limit", s.markdown(r))

    def test_top5_sorted_and_bhojango_qa_listed(self) -> None:
        r = run()
        costs = [t["cost"] for t in r["top5"]]
        self.assertEqual(len(costs), 5)
        self.assertEqual(costs, sorted(costs, reverse=True))
        qa = {q["service"] for q in r["bhojango_qa"]}
        self.assertTrue({"postgres", "core-api", "worker", "realtime", "web", "admin"} <= qa, qa)
        md = s.markdown(r)
        self.assertIn("Top 5 services", md)
        self.assertIn("| core-api |", md)

    def test_removed_services_add_up_in_one_row(self) -> None:
        names = [q["service"] for q in run()["bhojango_qa"]]
        self.assertEqual(len(names), len(set(names)))

    def test_no_hard_limit_is_an_error(self) -> None:
        fx = copy.deepcopy(FIXTURE)
        fx["limit"]["workspace"]["customer"]["usageLimit"]["hardLimit"] = None
        with self.assertRaises(RuntimeError):
            run(fx=fx)


class Cli(unittest.TestCase):
    def cli(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(Path(s.__file__)), *args], capture_output=True, text=True,
                              env={**os.environ, **(env or {})}, check=False)

    def test_exit_codes_and_outputs(self) -> None:
        fx = str(Path(__file__).parent / "fixtures" / "spend.json")
        with tempfile.TemporaryDirectory() as d:
            for spend, code, lvl in ((40, 0, "ok"), (49, 1, "warn"), (57.5, 2, "urgent")):
                p = self.cli("--fixture", fx, "--simulate-spend", str(spend), "--out", f"{d}/r.json", "--summary", f"{d}/b.md")
                self.assertEqual(p.returncode, code, p.stdout + p.stderr)
                self.assertEqual(json.loads(Path(f"{d}/r.json").read_text())["level"], lvl)
                self.assertTrue(Path(f"{d}/b.md").read_text(encoding="utf-8").startswith("Railway spend is"))

    def test_without_a_token_it_says_so(self) -> None:
        p = self.cli(env={"RAILWAY_SPEND_TOKEN": ""})
        self.assertEqual(p.returncode, 3)
        self.assertIn("RAILWAY_SPEND_TOKEN is not set", p.stdout)


if __name__ == "__main__":
    unittest.main()
