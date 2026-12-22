"""仅在内存构造示例，验证审核器不依赖隐藏标签、额外说明或原算式。"""
from copy import deepcopy
import unittest
from unittest.mock import patch

import m5_adapted
from r9_offline import predict


def example(value="20"):
    return dict(claim=f"The answer is {value}%.",
                question="What was the percentage change in sales from 2020 to 2021?",
                assertion=dict(value=value, unit="%"), calculation="derived",
                citations=["r1"], evidence=[dict(id="r1", text="in millions | 2020 | 2021\nSales | 100 | 120")])


class TestOffline(unittest.TestCase):
    def test_three_decisions(self):
        missing = dict(example(), citations=[])
        for v, expected in ((example(), "accept"), (example("10"), "reject"), (missing, "unverified")):
            with self.subTest(expected=expected):
                result = predict({"visible": v})
                self.assertEqual(result, m5_adapted.review(v))
                self.assertEqual(result["decision"], expected)
                self.assertTrue(result["reason"])

    def test_only_visible_packet_reaches_original_review(self):
        v = example()
        original = deepcopy(v)
        with patch.object(m5_adapted, "review", wraps=m5_adapted.review) as fn:
            left = predict(dict(visible=v, supported=True, kind="Control", id="fictitious"))
            right = predict(dict(visible=v, supported=False, kind="Period", source="bogus"))
            self.assertEqual(left, right)
            self.assertEqual(v, original)
            self.assertEqual(fn.call_count, 2)
            for invocation in fn.call_args_list:
                self.assertEqual(invocation.args, (original,))
                self.assertEqual(invocation.kwargs, {})

    def test_unknown_and_usd(self):
        for unit, shown in (("UNKNOWN", "5.00"), ("USD million", "USD 5.00 million")):
            v = dict(example(), claim=f"The answer is {shown}.", assertion=dict(value="5.00", unit=unit))
            self.assertEqual(predict(dict(visible=v)), m5_adapted.review(v))

    def test_reject_hidden_or_mismatched_fields_before_scoring(self):
        for v in (
            dict(example(), program="synthetic"),
            dict(example(), assertion=dict(example()["assertion"], operand={})),
            dict(example(), evidence=[dict(example()["evidence"][0], answer=20)]),
            dict(example(), claim="The answer is 20%. The cited value is 120."),
            dict(example(), claim="The answer is 20.00%."),
        ):
            with self.assertRaises(ValueError):
                predict(dict(visible=v))


if __name__ == "__main__":
    unittest.main()
