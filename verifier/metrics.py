"""Offline B1/B2 metrics. The positive class is Supported (1)."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

BINS = 10
N_BOOT = 1000
FLAGS = ("has_calc", "missing_header", "cross_doc")


def read_csv(path, required):
    with Path(path).open("r", newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        names = reader.fieldnames or []
        if len(names) != len(set(names)):
            raise ValueError(f"Duplicate CSV columns in {path}")
        missing = sorted(set(required) - set(names))
        if missing:
            raise ValueError(f"Missing columns in {path}: {missing}")
        rows = []
        seen = set()
        for i, row in enumerate(reader, 2):
            if None in row or any(not (row[k] or "").strip() for k in required):
                raise ValueError(f"{path}:{i}: check required fields and CSV quoting")
            row = {k: (v or "").strip() for k, v in row.items()}
            if row["id"] in seen:
                raise ValueError(f"{path}:{i}: duplicate prediction ID")
            seen.add(row["id"])
            rows.append(row)
    if not rows:
        raise ValueError(f"No rows in {path}")
    return sorted(rows, key=lambda row: row["id"])


def bit(value):
    v = str(value).strip().lower()
    if v in ("1", "true"):
        return 1
    if v in ("0", "false"):
        return 0
    raise ValueError("Labels, decisions and flags must be 0 or 1")


def predictions(path, flags=False):
    fields = ["id", "company", "question_id", "y", "p_supported"]
    rows = read_csv(path, fields + (list(FLAGS) if flags else []))
    y = np.array([bit(r["y"]) for r in rows], dtype=np.int8)
    p = np.array([float(r["p_supported"]) for r in rows], dtype=float)
    if not np.all(np.isfinite(p) & (p >= 0) & (p <= 1)):
        raise ValueError("p_supported must be finite and in [0,1]")
    companies = np.array([r["company"] for r in rows])
    if any(x.lower() in ("unknown", "na", "n/a", "none", "null", "nan") for x in companies):
        raise ValueError("Unknown company groups cannot be bootstrapped")
    return rows, y, p, companies


def ratio(numerator, denominator):
    return float(numerator / denominator) if denominator else float("nan")


def scores(y, accepted, rejected=None):
    """Only explicit rejections count as detections. Omit rejected for binary input."""
    y = np.asarray(y, dtype=bool)
    accepted = np.asarray(accepted, dtype=bool)
    rejected = ~accepted if rejected is None else np.asarray(rejected, dtype=bool)
    if y.shape != accepted.shape or y.shape != rejected.shape or not y.size:
        raise ValueError("Need equally sized nonempty arrays")
    if np.any(accepted & rejected):
        raise ValueError("An outcome cannot be both accepted and rejected")
    # 三态下，证据不足既不算检出，也不算误拒。两类 F1 各按一对其余计算。
    n_supported = int(np.count_nonzero(y))
    n_wrong = y.size - n_supported
    tp = int(np.count_nonzero(y & accepted))
    tn = int(np.count_nonzero(~y & rejected))
    f1_pos = ratio(2 * tp, n_supported + np.count_nonzero(accepted))
    f1_neg = ratio(2 * tn, n_wrong + np.count_nonzero(rejected))
    return {
        "accuracy": ratio(tp + tn, y.size),
        "f1": f1_pos,
        "f1_unsupported": f1_neg,
        "macro_f1": (f1_pos + f1_neg) / 2,
        "detection_rate": ratio(tn, n_wrong),
        "false_rejection_rate": ratio(np.count_nonzero(y & rejected), n_supported),
    }


def calibration(y, p):
    """ECE of p(Supported) against observed supported frequency."""
    b = np.minimum((p * BINS).astype(np.int64), BINS - 1)
    n = np.bincount(b, minlength=BINS)
    observed = np.bincount(b, weights=y, minlength=BINS)
    predicted = np.bincount(b, weights=p, minlength=BINS)
    ece = np.abs(observed - predicted).sum() / y.size
    freq = np.divide(observed, n, out=np.full(BINS, np.nan), where=n > 0)
    conf = np.divide(predicted, n, out=np.full(BINS, np.nan), where=n > 0)
    return float(ece), n, freq, conf


def bootstrap_indices(companies, seed):
    """Draw whole companies with replacement and keep every within-company row."""
    labels, inv = np.unique(companies, return_inverse=True)
    ordering = np.argsort(inv, kind="stable")
    groups = np.split(ordering, np.cumsum(np.bincount(inv))[:-1])
    rng = np.random.default_rng(seed)
    for _ in range(N_BOOT):
        yield np.concatenate([groups[i] for i in rng.integers(0, len(labels), len(labels))])


def estimate(value, replicates, n_groups):
    valid = np.asarray(replicates, dtype=float)
    valid = valid[np.isfinite(valid)]
    known = bool(np.isfinite(value))
    ci = None
    if known and valid.size >= 2 and n_groups >= 2:
        ci = np.quantile(valid, [0.025, 0.975]).tolist()
    return {"value": float(value) if known else None, "ci95": ci, "valid_bootstrap": int(valid.size)}


def metadata(rows, seed, threshold, debug, pred_file):
    return {
        "purpose": "DEBUG_ONLY" if debug else "evaluation",
        "seed": seed, "threshold": threshold, "n": len(rows),
        "companies": len({r["company"] for r in rows}),
        "questions": len({(r["company"], r["question_id"]) for r in rows}),
        "supported": sum(bit(r["y"]) for r in rows),
        "prediction_sha256": hashlib.sha256(Path(pred_file).read_bytes()).hexdigest(),
        "bootstrap": {"unit": "company", "draws": N_BOOT, "level": 0.95,
                      "method": "paired company percentile. Undefined draws excluded. Null for fewer than two companies."},
        "definition": "Supported=1. Accept if p_supported >= threshold. F1 uses Supported. Detection is recall of Not Supported. False rejection is rejection among Supported.",
    }


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, allow_nan=False, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def pyplot():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def plot_reliability(report, out):
    from chart_style import BLUE, MUTED, STYLE, TEAL, export, interval, sheet

    plt = pyplot()
    with plt.rc_context(STYLE):
        fig = sheet(plt, report, "Reliability of predicted support", 6.8)
        ax = fig.add_axes([.105, .216, .39, .602])
        ax.set_title("Observed vs. predicted support", loc="left", pad=11)
        ax.plot([0, 1], [0, 1], ls="--", color=MUTED, lw=1.4, zorder=1)
        for rec in report["bins"]:
            if rec["count"]:
                x, freq = rec["mean_probability"], rec["supported_frequency"]
                interval(ax, x, freq["ci95"], TEAL)
                ax.plot(x, freq["value"], "o", color=TEAL, ms=8.5,
                        markeredgecolor="white", markeredgewidth=1, zorder=3)
        ticks = np.linspace(0, 1, 6)
        ax.set(xlim=(-.03, 1.03), ylim=(-.03, 1.03), xticks=ticks, yticks=ticks,
               xlabel="Mean predicted probability", ylabel="Observed share supported")
        ax.grid()

        # 同一组分箱同时展示样本量，避免在校准点上叠放计数。
        ece = report["metrics"]["ece"]
        fig.text(.59, .839, "Expected calibration error", fontsize=12, weight="bold")
        fig.text(.59, .755, f'{ece["value"]:.3f}', fontsize=23, weight="bold", color=BLUE)
        ci = ece["ci95"]
        label = f"95% CI  {ci[0]:.3f} to {ci[1]:.3f}" if ci else "95% CI unavailable"
        fig.text(.59, .707, label, fontsize=10.5, color=MUTED)
        dist = fig.add_axes([.59, .216, .36, .371])
        dist.set_title("Claims per probability bin", loc="left", pad=11)
        bins = report["bins"]
        counts = [r["count"] for r in bins]
        bars = dist.bar([(r["from"] + r["to"]) / 2 for r in bins], counts,
                        width=.84 / len(bins), color=BLUE)
        dist.bar_label(bars, labels=[f"{n:,}" if n else "" for n in counts],
                       padding=4, fontsize=9)
        dist.set(xlim=(0, 1), ylim=(0, 1.21 * max(counts)), xticks=ticks,
                 yticks=[], xlabel="Predicted probability of support")
        dist.spines["left"].set_visible(False)
        export(fig, plt, out, "reliability", report,
               f"Dots show nonempty bins of {len(bins)} equal-width bins. The dashed line marks perfect calibration.")


def cli(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--pred", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=2417)
    parser.add_argument("--threshold", type=float, default=.5)
    parser.add_argument("--debug", action="store_true", help="Mark all outputs as synthetic checks.")
    return parser


def evaluate(pred, out, seed=2417, threshold=.5, debug=False, method=None):
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be in [0,1]")
    rows, y, p, companies = predictions(pred)
    accepted = p >= threshold
    report = metadata(rows, seed, threshold, debug, pred)
    if method: report["method"]=method
    point = scores(y, accepted)
    point["ece"], counts, freq, conf = calibration(y, p)
    boot = {k: [] for k in point}
    by_bin = []
    for idx in bootstrap_indices(companies, seed):
        sample = scores(y[idx], accepted[idx])
        sample["ece"], _, f, _ = calibration(y[idx], p[idx])
        by_bin.append(f)
        for k, v in sample.items():
            boot[k].append(v)
    groups = report["companies"]
    report["metrics"] = {k: estimate(v, boot[k], groups) for k, v in point.items()}
    report["confusion_true_by_pred_01"] = np.bincount(2 * y + accepted, minlength=4).reshape(2, 2).tolist()
    report["calibration"] = "10 equal-width p_supported bins, left inclusive. Last bin includes 1."
    report["bins"] = [
        {"from": i / BINS, "to": (i + 1) / BINS, "count": int(counts[i]),
         "mean_probability": float(conf[i]) if counts[i] else None,
         "supported_frequency": estimate(freq[i], np.asarray(by_bin)[:, i], groups)}
        for i in range(BINS)]
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "metrics.json", report)
    plot_reliability(report, out)
    return report


if __name__ == "__main__":
    parser=cli("Evaluate a binary financial evidence verifier offline.")
    parser.add_argument("--method",help="Display name for the calibration figure")
    evaluate(**vars(parser.parse_args()))
