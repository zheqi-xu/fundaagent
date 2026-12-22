"""H2 错行引用次要分析，预登记版本 eb63b4a。没有文件读写、模型训练或推理。

调用者事先限定 S2 合并样本 C 档错行引用，检查同题配对、种子间共用供体等身份约束。
summarize(pairs, probabilities) 只接收内存中的以下参数。
- pairs 中每项包含 positive_id、negative_id、company_group_id、positive_claim、negative_claim。
  ID 和公司组均用非空字符串，正例可共享，负例不可重复。
- probabilities[seed][view][id] 是未舍入支持概率。seed 为整数 2417、2418、2419。
  view 为 full、claim_only、shuffled、text_only。不得传入标签作为概率。
- 三条规则报告一次。模型在可解析总体、方向一致、方向相反和无方向平局四组分别报告。
  无效前缀整对剔出本项并报告。模型数据缺失时不以局部样本替代该组配对结果。
  单公司报告点值及胜平负，区间留空。比率以 0 至 1 表示，差值的范围为 −1 至 1。
"""
import math
import re
from collections import Counter
from collections.abc import Mapping
from numbers import Real

import numpy as np


SEEDS = (2417, 2418, 2419)
VIEWS = ("full", "claim_only", "shuffled", "text_only")
RULES = ("no_t1_or_t2", "ascending", "larger")
BOOT_SEED = 2417
DRAWS = 1000
TOL = 1e-6
_PREFIX = re.compile(r"^\[([^\[\]\r\n]+)\]\s*")


def text_only(claim):
    """只移除开头同一方括号引文和紧随空白，不改动其余文字。"""
    return _PREFIX.sub("", claim, count=1)


def unique_text_inputs(claims, encode_claim_only):
    """按裁剪后的 token 序列去重，返回唯一输入列表及 ID 到列表下标的映射。

    encode_claim_only(text) 由调用者提供，使用冻结的 claim_only 编码规则。
    同样的编码可按下标回填同一模型预测，不能在不同种子之间共享预测。
    """
    unique = {}
    slots = {}
    for sid, claim in claims.items():
        seq = tuple(encode_claim_only(text_only(claim)))
        if not seq:
            raise ValueError("empty text_only token sequence")
        slots[sid] = unique.setdefault(seq, len(unique))
    return list(unique), slots


def _prefix(claim):
    if not isinstance(claim, str) or not claim.strip():
        return None, "missing_claim"
    match = _PREFIX.match(claim)
    if not match:
        return None, "missing_or_malformed_prefix"
    table = []
    for token in match.group(1).split(","):
        token = token.strip()
        # 严格识别原可见 t 序号，不把段落号、列号或正文中的数字当行号。
        if re.fullmatch(r"p[0-9]+", token):
            continue
        if not re.fullmatch(r"t[0-9]+", token):
            return None, "malformed_citation_token"
        table.append(int(token[1:]))
    if not table:
        return None, "no_table_reference"
    return table, None


def citation_scores(claim):
    """仅由该条自身的原始可见前缀打分。解析失败返回 (None, reason)。"""
    table, reason = _prefix(claim)
    if reason:
        return None, reason
    return (int(not {1, 2}.intersection(table)), int(table == sorted(table)), sum(table)), None


def _higher(a, b):
    return 1 + int(a > b) - int(a < b)


def _model_points(positive, negative):
    diff = positive - negative
    return 1 if abs(diff) < TOL else 2 if diff > 0 else 0


def _probability(value):
    if value is None:
        return "missing"
    if (isinstance(value, bool) or not isinstance(value, Real) or
            not math.isfinite(value) or not 0 <= value <= 1):
        return "invalid"
    return None


