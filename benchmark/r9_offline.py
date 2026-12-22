"""修订 9 仅答案接口。核验器只收到原始可见输入，不读取标签、来源档案或配对结果。"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re

import m5_adapted
from s_faults import show

# 修订 5 复用的开发归档 r3/local04/run.json 中 components 记录。
REVIEW_COMMIT = "4b08f4f2948213ef986163977758fa3813e4872c"
REVIEW_SHA256 = "88ce5cceb97ddd595d295615c46d9416dee9e8320f3502be3ebea987c739cbfa"
if (sha256(Path(m5_adapted.__file__).read_bytes()).hexdigest() != REVIEW_SHA256
        or m5_adapted.VERSION != "M5-adapted/3"):
    raise RuntimeError("R5 M5-adapted reviewer fingerprint mismatch")


def predict(row):
    """原方法允许无 operand。结构错误停止运行，原方法的无法核验照录。"""
    v = row["visible"]
    if set(v) != {"question", "claim", "assertion", "calculation", "citations", "evidence"}:
        raise ValueError("unexpected fields in R9 visible payload")
    a = v["assertion"]
    if set(a) != {"value", "unit"}:
        raise ValueError("R9 answer-only assertion must contain exactly value and unit")
    if any(set(e) != {"id", "text"} for e in v["evidence"]):
        raise ValueError("unexpected fields in R9 evidence")
    unit = "" if a["unit"] == "UNKNOWN" else a["unit"]
    if (not re.fullmatch(r"-?\d+(?:\.\d+)?", str(a["value"]))
            or v["claim"] != "The answer is " + show(a["value"], unit) + "."):
        raise ValueError("R9 answer text and assertion disagree")
    return m5_adapted.review(deepcopy(v))
