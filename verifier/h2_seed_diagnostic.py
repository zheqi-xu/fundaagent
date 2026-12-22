"""逐种子配对差诊断。纯内存调用，不改变 h2_preregistered.paired 的主判据。"""
from collections.abc import Mapping

import numpy as np

from h2_preregistered import SEEDS, doubled, paired


def seed_diagnostic(align, companies):
    """按一个已对齐组调用，输入与 paired 相同，外层键为整数种子。

    每行依次为 full 正、full 负、shuffled 正、shuffled 负的原始支持概率。
    调用者事先核对配对、公司、供体和排序。输出 per_seed 使用字符串键，
    delta_pp 和 ci95_pp 以百分点表示。k 是逐种子下限大于零的个数。
    未完整对齐时不抽样、不计算 k/3，不会用缺失值构造分母。
    """
    groups = [] if companies is None else list(companies)
    n = len(groups)
    report = dict(status="incomplete", n=n, company_groups=None, per_seed={},
                  k=None, k_over_3=None, not_estimable=3, issues=[])
    issues = report["issues"]
    if not n:
        issues.append("no_pairs")
    elif any(not isinstance(c, str) or not c.strip() for c in groups):
        issues.append("invalid_company_group")
    else:
        report["company_groups"] = len(set(groups))
    if not isinstance(align, Mapping):
        issues.append("invalid_alignment")
        align = {}
    if set(align).difference(SEEDS):
        issues.append("unexpected_seed")

    arrays = {}
    for seed in SEEDS:
        row = dict(status="pending", delta_pp=None, ci95_pp=None,
                   lower_gt_zero=None, invalid_pairs=None)
        report["per_seed"][str(seed)] = row
        if seed not in align or align[seed] is None:
            row.update(status="missing_seed", invalid_pairs=n)
        elif not n:
            row.update(status="no_pairs", invalid_pairs=0)
        else:
            try:
                p = np.asarray(align[seed], dtype=np.float64)
            except (TypeError, ValueError, OverflowError):
                row["status"] = "invalid_array"
            else:
                if p.shape != (n, 4):
                    row["status"] = "invalid_shape"
                    row["received_rows"] = int(p.shape[0]) if p.ndim else None
                else:
                    good = np.isfinite(p) & (p >= 0) & (p <= 1)
                    row["invalid_pairs"] = int((~good.all(axis=1)).sum())
                    if row["invalid_pairs"]:
                        row["status"] = "invalid_probabilities"
                    else:
                        arrays[seed] = p
        if seed not in arrays:
            issues.append(f"{seed}/{row['status']}")

    if issues:
        for seed in arrays:
            report["per_seed"][str(seed)]["status"] = "incomplete_alignment"
        return report
    if report["company_groups"] == 1:
        report["status"] = "point_only"
        issues.append("single_company_group")
        for seed, p in arrays.items():
            d = doubled(p[:, 0], p[:, 1]) - doubled(p[:, 2], p[:, 3])
            report["per_seed"][str(seed)].update(
                status="point_only", delta_pp=100 * float(d.sum() / (2 * n)))
        return report

    # 一次调用，三种子及两个输入共享公司的重抽样。直接比较未舍入下限。
    result = paired(arrays, groups)
    k = 0
    for key, diff in result["delta"]["per_seed"].items():
        lo, hi = diff["ci95"]
        positive = lo > 0.0
        report["per_seed"][key].update(
            status="ok", delta_pp=100 * diff["value"],
            ci95_pp=[100 * lo, 100 * hi], lower_gt_zero=positive)
        k += int(positive)
    report.update(status="ok", k=k, k_over_3=f"{k}/3", not_estimable=0,
                  draws=result["draws"], bootstrap_seed=result["seed"])
    return report


def self_check():
    firms = ["b", "a", "b", "c"]
    win, tie, loss = [.9, .1, .1, .9], [.5, .5, .3, .3], [.2, .8, .7, .1]
    x = {2417: [win] * 4, 2418: [tie] * 4, 2419: [loss] * 4}
    r = seed_diagnostic(x, firms)
    assert r["k_over_3"] == "1/3" and not r["per_seed"]["2418"]["lower_gt_zero"]
    assert r["per_seed"]["2418"]["ci95_pp"] == [0., 0.]
    assert seed_diagnostic({s: [win] * 4 for s in SEEDS}, firms)["k"] == 3
    assert seed_diagnostic({s: [tie] * 4 for s in SEEDS}, firms)["k"] == 0
    half = seed_diagnostic({s: [[.5, .5000001, .1, .9]] for s in SEEDS}, ["a"])
    assert half["k"] is None and half["per_seed"]["2417"]["delta_pp"] == 50.
    assert half["per_seed"]["2419"]["ci95_pp"] is None
    broken = seed_diagnostic({2417: [win] * 4, 2418: [tie] * 4}, firms)
    assert broken["k"] is None and broken["per_seed"]["2419"]["status"] == "missing_seed"
    for bad in ([], [win] * 3, [[.5, None, .1, .9]] * 4, [[.1, 2, .3, .4]] * 4):
        assert seed_diagnostic({**x, 2419: bad}, firms)["k_over_3"] is None
    assert seed_diagnostic({}, [])["status"] == "incomplete"
    assert seed_diagnostic(x, ["a", "b", "", "d"])["k"] is None
    varied = {**x, 2417: [win, loss, tie, loss]}
    check = seed_diagnostic(varied, firms)
    for key, entry in paired(varied, firms)["delta"]["per_seed"].items():
        row = check["per_seed"][key]
        assert row["ci95_pp"] == [100 * x for x in entry["ci95"]]
        assert row["delta_pp"] == 100 * entry["value"]


if __name__ == "__main__":
    self_check()
    print("Synthetic per-seed diagnostic checks passed")
