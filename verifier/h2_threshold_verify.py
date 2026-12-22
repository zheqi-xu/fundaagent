"""H2 的独立验证阈值复核。只接受单个种子的 full 验证标签与未舍入概率。"""

from fractions import Fraction
from math import isfinite
from numbers import Real


def _probability(value, name):
    if (isinstance(value, bool) or not isinstance(value, Real)
            or not 0 <= value <= 1 or not isfinite(value)):
        raise ValueError(f"{name} 必须是 [0, 1] 内的有限实数")
    return float(value)


def validate(labels, scores, threshold):
    """逐格重算两类宏 F1，返回可直接写入 JSON 的摘要。阈值不符则抛出 ValueError。

    调用方须保证两个序列按同一验证样本顺序排列。这里不读取文件，不依赖训练代码。
    """
    y = list(labels)
    p = [_probability(s, "p_supported") for s in scores]
    supplied = _probability(threshold, "threshold")
    if not y or len(y) != len(p):
        raise ValueError("验证标签和分数必须非空且等长")
    if any(not isinstance(t, Real) or t not in (0, 1) for t in y):
        raise ValueError("标签只能是 0 或 1")
    y = [int(t) for t in y]
    pos = sum(y)
    neg = len(y) - pos
    if not pos or not neg:
        raise ValueError("验证集必须包含两个类别")

    values = {}
    counts = {}
    for i in range(1, 100):
        cutoff = i / 100
        # 把正确放行与错误放行分开计数，精确计算两个类别各自的 F1。
        tp = fp = 0
        for actual, prob in zip(y, p):
            if prob >= cutoff:
                if actual:
                    tp += 1
                else:
                    fp += 1
        fn, tn = pos - tp, neg - fp
        f1_pos = Fraction(2 * tp, 2 * tp + fp + fn)
        f1_neg = Fraction(2 * tn, 2 * tn + fp + fn)
        values[i] = (f1_pos + f1_neg) / 2
        counts[i] = dict(tp=tp, fp=fp, tn=tn, fn=fn)

    peak = max(values.values())
    tied = [i for i, score in values.items() if score == peak]
    # 以百分之一为整数单位比较距离，避免等距阈值的浮点误差。
    winner = min(tied, key=lambda i: (abs(i - 50), -i))
    expected = winner / 100
    if supplied != expected:
        raise ValueError(f"验证阈值不符，独立核验为 {expected:.2f}，收到 {supplied!r}")
    return dict(status="PASS", n=len(y), positives=pos, negatives=neg,
                grid_points=len(values), threshold=expected,
                tied_thresholds=[i / 100 for i in tied], macro_f1=float(peak),
                exact_macro_f1=str(peak), **counts[winner])


if __name__ == "__main__":
    import json
    from math import nextafter

    # 人工构造，包含正负恰好反向、两侧等距的最优平台和包含边界的精确判定。
    result = validate([1, 0], [0.49, 0.50], 0.51)
    assert result["exact_macro_f1"] == "1/3" and len(result["tied_thresholds"]) == 98
    assert validate([0, 1], [0, 1], 0.50)["grid_points"] == 99
    for i in range(1, 100):
        t = i / 100
        result = validate([0, 1], [nextafter(t, 0), t], t)
        assert result["tied_thresholds"] == [t] and result["exact_macro_f1"] == "1"
        json.dumps(result, allow_nan=False)
    for bad in (([], [], .5), ([0, 1], [.25], .5), ([0, 0], [.1, .2], .5),
                ([0, 2], [.1, .4], .5), ([1, 0], [.49, .50], .49),
                ([0, 1], [float("nan"), .5], .5), ([0, 1], [.1, 1.01], .5),
                ([0, 1], [.3, .9], float("inf")), ([0, 1], [[.1], [.5]], .5)):
        try:
            validate(*bad)
        except ValueError:
            continue
        raise AssertionError("未拒绝非法输入或错误阈值")
    print("H2 阈值复核自测通过，仅使用虚构样本")