def _aligned_scores(positive, negative, probabilities, equal_text):
    scores = []
    errors = set()
    for seed in SEEDS:
        source = probabilities.get(seed)
        if not isinstance(source, Mapping):
            errors.add(f"{seed}/missing_seed")
            continue
        row = []
        for v in VIEWS:
            view = source.get(v)
            if not isinstance(view, Mapping):
                errors.add(f"{seed}/{v}/missing_view")
                continue
            a, b = view.get(positive), view.get(negative)
            bad_a, bad_b = _probability(a), _probability(b)
            if bad_a:
                errors.add(f"{seed}/{v}/positive_{bad_a}")
            if bad_b:
                errors.add(f"{seed}/{v}/negative_{bad_b}")
            if bad_a or bad_b:
                continue
            # 审计复用冲突，不用构造的分数覆盖实际概率。
            if equal_text and v == "text_only" and a != b:
                errors.add(f"{seed}/{v}/inconsistent_duplicate")
            row.append(_model_points(float(a), float(b)))
        scores.append(row)
    return None if errors else scores, errors


def _intervals(x):
    return np.quantile(x, [.025, .975], axis=0, method="linear").T.tolist()


def _summarize_units(units, firms):
    """整数半分，维度依次为配对、方法。所有列使用同一组公司抽样。"""
    groups, which = np.unique(np.asarray(firms), return_inverse=True)
    g = len(groups)
    totals = np.zeros((g, units.shape[1]), dtype=np.int64)
    np.add.at(totals, which, units)
    center = totals.sum(axis=0) / (2 * len(firms))
    if g < 2:
        return center, [None] * units.shape[1]
    draws = np.random.default_rng(BOOT_SEED).integers(0, g, size=(DRAWS, g))
    sizes = np.bincount(which)[draws].sum(axis=1)
    # 先计配对数，再按抽中的公司次数加权，不平均公司得分。
    weight = np.zeros((DRAWS, g), dtype=np.int64)
    np.add.at(weight, (np.arange(DRAWS)[:, None], draws), 1)
    values = (weight @ totals) / (2 * sizes[:, None])
    return center, _intervals(values)


def _wtl(x):
    loss, ties, wins = np.bincount(x, minlength=3)
    return dict(wins=int(wins), ties=int(ties), losses=int(loss))


def _model(group):
    n = len(group)
    firms = [a["company"] for a in group]
    reasons = Counter(err for a in group for err in a["errors"])
    missing = sum(a["scores"] is None for a in group)
    result = dict(n=n, company_groups=len(set(firms)), incomplete_pairs=missing,
                  missing_by_reason=dict(sorted(reasons.items())), statistics=None)
    if not n or missing:
        return dict(**result, status="empty" if not n else "incomplete")
    scores = np.array([a["scores"] for a in group], dtype=np.int64)
    labels = VIEWS + ("full_minus_shuffled",)
    diff = scores[:, :, 0] - scores[:, :, 2]
    panel = np.concatenate((scores, diff[:, :, None]), axis=2)
    # 同一次重抽对相同公司内全部种子和视图求和，汇总区间来自每次的平均差。
    units = np.concatenate((panel, panel.sum(axis=1, keepdims=True)), axis=1)
    center, intervals = _summarize_units(units.reshape(n, -1), firms)
    stats = {}
    for col, label in enumerate(labels):
        per_seed = {}
        for i, seed in enumerate(SEEDS):
            offset = i * len(labels) + col
            point = dict(value=float(center[offset]), ci95=intervals[offset])
            if label in VIEWS:
                point.update(_wtl(scores[:, i, col]))
            per_seed[str(seed)] = point
        vals = [x["value"] for x in per_seed.values()]
        offset = len(SEEDS) * len(labels) + col
        interval = intervals[offset]
        stats[label] = dict(per_seed=per_seed, mean=float(center[offset] / len(SEEDS)),
                            minimum=min(vals), maximum=max(vals),
                            ci95=None if interval is None else [v / len(SEEDS) for v in interval])
    result.update(statistics=stats, status="ok" if result["company_groups"] > 1 else "single_company")
    return result


