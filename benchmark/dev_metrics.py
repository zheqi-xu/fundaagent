"""Financial verification metrics. Pure standard library, no files, no model calls.

summarize(rows)["tracks"][track][method] contains micro-averages over rows
(or control/error pairs). Sampling units for intervals are companies. Methods
within each track share the same company draws, including repeated clusters.
"""
from collections import Counter, defaultdict
from math import fsum, isfinite
from random import Random


def _quantile(sorted_values, p):
    if not sorted_values:
        return None
    x = (len(sorted_values) - 1) * p
    i = int(x)
    return sorted_values[i] + (x - i) * (sorted_values[min(i + 1, len(sorted_values)-1)] - sorted_values[i])


def _samples(companies, seed, draws):
    rng = Random(seed)
    n = len(companies)
    return [tuple(Counter(rng.randrange(n) for _ in companies).items()) for _ in range(draws)]


def _metric(pairs, companies, samples):
    # 每条有效记录给出 (公司, 贡献)。缺失不计入分母，合法的 0 仍计入。
    totals = defaultdict(list)
    for c, x in pairs:
        totals[c].append(x)
    num = [fsum(totals.get(c, ())) for c in companies]
    den = [len(totals.get(c, ())) for c in companies]
    n = sum(den)
    values = []
    if n:
        for sample in samples:
            count = sum(den[j] * k for j, k in sample)
            if count:
                values.append(fsum(num[j] * k for j, k in sample) / count)
        values.sort()
    return {
        "estimate": fsum(num) / n if n else None,
        "numerator": fsum(num) if n else None,
        "denominator": n,
        "contributing_companies": len(totals),
        "ci95": [_quantile(values, 0.025), _quantile(values, 0.975)],
        "valid_draws": len(values),
    }


def _method(rows, companies, samples, kinds, is_x):
    good = [r for r in rows if r["supported"]]
    bad = [r for r in rows if not r["supported"]]
    decisions = Counter(r["decision"] for r in rows)

    def measure(subset, fn):
        return _metric(((r["company"], fn(r)) for r in subset), companies, samples)

    def rejected(r):
        return r["decision"] == "reject"

    out = {
        "n": len(rows),
        "companies": len({r["company"] for r in rows}),
        "n_controls": len(good), "n_errors": len(bad),
        "decisions": {k: decisions[k] for k in ("accept", "reject", "unverified")},
        "coverage": measure(rows, lambda r: r["decision"] != "unverified"),
        "unverified_rate": measure(rows, lambda r: r["decision"] == "unverified"),
        "recall": measure(bad, rejected),
        "false_rejection_rate": measure(good, rejected),
        "control_acceptance": measure(good, lambda r: r["decision"] == "accept"),
        "error_acceptance": measure(bad, lambda r: r["decision"] == "accept"),
        "tokens_per_claim": measure((r for r in rows if r["tokens"] is not None), lambda r: r["tokens"]),
        "tokens_missing": sum(r["tokens"] is None for r in rows),
        "recall_by_kind": {k: measure((r for r in bad if r["kind"] == k), rejected) for k in kinds},
    }
    if is_x:
        # 在同一公司和基础题内配对。对照未核验时配对失败，缺对照时不能形成一对。
        def key(r):
            return r["company"], r["base_id"]
        controls = {key(r): r["decision"] for r in good}
        if len(controls) != len(good):
            raise ValueError("Ambiguous X control: multiple supported rows for a company/base_id")
        pairs = [r for r in bad if key(r) in controls]

        def both_right(r):
            return controls[key(r)] == "accept" and rejected(r)

        out.update(
            missing_acceptance=measure((r for r in bad if r["kind"].casefold() == "missing"),
                                       lambda r: r["decision"] == "accept"),
            paired_accuracy=measure(pairs, both_right),
            paired_accuracy_by_kind={k: measure((r for r in pairs if r["kind"] == k), both_right)
                                     for k in kinds},
            unpaired_errors=len(bad) - len(pairs),
            controls_without_errors=len(set(controls) - {key(r) for r in bad}),
        )
    return out


def summarize(predictions, seed=2417, draws=1000):
    """Return JSON-ready statistics. Empty categories have null estimates and bounds."""
    if type(draws) is not int or draws < 1 or type(seed) is not int:
        raise ValueError("Require an integer seed and a positive integer draw count")
    groups = defaultdict(lambda: defaultdict(list))
    metadata, seen = {}, set()
    for r in predictions:
        t, m = r["track"], r["method"]
        if not isinstance(t, str) or not isinstance(r["kind"], str) or type(r["supported"]) is not bool:
            raise ValueError("Require string track/kind and a Boolean supported")
        if any(r[k] in (None, "") for k in ("id", "base_id", "track", "company", "kind", "method")):
            raise ValueError("Empty case or grouping field")
        if r["decision"] not in ("accept", "reject", "unverified"):
            raise ValueError("Unknown decision")
        tokens = r["tokens"]
        if tokens is not None and (type(tokens) not in (int, float) or not isfinite(tokens) or tokens < 0):
            raise ValueError("Require finite nonnegative tokens or None")
        identity = (t, r["company"], r["id"])
        info = (r["base_id"], r["kind"], r["supported"])
        if metadata.setdefault(identity, info) != info or (identity, m) in seen:
            raise ValueError("Duplicate prediction or inconsistent case metadata")
        seen.add((identity, m))
        groups[t][m].append(r)

    result = {
        "settings": {
            "seed": seed, "draws": draws, "confidence": 0.95,
            "sampling": "company bootstrap within track with replacement, same draws for every method",
            "interval": "linear percentile 2.5% and 97.5%, excluding draws with zero denominator",
            "decision": "only explicit reject counts for recall and false rejection, unverified stays in denominator",
            "tokens": "mean over recorded non-null counts including zero",
            "X_pair": "one control accepted and corresponding error rejected, micro-average over available pairs",
        },
        "tracks": {},
    }
    for track in sorted(groups):
        methods = groups[track]
        records = [r for group in methods.values() for r in group]
        companies = sorted({r["company"] for r in records}, key=lambda c: (str(type(c)), str(c)))
        samples = _samples(companies, seed, draws)
        x = track.casefold() == "x"
        kinds = {r["kind"] for r in records if not r["supported"]}
        defaults = ("Missing", "Period", "Arithmetic") if x else ("Period", "Unit", "Scope", "Metric", "Arithmetic", "Citation")
        kinds.update(k for k in defaults if k.casefold() not in {name.casefold() for name in kinds})
        result["tracks"][track] = {
            m: _method(methods[m], companies, samples, sorted(kinds), x)
            for m in sorted(methods, key=str)
        }
    return result
