"""训练 TAT-QA 变体边界测试。仅合成数据，不读取文件。"""
from copy import deepcopy
from decimal import Decimal as D
import json
import unittest

import r6_tat as tat
from r7_tat import variants


class TatVariants(unittest.TestCase):
    def setUp(self):
        self.table = [["", "2024", "2023", "2022"], ["in millions", "", "", ""],
                      [" Sales ", "$ 140", "100", "80"], ["Costs", "70", "60", "(55)"]]
        self.context = dict(table=dict(uid="example", table=self.table), paragraphs=[])
        self.q = dict(question="What was the percentage change in Sales from 2023 to 2024?",
                      answer_type="arithmetic", answer_from="table", rel_paragraphs=[],
                      req_comparison=False, answer=D("40.00"), scale="percent",
                      derivation="(140 - 100) / 100")

    def make(self, **patch):
        q = self.q | patch
        item = tat.candidate(q, self.context, tat.source_rows(self.context))
        saved = deepcopy((self.context, q, item))
        cases, reasons = variants(self.context, q, item)
        self.assertEqual(saved, (self.context, q, item))
        self.assertTrue(all(c["refs"] == [] for c in cases))
        self.assertEqual(reasons["wrong-row citation"], "no_explicit_question_row_annotation")
        self.assertEqual(len(cases), len({c["claim"] for c in cases}))
        json.dumps(cases)
        return {(c["kind"], c["mode"]): c for c in cases}, reasons

    def test_parallel_and_replayed(self):
        cases, reasons = self.make()
        self.assertEqual(len(cases), 7)
        self.assertEqual(set(reasons), {"wrong-row citation"})
        control = cases["Control", "control"]["claim"]
        self.assertEqual(control, "The answer is 40.00%. The 2024 figure for Sales is 140 million. "
                                  "The 2023 figure for Sales is 100 million.")
        for kind, statement, output in (("Period", "80 million", "-20.00%"),
                                        ("Metric", "70 million", "-30.00%"),
                                        ("Unit", "140 billion", "139900.00%")):
            only = cases[kind, "statement_only"]
            propagated = cases[kind, "propagated"]
            self.assertEqual(only["claim"], control.replace("140 million", statement))
            self.assertEqual(propagated["claim"], only["claim"].replace("40.00%", output))
            self.assertEqual(only["trace"]["changed_inputs"], propagated["trace"]["changed_inputs"])
        self.assertEqual(cases["Unit", "propagated"]["trace"]["changed_inputs"], ["140000", "100"])
        self.assertEqual(cases["Period", "propagated"]["trace"]["substitute"]["column_index"], 3)
        self.assertEqual(cases["Metric", "propagated"]["trace"]["substitute"]["ref"][2], 3)

    def test_collision_and_growth_denominator(self):
        self.table[2][3] = self.table[3][1] = ""
        cases, reasons = self.make()
        self.assertEqual(reasons["Period"], "operand_collision")
        trace = cases["Metric", "propagated"]["trace"]
        self.assertEqual(trace["operand_index"], 1)
        self.assertEqual(trace["wrong_formula"], "((140) - (60)) * 100 / (60)")
        self.assertEqual(trace["wrong_display"], "133.33")
        self.table[3][2] = "0"
        self.assertNotIn(("Metric", "statement_only"), self.make()[0])

    def test_unit_equality_is_not_a_cell_collision(self):
        self.table[2][1:3] = ["2", "2,000"]
        cases, _ = self.make(answer=D("-99.90"), derivation="(2-2000)/2000")
        trace = cases["Unit", "propagated"]["trace"]
        self.assertEqual(trace["operand_index"], 0)
        self.assertEqual(trace["changed_inputs"], ["2000", "2000"])
        self.assertEqual(trace["wrong_display"], "0.00")
        self.table[1][0] = "in billions"
        cases, _ = self.make(answer=D("-99.90"), derivation="(2-2000)/2000")
        self.assertEqual(cases["Unit", "propagated"]["trace"]["changed_inputs"], ["0.002", "2000"])

    def test_different_cells_duplicate_value_is_ambiguous(self):
        self.table[3][1] = "80"
        cases, reasons = self.make()
        self.assertEqual(reasons["Period"], "ambiguous_alternate_value")
        self.assertNotIn(("Period", "statement_only"), cases)
        self.assertEqual(cases["Metric", "propagated"]["trace"]["operand_index"], 1)

    def test_same_display(self):
        self.table[2][2:] = ["140.01", ""]
        cases, reasons = self.make(question="What were Sales in 2024?", answer_type="span",
                                   answer=["140"], scale="million", derivation="")
        self.assertIn(("Period", "statement_only"), cases)
        self.assertNotIn(("Period", "propagated"), cases)
        self.assertEqual(reasons["Period"], "unchanged_display")
        self.table[2][3] = "80"
        cases, _ = self.make(question="What were Sales in 2024?", answer_type="span",
                             answer=["140"], scale="million", derivation="")
        self.assertEqual(cases["Period", "statement_only"]["trace"]["stated_inputs"], ["80"])

    def test_percent_cell_and_unsupported_metric(self):
        self.table[2][1:] = ["140%", "100%", "80%"]
        cases, reasons = self.make(question="What was average Sales in 2024 and 2023?",
                                   derivation="(140+100)/2", answer=120)
        self.assertEqual(set(reasons), {"wrong-row citation", "Metric", "Unit"})
        self.assertTrue(cases["Period", "propagated"]["claim"].startswith("The answer is 90%."))
        self.table[2][1:] = ["140", "100", "80"]
        self.table[3][0] = "Earnings per share"
        cases, reasons = self.make()
        self.assertEqual(reasons["Metric"], "no_compatible_adjacent_metric")

    def test_signed_values_and_rounding(self):
        cases, _ = self.make(question="What was total Costs in 2024 and 2023?",
                             scale="million", derivation="70+60", answer=130)
        self.assertEqual(cases["Period", "propagated"]["trace"]["wrong_display"], "5")
        self.table[2][3] = "120.5"
        cases, _ = self.make(question="What was the change in Sales from 2023 to 2024?",
                             scale="million", derivation="140-100", answer=40)
        self.assertEqual(cases["Period", "propagated"]["trace"]["wrong_display"], "21")

    def test_no_inferred_citations_or_mismatched_positions(self):
        item = tat.candidate(self.q, self.context, tat.source_rows(self.context))
        item["explicit_refs"] = [item["positions"][0]["ref"]]
        with self.assertRaisesRegex(ValueError, "citation_schema"):
            variants(self.context, self.q, item)
        item["explicit_refs"] = []
        item["positions"][0]["column_index"] = 2
        with self.assertRaisesRegex(ValueError, "position_mismatch"):
            variants(self.context, self.q, item)


if __name__ == "__main__":
    unittest.main()