def _rules(group):
    firms = [a["company"] for a in group]
    n = len(group)
    if n == 0:
        return {key: dict(n=0, company_groups=0, wins=0, ties=0, losses=0, value=None,
                          ci95=None, status="empty") for key in RULES}
    x = np.asarray([a["rules"] for a in group], dtype=np.int64)
    center, bounds = _summarize_units(x, firms)
    return {key: dict(n=n, company_groups=len(set(firms)), **_wtl(x[:, j]),
                      value=float(center[j]), ci95=bounds[j],
                      status="ok" if bounds[j] is not None else "single_company")
            for j, key in enumerate(RULES)}


def summarize(pairs, probabilities):
    """返回可 JSON 序列化的无 ID 汇总。规则 1 分组，平局仅进入总体和 ties。"""
    if not isinstance(probabilities, Mapping):
        raise TypeError("probabilities must be keyed by integer seed")
    if set(probabilities) - set(SEEDS):
        raise ValueError("unexpected seed or key type")
    split = {k: [] for k in ("all", "consistent", "opposite", "ties")}
    seen = set()
    sides = {}
    unparsed = Counter()
    skipped = 0
    for item in pairs:
        positive = item.get("positive_id")
        negative = item.get("negative_id")
        company = item.get("company_group_id")
        if any(not isinstance(s, str) or not s.strip() for s in (positive, negative, company)):
            raise ValueError("missing pair identity or company")
        if negative in seen or positive == negative:
            raise ValueError("duplicate or ambiguous pair")
        seen.add(negative)
        claims = [item.get(k+"_claim") for k in ("positive", "negative")]
        for label, sid, text in zip((1, 0), (positive, negative), claims):
            identity = (label, company, text)
            if sides.setdefault(sid, identity) != identity:
                raise ValueError("inconsistent sample identity")
        a, b = map(citation_scores, claims)
        if a[1] or b[1]:
            for side, values in zip(("positive", "negative"), (a, b)):
                if values[1]:
                    unparsed[f"{side}/{values[1]}"] += 1
            skipped += 1
            continue
        rule_points = [_higher(x, y) for x, y in zip(a[0], b[0])]
        scores, errors = _aligned_scores(positive, negative, probabilities,
                                         text_only(claims[0]) == text_only(claims[1]))
        row = dict(company=company, rules=rule_points, scores=scores, errors=errors)
        split["all"].append(row)
        split[("opposite", "ties", "consistent")[rule_points[0]]].append(row)
    return dict(purpose="secondary_S2_C_wrong_row", protocol="eb63b4a", input_pairs=len(seen),
                parseable_pairs=len(split["all"]), unparsed_pairs=skipped,
                parse_failures_by_side=dict(sorted(unparsed.items())),
                bootstrap=dict(draws=DRAWS, seed=BOOT_SEED, unit="company", interval=.95,
                               method="linear_percentile"),
                rules=_rules(split["all"]), groups={k: _model(v) for k, v in split.items()})

