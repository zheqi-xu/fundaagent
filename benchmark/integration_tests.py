"""Offline smoke and integration tests with invented fixtures and no API calls."""
from copy import deepcopy
from decimal import localcontext
import json
from unittest import TestCase, main
from unittest.mock import patch

import r3_xbuild
import r4_prompts
import r6_fin_tests
import r9_remote
import r13_dispatch
from r13_x import parse_x, render_x
from r13_render import check_pair, validate
import r15_blindcheck as fixtures
from r15_release_check import validate_bundle, _snapshots
import r16_xgate
import r17_gate
import r17_hypotheses
import r17_results
import r17_secondary_tests
from r5_batch import make
from r17_observe import observed
import r6_fin
import r7_fin


def synthetic_us(metric, total, nine):
    """Fictitious filing IDs that follow the expected format. No URL is visited."""
    def fact(annual, value):
        accession = "0000000000-00-" + ("000001" if annual else "000002")
        return dict(value=str(value), start="2025-01-01", end="2025-12-31" if annual else "2025-09-30",
                    scope="entity-wide", period="FY" if annual else "9M", unit="USD", sha256="a" * 64,
                    form="10-K" if annual else "10-Q", accession=accession,
                    url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000000000.json",
                    filing_url=f"https://www.sec.gov/Archives/edgar/data/0/{accession.replace('-', '')}/{accession}-index.html",
                    filed="2026-01-31" if annual else "2025-10-16", locator=f"/facts/us-gaap/{metric}/units/USD/0")
    return dict(company="ZZSAMPLE", market="US", name="Example", id="synthetic-" + metric, fy=2025,
                unit="USD", quarter="Q4", cik=0, metric=metric, left=fact(True, total),
                right=fact(False, nine), answer=str(total - nine))


