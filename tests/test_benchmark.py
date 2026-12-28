"""Regression checks on the comparison itself do not depend on the speed of a runner."""

import io
import unittest
from contextlib import redirect_stdout

from tools import benchmark


def report(times, value="original", pack="tasev"):
    trials = [{"layout": (seconds, value)} for seconds in times]
    return dict(conditions=dict(pack=pack), stages=benchmark.summarize(trials))


class BenchmarkTests(unittest.TestCase):
    def compare(self, new, old, limit=None):
        text = io.StringIO()
        with redirect_stdout(text):
            ok = benchmark.compare(new, old, limit)
        return ok, text.getvalue()

    def test_median_ignores_a_single_outlier_and_keeps_samples(self):
        old = report([1, 1, 1])
        new = report([0.75, 12, 0.5])
        ok, message = self.compare(new, old)
        self.assertTrue(ok)
        self.assertIn("-25.0%", message)
        self.assertEqual(new["stages"]["layout"]["ms"], [750, 12000, 500])

    def test_quality_and_workload_changes_cannot_be_claimed_as_gains(self):
        old = report([2])
        unstable = report([1])
        unstable["stages"]["layout"]["outputs"].append("other")
        for new, message in (
            (report([1], value="different"), "CHANGED"),
            (report([1], pack="fallback"), "INCOMPARABLE"),
            (unstable, "UNSTABLE"),
            (dict(conditions=old["conditions"], stages={}), "MISSING"),
        ):
            with self.subTest(message=message):
                ok, text = self.compare(new, old)
                self.assertFalse(ok)
                self.assertIn(message, text)
                self.assertNotIn("-50.0%", text)

    def test_time_limit_only_applies_when_requested(self):
        new, old = report([1.2]), report([1])
        self.assertTrue(self.compare(new, old)[0])
        self.assertTrue(self.compare(new, old, 25)[0])
        ok, message = self.compare(new, old, 10)
        self.assertFalse(ok)
        self.assertIn("SLOWER", message)

    def test_case_result_fingerprint_survives_dictionary_order(self):
        result = benchmark.measure({"sample": lambda: dict(a=1, b=2)})
        self.assertEqual(result["sample"][1], benchmark.digest(dict(b=2, a=1)))
