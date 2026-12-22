"""Synthetic checks only."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal as D, localcontext, ROUND_HALF_UP
import json
import re

import r6_fin as fin


def synthetic():
    x = dict(filename="fixture", id="q", pre_text=["🙂 prefatory note"], post_text=[""],
             table=[["in millions", "2023", "2022", "", "2021"],
                    ["sales", "$ 120", "$ 100", "", "$ 80"]],
             table_ori=[["", "Year ended"], ["In millions", "2023", "2022", "", "2021"],
                        ["Sales", "$120", "$100", "", "$80"]],
             qa=dict(question="Growth in sales from 2022 to 2023?", answer="20%", exe_ans=.2,
                     gold_inds={"table_1": "sales"}, program="subtract(120, 100), divide(#0, 100)"))
    original = deepcopy(x)
    item = fin.adapt(x)["item"]
    assert original == x
    assert [r["kind"] for r in item["rows"]] == ["paragraph", "header", "header", "row", "paragraph"]
    assert item["rows"][3]["text"] == "Sales|$120|$100||$80"
    assert item["positions"][0]["column_index"] == 1 and not item["explicit_refs"]
    assert item["kind"] == "Period" and item["wrong_claim"] == "The answer is -20%."
    assert item["arithmetic_claim"] == "The answer is 500%."
    assert item["trace"]["substitute"]["column_index"] == 4
    # 只允许替换在题目中出现的年份。这次基期被引用两次。
    x["qa"]["question"] = "Growth after 2022?"
    item = fin.adapt(x)["item"]
    assert item["trace"]["wrong_formula"] == "subtract(120, 80), divide(#0, 80)"
    assert item["trace"]["argument_indexes"] == [1, 2] and len(item["positions"]) == 2
    assert item["wrong_claim"] == "The answer is 50%."
    x["table_ori"][2][1] = "$—"
    assert fin.adapt(x)["reason"] == "original_cell_unverified"
    x = deepcopy(original)
    x["table_ori"][2][4] = "$100"
    x["table"][1][4] = "$ 100"
    assert fin.adapt(x)["reason"] == "ambiguous_literal"
    x = deepcopy(original)
    x["qa"]["question"] = "Growth in 2023?"
    x["table"][1][4] = "$ 119.9"
    x["table_ori"][2][4] = "$119.9"
    assert fin.adapt(x)["item"]["wrong_claim"] is None  # 最终显示值相同
    x = deepcopy(original)
    x["post_text"] = ["🙂 revenue was $ 4 ."]
    x["qa"].update(answer="30", exe_ans=30, program="divide(120, 4)",
                   gold_inds={"table_1": "sales", "text_1": x["post_text"][0]})
    item = fin.adapt(x)["item"]
    assert item["positions"][1] == dict(ref=("fixture", "post", 0),
                                        char_span=[14, 17], raw_value="$ 4")
    x["qa"]["gold_inds"]["text_1"] = "changed"
    assert fin.adapt(x)["item"] is None
    assert fin._original_value("$(2,000)") == (D(-2000), False)
    assert fin._original_value("1.20%") == (D("1.2"), True)
    assert fin._original_value("—") is None
    assert fin._original_value("1,20") is None
