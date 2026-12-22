"""Offline method and error-type comparisons from saved predictions only."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

import metrics


METHODS = {"numbers": "Numeric match", "tfidf": "TF-IDF + LR",
           "frozen": "Frozen encoder", "finetuned": "Fine-tuned"}
VARIANTS = ("full", "claim_only", "claim_question", "shuffled", "no_header", "no_unit_period")
DECISIONS = {"SUPPORTED": 1, "CONTRADICTED": 0, "INSUFFICIENT": -1}
RATES = {
    "strict_detection_rate": "Detected", "strict_false_rejection_rate": "False reject",
    "error_release_rate": "Errors", "control_release_rate": "Controls",
    "insufficient_rate": "Insufficient", "accuracy": "Accuracy",
    "macro_f1": "Macro F1", "majority_accuracy": "Majority",
}


def _rates(y, decision):
    """严格检出只计明确反驳。二分类的放行只计明确支持。"""
    accepted = decision == 1
    scores = metrics.scores(y, accepted)
    controls = int(y.sum())
    errors = y.size - controls
    return {
        "strict_detection_rate": metrics.ratio(np.count_nonzero((decision == 0) & ~y), errors),
        "strict_false_rejection_rate": metrics.ratio(np.count_nonzero((decision == 0) & y), controls),
        "error_release_rate": metrics.ratio(np.count_nonzero(accepted & ~y), errors),
        "control_release_rate": metrics.ratio(np.count_nonzero(accepted & y), controls),
        "insufficient_rate": float(np.mean(decision == -1)),
        "error_insufficient_rate": metrics.ratio(np.count_nonzero((decision == -1) & ~y), errors),
        "control_insufficient_rate": metrics.ratio(np.count_nonzero((decision == -1) & y), controls),
        "accuracy": scores["accuracy"],
        "macro_f1": scores["macro_f1"] if controls and errors else np.nan,
        "majority_accuracy": max(controls, errors) / y.size,
    }


def _summarize(y, decision, companies, seed):
    controls = int(y.sum())
    groups = len(np.unique(companies))
    err_groups = len(np.unique(companies[~y]))
    ctrl_groups = len(np.unique(companies[y]))
    # 同组各方法按相同的公司顺序和种子重采样。单一公司的类内率不报区间。
    support = dict(strict_detection_rate=err_groups, error_release_rate=err_groups,
                   error_insufficient_rate=err_groups, control_insufficient_rate=ctrl_groups,
                   strict_false_rejection_rate=ctrl_groups, control_release_rate=ctrl_groups)
    boot = [_rates(y[i], decision[i]) for i in metrics.bootstrap_indices(companies, seed)]
    estimates = {k: metrics.estimate(v, [sample[k] for sample in boot], support.get(k, groups))
                 for k, v in _rates(y, decision).items()}
    return dict(n=int(y.size), errors=int(y.size - controls), controls=controls,
                companies=groups, error_companies=err_groups, control_companies=ctrl_groups,
                insufficient_errors=int(np.count_nonzero((decision == -1) & ~y)),
                insufficient_controls=int(np.count_nonzero((decision == -1) & y)),
                metrics=estimates)


def _groups(ids, tracks, y, trained_types):
    labels = np.array([tracks[key]["track"] for key in ids])
    kinds = np.array([tracks[key]["error_type"] for key in ids])
    if not np.array_equal(kinds == "Control", y):
        raise ValueError("error_type must equal Control exactly for supported rows")
    yield "method_comparison", "All", None, None, np.ones(len(ids), bool)
    for track in sorted(set(labels.tolist())):
        mask = labels == track
        yield "method_comparison", track, None, None, mask
        # 逐类对照来自同一赛道，跨类别重复使用，不能将各类别人数相加。
        for kind in sorted(set(kinds[mask & ~y].tolist())):
            yield "error_types", track, kind, kind not in trained_types, mask & (y | (kinds == kind))


def _read(path, threshold):
    rows, y, p, companies = metrics.predictions(path)
    if "decision" in rows[0]:
        try:
            d = np.array([DECISIONS[r["decision"]] for r in rows], dtype=np.int8)
        except KeyError as exc:
            raise ValueError(f"{path}: invalid three-way decision {exc}") from exc
        source = "explicit"
    else:
        d = (p >= threshold).astype(np.int8)
        source = "threshold"
    return rows, y.astype(bool), d, companies, source


def _csv(path, records):
    def flatten(r):
        out = {k: v for k, v in r.items() if k != "metrics"}
        for k, m in r["metrics"].items():
            out[k] = m["value"]
            out[k + "_low"], out[k + "_high"] = m["ci95"] or (None, None)
            out[k + "_valid"] = m["valid_bootstrap"]
        return out
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(flatten(records[0])))
        writer.writeheader()
        writer.writerows(map(flatten, records))


def _table(out, name, records, debug):
    """按印刷点设置列宽，PDF 保留可检索文字。"""
    plt = metrics.pyplot()
    by_type = name == "error_types"
    navy, teal, blue, amber = "#102C46", "#087E83", "#3759AF", "#BD5929"
    muted = "#50657A"
    rows = sorted((r for r in records if r["variant"] == "full"),
                  key=lambda r: (r["track"], r["error_type"] or ""))
    if not rows:
        return
    titles = ["Track"] + (["Error type", "Unseen?"] if by_type else [])
    widths = [43] + ([94, 58] if by_type else []) + [106, 45, 51] + [79] * len(RATES)
    titles += ["Method", "Errors", "Controls", *RATES.values()]
    pos = np.cumsum([18] + widths)
    centers = (pos[:-1] + pos[1:]) / 2
    start = len(widths) - len(RATES)
    width, height = int(pos[-1] + 18), 174 + 34 * len(rows)
    with plt.rc_context({"pdf.fonttype": 42, "font.family": "DejaVu Sans"}):
        fig = plt.figure(figsize=(width / 72, height / 72))
        ax = fig.add_axes([0, 0, 1, 1], xlim=(0, width), ylim=(height, 0))
        ax.axis("off")

        def label(x, y, text, size=10, color=navy, bold=False, align="center"):
            ax.text(x, y, text, va="center", ha=align, color=color, fontsize=size,
                    weight="bold" if bold else "normal", parse_math=False)

        title = "Performance by error type" if by_type else "Verifier performance by method"
        label(18, 22, title, 18, navy, True, "left")
        tag = "SYNTHETIC ONLY  /  PIPELINE CHECK" if debug else "FULL INPUT"
        label(width - 18, 22, tag, 10, amber if debug else teal, True, "right")
        label(18, 45, f"Full input     /     Rates in %     /     95% company bootstrap intervals below estimates ({metrics.N_BOOT:,} draws)",
              10, muted, align="left")
        for a, b, heading, color in [
            (0, start, "Comparison sample", navy), (start, start + 2, "Strict assessment", teal),
            (start + 2, start + 4, "Release rate", blue), (start + 4, start + 5, "All cases", muted),
            (start + 5, len(widths), "Binary acceptance", navy),
        ]:
            label((pos[a] + pos[b]) / 2, 69, heading, 10, color, True)
            ax.hlines(80, pos[a] + 2, pos[b] - 2, color, linewidth=1.5)
        for x, title in zip(centers, titles):
            label(x, 93, title, 9.3, navy, True)
        previous = None
        band = 0
        for i, r in enumerate(rows):
            top = 105 + i * 34
            group = (r["track"], r["error_type"])
            first = group != previous
            if first:
                band += 1
                ax.hlines(top, 18, width - 18, "#B9C9D7", linewidth=.7)
            if band % 2:
                ax.axhspan(top, top + 34, xmin=18 / width, xmax=1 - 18 / width, color="#F1F6FA", lw=0)
            if first:
                label(centers[0], top + 17, r["track"], 11, navy, True)
                if by_type:
                    label(centers[1], top + 17, r["error_type"])
                    unseen = r["training_unseen"]
                    label(centers[2], top + 17, "Yes" if unseen else "No", 10, amber if unseen else muted, True)
            previous = group
            label(pos[start - 3] + 6, top + 17, METHODS[r["method"]], 10.5, align="left")
            for x, count in zip(centers[start - 2:start], [r["errors"], r["controls"]]):
                label(x, top + 17, f"{count:,}")
            for x, key in zip(centers[start:], RATES):
                m = r["metrics"][key]
                if m["value"] is None:
                    label(x, top + 17, "NA", 10, muted)
                    continue
                label(x, top + 11, f"{100 * m['value']:.1f}", 11)
                ci = m["ci95"]
                interval = f"[{100 * ci[0]:.1f}, {100 * ci[1]:.1f}]" if ci else "CI unavailable"
                label(x, top + 24, interval, 8.2, muted)
        ax.hlines(height - 69, 18, width - 18, navy, linewidth=1)
        notes = [
            "Detected and false reject count explicit contradictions among errors and controls, respectively. Only supported claims are released.",
            "Insufficient decisions stay in all denominators and count as withheld for binary scores. Majority gives the accuracy of the larger class.",
            ("Unseen means absent from training. Each type reuses all controls in its track. " if by_type else "")
            + "Macro F1 requires both classes. NA indicates an undefined estimate.",
        ]
        for i, note in enumerate(notes):
            label(18, height - 53 + 16 * i, note, 9.6, muted, align="left")
        fig.savefig(out / (name + ".png"), dpi=220)
        fig.savefig(out / (name + ".pdf"))
        plt.close(fig)


def build(root, out, tracks, trained_types, seed=2417, debug=True, thresholds=None, variants=VARIANTS):
    """Compare saved method/variant/pred.csv files. tracks is an ID-keyed audit map."""
    root, out = Path(root), Path(out)
    variants = tuple(variants)
    if not variants or len(set(variants)) != len(variants) or set(variants) - set(VARIANTS):
        raise ValueError("Choose distinct known variants")
    if thresholds is None:
        if not debug:
            raise ValueError("Supply frozen thresholds for evaluation")
        thresholds = dict.fromkeys(METHODS, .5)
    if set(thresholds) != set(METHODS) or not all(0 <= t <= 1 for t in thresholds.values()):
        raise ValueError("Supply one threshold in [0,1] per method")
    if not tracks or any(not m["track"] or not m["error_type"] or m["track"] == "All" for m in tracks.values()):
        raise ValueError("Need one track and error type per ID. All is reserved for pooled results.")
    trained_types = sorted(set(trained_types))
    purpose = "SYNTHETIC_ONLY" if debug else "evaluation"
    report = dict(purpose=purpose, seed=seed, thresholds=thresholds, variants=variants,
                  trained_types=trained_types, bootstrap_draws=metrics.N_BOOT,
                  intervals="95% company percentile. Undefined draws excluded. At least two contributing companies required.",
                  definition="Rates in [0,1]. Explicit decisions override thresholds. Strict rejection requires CONTRADICTED. Only SUPPORTED is released. Macro F1 requires both classes. Each error type reuses all same-track controls.",
                  method_comparison=[], error_types=[], inputs=[])
    reference = {}
    for variant in variants:
        expected = None
        for method, threshold in thresholds.items():
            path = root / method / variant / "pred.csv"
            if variant == "shuffled":
                evidence_log=json.loads((path.parent / "eligibility.json").read_bytes())
                if evidence_log["total"] != len(tracks) or evidence_log["skipped_no_cross_company_donor"] != len(tracks)-evidence_log["included"]:
                    raise ValueError("Inconsistent shuffle eligibility counts")
                if evidence_log["included"]==0:
                    with path.open(encoding="utf-8-sig", newline="") as stream:
                        rd=csv.DictReader(stream)
                        if expected not in (None,[]) or "id" not in (rd.fieldnames or []) or next(rd,None) is not None:
                            raise ValueError("Expected a header-only CSV across all methods")
                    expected=[]
                    report["inputs"].append(dict(method=method, variant=variant,total=len(tracks),included=0,
                        skipped=len(tracks),sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
                    continue
            rows, y, decision, companies, source = _read(path, threshold)
            if variant=="shuffled":
                if len(rows)!=evidence_log["included"] or any(not r.get("evidence_company_group_id") or
                        r["company"]==r["evidence_company_group_id"] or r["question_id"]==r["evidence_question_id"] for r in rows):
                    raise ValueError("Invalid cross-company control")
            ids = [r["id"] for r in rows]
            if set(ids) - tracks.keys() or (variant != "shuffled" and len(ids) != len(tracks)):
                raise ValueError(f"{path}: prediction IDs do not match metadata")
            if expected is not None and ids != expected:
                raise ValueError(f"{path}: methods must use the same IDs")
            expected = ids
            for r, truth in zip(rows, y):
                identity = (r["company"], r["question_id"], truth)
                if reference.setdefault(r["id"], identity) != identity:
                    raise ValueError(f"{path}: inconsistent company, question or label for {r['id']}")
            report["inputs"].append(dict(method=method, variant=variant, total=len(tracks), included=len(ids),
                                         skipped=len(tracks) - len(ids), sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            for name, track, kind, unseen, mask in _groups(ids, tracks, y, trained_types):
                report[name].append(dict(purpose=purpose, method=method, variant=variant, track=track,
                                         error_type=kind, training_unseen=unseen, decision_source=source,
                                         threshold=threshold if source == "threshold" else None,
                                         **_summarize(y[mask], decision[mask], companies[mask], seed)))
    out.mkdir(exist_ok=True, parents=True)
    metrics.write_json(out / "comparison.json", report)
    for name in ("method_comparison", "error_types"):
        if report[name]:
            _csv(out / (name + ".csv"), report[name])
            _table(out, name, report[name], debug)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tracks", type=Path, required=True, help="JSON object keyed by prediction ID")
    parser.add_argument("--trained-types", type=Path, required=True, help="JSON list of training error types")
    parser.add_argument("--thresholds", type=Path, help="JSON object keyed by method")
    parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=VARIANTS)
    parser.add_argument("--seed", type=int, default=2417)
    parser.add_argument("--evaluation", dest="debug", action="store_false")
    args = vars(parser.parse_args())
    for field in ("tracks", "trained_types", "thresholds"):
        if args[field]:
            args[field] = json.loads(args[field].read_text(encoding="utf-8-sig"))
    build(**args)
