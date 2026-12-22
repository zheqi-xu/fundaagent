"""Synthetic tests for amendment 5. No filesystem inputs or remote requests."""
import unittest
from itertools import product

import r4_metrics
from r5_metrics import summarize


def row(kind, verdict, *, base="b", company="A", track="S1", method="M", **extra):
    return dict(id=base + "_" + kind, base_id=base, company=company, track=track,
                method=method, supported=kind == "Control", kind=kind,
                verdict=verdict, **extra)


def score(rows):
    return summarize(rows, draws=25)["tracks"]["S1"]["M"]


class PairTests(unittest.TestCase):
    def test_verdict_matrix_all_tracks_and_methods(self):
        states = ("SUPPORTED", "CONTRADICTED", "INSUFFICIENT")
        rows = []
        for t, m, c, e in product(("S1", "S2", "X"), ("M3", "M4"), states, states):
            key = dict(base=c + e, company=c, track=t, method=m)
            rows.extend([row("Control", c, **key), row("Period", e, **key)])
        report = summarize(iter(rows), draws=100)
        self.assertEqual(report["settings"]["primary_metrics"],
                         ["error_acceptance", "control_acceptance"])
        for track, methods in report["tracks"].items():
            self.assertEqual(methods["M3"], methods["M4"])
            m = methods["M3"]
            self.assertEqual(m["paired_accuracy"]["estimate"], 2 / 9)
            self.assertEqual(m["strict_paired_accuracy"]["estimate"], 1 / 9)
            for name in ("paired_accuracy", "strict_paired_accuracy"):
                self.assertEqual(m[name]["denominator"], 9)
                self.assertEqual(m[name], m[name + "_by_kind"]["Period"])
            self.assertEqual("missing_acceptance" in m, track == "X")
        self.assertEqual(report, summarize(reversed(rows), draws=100))

    def test_failed_sides_not_unverified(self):
        rows = [row("Control", "accept", tokens=0),
                row("Citation", "unverified", tokens=4),
                row("Unit", "reject", tokens=6),
                row("Metric", "reject", run_status="timeout", tokens=2),
                row("Control", "accept", base="c", refusal=True),
                row("Period", "unverified", base="c"),
                row("Arithmetic", None, base="c")]
        m = score(rows)
        self.assertEqual(m["tokens_missing"], 3)
        self.assertEqual(m["tokens_per_claim"]["estimate"], 3)
        self.assertEqual(m["decisions"]["unverified"], 2)
        self.assertEqual(m["unverified_by_kind"]["wrong-row citation"]["numerator"], 1)
        for name, hits in (("paired_accuracy", 2), ("strict_paired_accuracy", 1)):
            self.assertEqual(m[name]["numerator"], hits)
            self.assertEqual(m[name]["denominator"], 5)
            self.assertEqual(m[name]["failures"], 3)
            self.assertTrue(m[name]["incomplete"])
            for kind in ("Metric", "Period", "Arithmetic"):
                failed = m[name + "_by_kind"][kind]
                self.assertIsNone(failed["estimate"])
                self.assertEqual(failed["denominator"], 1)
                self.assertEqual(failed["failures"], 1)
                self.assertEqual(failed["ci95"], [None, None])
                self.assertEqual(failed["valid_draws"], 0)

    def test_matching_boundaries_and_duplicate_controls(self):
        rows = [row("Control", "accept"),
                row("Unit", "reject", base="other"),
                row("Period", "reject", company="B"),
                row("Metric", "reject", method="Other"),
                row("Arithmetic", "reject", track="S2")]
        for methods in summarize(rows, draws=25)["tracks"].values():
            for m in methods.values():
                self.assertEqual(m["unpaired_errors"], m["n_errors"])
                self.assertEqual(m["controls_without_errors"], m["n_controls"])
                self.assertIsNone(m["paired_accuracy"]["estimate"])
                self.assertEqual(m["paired_accuracy"]["denominator"], 0)
        with self.assertRaises(ValueError):
            score(rows + [dict(rows[0], id="other_id")])
        with self.assertRaises(ValueError):
            score(rows + [rows[1]])

    def test_shared_company_draws_and_old_metrics(self):
        # Three errors for A, one for B. With accepted controls, release pairing
        # equals one minus error acceptance, and strict pairing equals recall.
        rows = [row("Control", "accept"), row("Missing", "unverified"),
                row("Period", "reject"), row("Arithmetic", "reject"),
                row("Control", "accept", company="B"), row("Period", "accept", company="B")]
        rows = [dict(r, track="X", method=m) for m in ("M5-adapted", "M6") for r in rows]
        old = r4_metrics.summarize(rows)["tracks"]["X"]
        new = summarize(rows)["tracks"]["X"]
        for method, m in new.items():
            for name, value in old[method].items():
                key = "strict_" + name if name.startswith("paired_accuracy") else name
                self.assertEqual(m[key], value)
            self.assertEqual(m["paired_accuracy"]["estimate"], 3 / 4)
            self.assertEqual(m["paired_accuracy"]["valid_draws"], 1000)
            self.assertEqual(m["paired_accuracy"]["ci95"], [0, 1])
            self.assertEqual(m["strict_paired_accuracy"], m["recall"])
            self.assertEqual(m["paired_accuracy_by_kind"]["Missing"]["valid_draws"],
                             m["missing_acceptance"]["valid_draws"])
            self.assertEqual(m["paired_accuracy_by_kind"]["Scope"]["denominator"], 0)
            self.assertEqual(m["missing_acceptance"]["estimate"], 0)


if __name__ == "__main__":
    unittest.main()
