"""仅合成边界测试，不读训练数据，不输出题目或样本。"""
import unittest
from decimal import Decimal as D

import r6_tat as tat


class TatAdapter(unittest.TestCase):
    def setUp(self):
        self.table = [
            ["", "2024", "2023", "2022", ""],
            ["(in millions)", "", "", "", ""],
            [" Sales ", " $ 140 ", "100", "80", ""],
            ["Costs", "70", "60", "(55)", ""],
        ]
        self.context = dict(table=dict(uid="sample", table=self.table),
                            paragraphs=[dict(text="  Original text  "), dict(text="Second")])
        self.q = dict(question="What was the percentage change in Sales from 2023 to 2024?",
                      answer_type="arithmetic", answer_from="table", rel_paragraphs=[],
                      req_comparison=False, answer=D("40.00"), scale="percent",
                      derivation="(140 - 100) / 100")

    def run_item(self, **patch):
        return tat.candidate(self.q | patch, self.context, tat.source_rows(self.context))

    def test_growth_period_and_original_rows(self):
        x = self.run_item()
        self.assertEqual(x["explicit_refs"], [])
        self.assertEqual([r["kind"] for r in x["rows"]],
                         ["header", "unit", "row", "row", "paragraph", "paragraph"])
        self.assertEqual([r["text"].split("|") for r in x["rows"][:4]], self.table)
        self.assertEqual([r["text"] for r in x["rows"][4:]], ["  Original text  ", "Second"])
        self.assertEqual([z["column_index"] for z in x["positions"]], [1, 2])
        self.assertEqual(x["claim"], "The answer is 40.00%.")
        self.assertEqual(x["wrong_claim"], "The answer is -20.00%.")
        self.assertEqual(x["kind"], "Period")
        self.assertEqual(x["trace"]["substitute"]["column_index"], 3)
        self.assertEqual(x["trace"]["replaced"]["raw_value"], " $ 140 ")
        self.assertEqual(x["trace"]["changed_inputs"], ["80", "100"])

    def test_real_adjacent_metric(self):
        self.table[2][3] = ""
        x = self.run_item()
        self.assertEqual(x["kind"], "Metric")
        self.assertEqual(x["trace"]["substitute"]["metric"], "Costs")
        self.assertEqual(x["wrong_claim"], "The answer is -30.00%.")
        self.assertEqual(x["trace"]["substitute"]["ref"], x["rows"][3]["ref"])

    def test_growth_repeated_operand(self):
        self.table[2][3] = ""
        self.table[3][1] = ""
        x = self.run_item()
        self.assertEqual(x["trace"]["operand_index"], 1)
        self.assertEqual(x["trace"]["wrong_formula"], "((140) - (60)) * 100 / (60)")
        self.assertEqual(x["wrong_claim"], "The answer is 133.33%.")
        self.table[3][2] = "0"
        self.assertIsNone(self.run_item()["wrong_claim"])

    def test_no_construction_when_rounding_erases_change(self):
        self.table[2][3] = "140.01"
        self.table.pop()
        # 同一个干扰项用于增长率的分母时仍能改变结果，故只考查单元直取。
        self.table[2][2] = ""
        x = self.run_item(answer_type="span", answer=["140"], derivation="", scale="million",
                          question="What were Sales in 2024?")
        self.assertIsNone(x["wrong_claim"])
        self.assertIsNone(x["trace"])

    def test_direct_signed_cell(self):
        x = self.run_item(answer_type="span", answer=["(55)"], derivation="", scale="million",
                          question="How much were costs in 2022?")
        self.assertEqual(x["claim"], "The answer is -55 million.")
        self.assertEqual(x["positions"][0]["raw_value"], "(55)")

    def test_reject_unresolved(self):
        for patch in (dict(answer=41), dict(scale="million"), dict(answer_from="table-text"),
                      dict(rel_paragraphs=["2"]), dict(req_comparison=True),
                      dict(derivation="(140-100)/140"), dict(derivation="custom(140,100)"),
                      dict(question="What was the percentage change in Sales from 2024 to 2023?"),
                      dict(question="What was the percentage change in earnings from 2023 to 2024?")):
            with self.subTest(patch=patch), self.assertRaises(tat.Ineligible):
                self.run_item(**patch)
        self.table[3][2] = "100"
        with self.assertRaisesRegex(tat.Ineligible, "ambiguous_operands"):
            self.run_item()
        self.table[3][2] = "60"
        self.table[0][3] = "2024"
        with self.assertRaisesRegex(tat.Ineligible, "ambiguous_period"):
            self.run_item()
        self.table[0][3] = "2022"
        self.table.pop(1)
        with self.assertRaisesRegex(tat.Ineligible, "unit_unresolved"):
            self.run_item()

    def test_values_and_grammar(self):
        self.assertEqual(tat.number("($ 1,200.05)"), D("-1200.05"))
        for s in ("1 2", "2,10", "($-4)", "$5%", "123 to 129", "n/a"):
            self.assertIsNone(tat.number(s))
        x = self.run_item(question="What was the average Sales in 2024 and 2023?",
                          derivation="(140+100)/2", scale="million", answer=120)
        self.assertEqual(x["wrong_claim"], "The answer is 90 million.")
        x = self.run_item(question="What was total Sales in 2024 and 2023?",
                          derivation="140+100", scale="million", answer=240)
        self.assertEqual(x["wrong_claim"], "The answer is 180 million.")
        x = self.run_item(question="What was the change in Sales from 2023 to 2024?",
                          derivation="140-100", scale="million", answer=40)
        self.assertEqual(x["wrong_claim"], "The answer is -20 million.")


if __name__ == "__main__":
    unittest.main()