def self_check():
    """仅虚构单元测试。既不读取样本也不写文件。"""
    import copy
    import json

    assert citation_scores("[p7, t3, t3, t12] t1 2030")[0] == (1, 1, 18)
    assert citation_scores("[t9, t2] body")[0] == (0, 0, 11)
    assert citation_scores("[t1] body")[0] == (0, 1, 1)
    assert citation_scores("[p1] t3")[1] == "no_table_reference"
    assert citation_scores("[t1,tX] t3")[1] == "malformed_citation_token"
    assert citation_scores("body [t1]")[0] is None
    assert text_only("[t1, p3]\t  keep [t4]  ") == "keep [t4]  "
    seq, index = unique_text_inputs({"p": "[t3] ABC", "n": "[t1] ABC", "q": "[t2] abc"},
                                    lambda s: list(s))
    assert len(seq) == 2 and index == {"p": 0, "n": 0, "q": 1}
    assert [_model_points(x, y) for x, y in [(TOL, 0), (0, TOL), (0, 0), (0, .9e-6)]] == [2, 0, 1, 1]

    # 两家重复公司、三项方向、平局和拒绝解析的不同情形。
    rows = [("C", "t8", "t2"), ("A", "t3", "t1"), ("A", "t1", "t3"),
            ("A", "t1", "t2"), ("B", "t3", "t6"), ("B", "p2", "t1"), ("C", "p1", "p3")]
    pairs = [dict(company_group_id=g, positive_id="g"+str(i), negative_id="f"+str(i),
                  positive_claim=f"[{x}] same {i}", negative_claim=f"[{y}] same {i}")
             for i, (g, x, y) in enumerate(rows)]
    predictions = {}
    codes = np.asarray([[2, 0, 1], [0, 2, 2], [0, 1, 1], [1, 2, 0], [0, 2, 0]])
    for j, s in enumerate(SEEDS):
        views = {v: {} for v in VIEWS}
        for i in range(5):
            for v in VIEWS:
                views[v]["g"+str(i)] = codes[i, j] / 2 if v == "full" else .5
                views[v]["f"+str(i)] = .5
        predictions[s] = views
    result = summarize(pairs, predictions)
    json.dumps(result, allow_nan=False)
    assert result["unparsed_pairs"] == 2 and result["parseable_pairs"] == 5
    assert sum(result["parse_failures_by_side"].values()) == 3
    assert [result["groups"][k]["n"] for k in ("consistent", "opposite", "ties")] == [2, 1, 2]
    assert result["rules"][RULES[0]]["value"] == .6
    assert result["rules"][RULES[1]]["ties"] == 5
    single = result["groups"]["opposite"]
    assert single["status"] == "single_company" and single["statistics"]["full"]["ci95"] is None
    assert single["statistics"]["full"]["per_seed"]["2417"]["ci95"] is None
    summary = result["groups"]["all"]["statistics"]
    assert summary["text_only"]["mean"] == .5
    assert summary["text_only"]["ci95"] == [.5, .5]
    assert summary["full"]["minimum"] == .3 and summary["full"]["maximum"] == .7
    assert abs(summary["full"]["mean"] - codes.mean()/2) < 1e-12

    # 朴素按公司复制原行，独立核验非等大公司组、三种子平均差和区间。
    rr = np.random.default_rng(2417)
    picked = {c: [i for i in range(5) if rows[i][0] == c] for c in ("A", "B", "C")}
    boot = []
    for _ in range(1000):
        draw = rr.choice(["A", "B", "C"], size=3)
        ii = [i for c in draw for i in picked[c]]
        boot.append(codes[ii].mean(0)/2)
    boot = np.array(boot)
    assert np.allclose(summary["full"]["ci95"], np.percentile(boot.mean(1), [2.5, 97.5]))
    assert np.allclose(summary["full_minus_shuffled"]["ci95"],
                       np.percentile(boot.mean(1)-.5, [2.5, 97.5]))
    for j, s in enumerate(SEEDS):
        assert np.allclose(summary["full"]["per_seed"][str(s)]["ci95"],
                           np.percentile(boot[:, j], [2.5, 97.5]))
    assert summarize(pairs[::-1], predictions) == result
    broken = copy.deepcopy(predictions)
    del broken[2419]["full"]["f2"]
    missing = summarize(pairs, broken)["groups"]
    assert missing["all"]["incomplete_pairs"] == 1 and missing["all"]["statistics"] is None
    assert missing["consistent"]["status"] == "ok"
    assert missing["opposite"]["status"] == "incomplete"
    broken[2419]["full"]["f2"] = math.nan
    assert summarize(pairs, broken)["groups"]["all"]["status"] == "incomplete"
    del broken[2419]
    assert summarize(pairs, broken)["groups"]["all"]["incomplete_pairs"] == 5
    assert summarize([], {})["rules"]["ascending"]["value"] is None
    assert summarize([], {})["groups"]["all"]["status"] == "empty"
    try:
        summarize([pairs[0], pairs[0]], predictions)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate pair accepted")
    print("H2 secondary synthetic checks passed")


if __name__ == "__main__":
    self_check()