class BenchTests(TestCase):
    def test_synthetic_finance_adapter(self):
        r6_fin_tests.synthetic()
        _, item = fixtures.synthetic(0, "sum", "$ in millions", "sales")
        item.update(pre_text=[], post_text=[])
        candidate = r6_fin.adapt(item)["item"]
        cases, skipped = r7_fin.variants(item, candidate)
        self.assertEqual(cases[0]["kind"], "Control")
        self.assertTrue(cases[0]["refs"])
        self.assertIn("wrong-row citation", {c["kind"] for c in cases} | skipped.keys())

    def test_registered_projection(self):
        stats = fixtures.check_dispatch()
        self.assertEqual(stats["serializations"], 135)

    def test_r17_cascade_and_scoring(self):
        r17_results.selftest()
        r17_hypotheses.selftest()
        r17_secondary_tests.test()

    def test_roundtrip_s(self):
        standard = [fixtures.synthetic(i, *args[:3]) for i, args in enumerate(fixtures.FIXTURES)]
        rows, item = standard[0]
        self.assertFalse(observed(item)[2])
        groups, _, audit = r17_gate.assemble(standard)
        self.assertGreater(audit["retained"], 0)
        self.assertTrue(groups["challenge"][0] and groups["magnitude"][0])
        calls = list(r13_dispatch.prepare(standard, groups, []))
        audit = validate_bundle(_snapshots(standard, groups),
                                ((s["track"], s["mode"], s["method"], call) for call, s in calls))
        self.assertEqual(len(calls), 3 * audit["unique_inputs"])
        for call, side in calls:
            v = r17_gate.packet_fields(call)
            self.assertEqual(set(v["assertion"]), {"value", "unit"})
            self.assertEqual(validate(v, side["mode"]), v)
            if side["method"] == "M3":
                self.assertEqual(set(r13_dispatch.offline(v, side["mode"])), {"M1", "M2", "M5-adapted"})

    def test_real_line_collision_logic(self):
        # A program operand and an adjacent row share a value. The visible mutation can
        # coincide before propagation. The observer handles only the pinned assertion.
        rows, item = fixtures.synthetic(4, "sum", "$ in millions", "sales")
        for field in ("table", "table_ori"):
            item[field][2][1] = item[field][1][2]
        generated, _, collided = observed(item)
        self.assertTrue(collided)
        self.assertEqual({row["kind"] for row in generated},
                         {"Control", "Period", "Metric", "Arithmetic", "Unit", "Citation"})

    def test_conflicting_labels(self):
        base = dict(mode="C", h="same", positive=False, q="a")
        self.assertEqual(r17_gate.conflicts([base, dict(base, q="b")]), {})
        self.assertEqual(set(r17_gate.conflicts([base, dict(base, q="b", positive=True)])), {"a", "b"})

    def test_x_roundtrip_and_missing(self):
        inputs = [synthetic_us("NetIncomeLoss", 200, 120), synthetic_us("Revenues", 2500, 2000)]
        with localcontext() as ctx:
            ctx.prec = 50
            base, rows, _ = r3_xbuild.construct(inputs, "test", {})
        self.assertEqual(len(base), 3)
        empty = {k: ([], {}, {}) for k in ("challenge", "magnitude")}
        calls = list(r13_dispatch.prepare([], empty, rows))
        stats = r16_xgate.verify_x(
            [r16_xgate.expected_x(row["visible"]) for row in rows],
            [(meta["method"], call) for call, meta in calls])
        self.assertEqual(stats["unique_inputs"], len(rows))
        for row in rows:
            v = render_x(row["visible"])
            self.assertEqual(parse_x(v)["facts"], row["visible"]["facts"])
            self.assertIsNone(parse_x(dict(v, facts=row["visible"]["facts"])))
            out = r13_dispatch.offline(v, "X-single")
            self.assertEqual(out["M6"]["decision"] == "accept", row["supported"])
        altered = deepcopy(calls[0][0])
        altered["body"]["input"][1]["content"] += "tamper"
        with self.assertRaises(ValueError):
            r16_xgate.verify_x([render_x(rows[0]["visible"])], [("M3", altered)])

    def test_cascade_cost_and_status(self):
        pred, owners = {}, {}
        for k, track, decision in [(1, "X", "SUPPORTED"), (2, "S1", "CONTRADICTED"), (3, "S2", "INSUFFICIENT")]:
            owners[k] = track, "sample"
            pred[k, "M6" if track == "X" else "M5-adapted"] = dict(decision=decision, failure=None, tokens=0)
            pred[k, "M4"] = dict(decision="SUPPORTED", failure=None, tokens=123)
        r17_results.add_routes(pred, owners)
        self.assertEqual([pred[k, "M7"]["tokens"] for k in owners], [0, 0, 123])
        self.assertEqual([pred[k, "M7"]["decision"] for k in owners],
                         ["SUPPORTED", "CONTRADICTED", "SUPPORTED"])

    def test_two_arms_and_reasoning(self):
        v = dict(id="fixture", visible=dict(question="Which fiscal year?", claim="A synthetic claim"))
        spec = {arm: make(v, arm)["body"] for arm in ["M3", "M4", "M4-R"]}
        self.assertEqual(spec["M3"]["input"][0], spec["M4"]["input"][0])
        self.assertEqual(spec["M4"]["input"], spec["M4-R"]["input"])
        self.assertEqual(spec["M3"]["text"], spec["M4"]["text"])
        self.assertIn(r4_prompts.CHECKLIST, spec["M4"]["input"][1]["content"])
        self.assertNotIn(r4_prompts.CHECKLIST, spec["M3"]["input"][1]["content"])
        self.assertEqual(spec["M3"]["temperature"], 0)
        self.assertNotIn("temperature", spec["M4-R"])
        self.assertEqual(spec["M4-R"]["max_output_tokens"], 2048)
        self.assertEqual(spec["M4-R"]["reasoning"], {"effort": "medium"})
        reply = json.dumps(dict(decision="INSUFFICIENT", reason="Evidence missing."))
        body = dict(spec["M4"], status="completed", output=[dict(content=[dict(type="output_text", text=reply)])])
        result = dict(response=dict(status_code=200, body=body))
        self.assertEqual(r9_remote.parse_reply(result, "M4")["decision"], "INSUFFICIENT")
        self.assertEqual(r9_remote.parse_reply(result, "M4-R")["failure"], "settings_mismatch")
        self.assertEqual(r9_remote.parse_reply({}, "M4")["failure"], "missing")

    def test_optional_reviewer_has_no_implicit_path(self):
        import m5_adapter
        with patch.dict("os.environ", clear=True), self.assertRaises(KeyError):
            m5_adapter._load()


if __name__ == "__main__":
    main()
