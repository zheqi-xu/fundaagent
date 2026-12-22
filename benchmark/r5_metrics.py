"""Amendment 5. Compare release and explicit rejection on the same pairs.

The two primary rates are error_acceptance and control_acceptance. All inputs
follow r4_metrics.summarize, including one row per planned request and method.
Only existing predictions are scored here. No I/O or model calls.
"""
from collections import defaultdict

import r4_metrics as r4
from dev_metrics import _metric, _samples
from r4_metrics import S_KINDS, X_KINDS


def _add_pairs(out, rows, companies, samples):
    """Match one control to all of its variants within one track and method."""
    controls = {}
    errors = []
    for r in rows:
        key = r["company"], r["base_id"]
        if r["supported"]:
            if key in controls:
                raise ValueError("Multiple controls for one company and base_id")
            controls[key] = r["decision"]
        else:
            errors.append((key, r))

    by_kind = {kind: [] for kind in out["release_by_kind"]}
    pairs = []
    for key, r in errors:
        if key in controls:
            pair = r["company"], controls[key], r["decision"]
            pairs.append(pair)
            by_kind[r["kind"]].append(pair)

    def measure(subset, allowed):
        failures = sum(c == "failed" or e == "failed" for _, c, e in subset)
        # R4 retains planned denominators but suppresses all-failed estimates.
        values = [] if failures == len(subset) else (
            (company, c == "accept" and e in allowed) for company, c, e in subset
        )
        metric = _metric(values, companies, samples)
        metric.update(denominator=len(subset), failures=failures, incomplete=bool(failures))
        return metric

    for name, allowed in (("paired_accuracy", ("reject", "unverified")),
                          ("strict_paired_accuracy", ("reject",))):
        out[name] = measure(pairs, allowed)
        out[name + "_by_kind"] = {k: measure(v, allowed) for k, v in by_kind.items()}
    out["unpaired_errors"] = len(errors) - len(pairs)
    out["controls_without_errors"] = len(controls.keys() - {key for key, _ in errors})


def summarize(rows, seed=2417, draws=1000):
    """Return JSON-ready R4 metrics with release and strict pairs on every track."""
    rows = list(rows)
    report = r4.summarize(rows, seed=seed, draws=draws)
    report["settings"].update(
        primary_metrics=["error_acceptance", "control_acceptance"],
        supplementary_metrics=["recall", "false_rejection_rate", "strict_paired_accuracy"],
        pairing="Within track, method, company and base_id. One pair per matched error. "
                "Unmatched rows count in the individual rates only. A failure on either "
                "side counts as one failed pair and never as a success.",
        paired_accuracy="Accepted control and rejected or unverified error / matched pairs.",
        strict_paired_accuracy="Accepted control and explicitly rejected error / matched pairs.",
        X_pair="Same definitions as S. The former X paired_accuracy is strict_paired_accuracy.",
    )
    groups = defaultdict(lambda: defaultdict(list))
    for raw in rows:
        r = r4._row(raw)
        groups[r["track"]][r["method"]].append(r)
    for track, methods in groups.items():
        # Replay the exact R4 cluster order and seeded draws once per track.
        companies = sorted({r["company"] for block in methods.values() for r in block},
                           key=lambda c: (str(type(c)), str(c)))
        samples = _samples(companies, seed, draws)
        for method, block in methods.items():
            _add_pairs(report["tracks"][track][method], block, companies, samples)
    return report
