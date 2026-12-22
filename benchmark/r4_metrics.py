"""Amendment 4. Summarize supplied case rows, including explicit run failures.

One row per intended case and method. A missing response must be represented by
a row with no decision. An omitted row cannot be reconstructed from a CSV.
No I/O here. All intervals reuse the company order and draws in dev_metrics.
"""
from collections import Counter, defaultdict
from math import isfinite
from dev_metrics import _samples, _metric

STATES = {
    "SUPPORTED": "accept", "CONTRADICTED": "reject", "INSUFFICIENT": "unverified",
    "ACCEPT": "accept", "REJECT": "reject", "UNVERIFIED": "unverified",
}
S_KINDS = ("Period", "Unit", "Metric", "Arithmetic", "wrong-row citation")
X_KINDS = ("Missing", "Period", "Scope", "Arithmetic")
KINDS = {s.casefold(): s for s in S_KINDS + X_KINDS + ("Control",)}
KINDS["citation"] = "wrong-row citation"
EMPTY = ("", "0", "FALSE", "NULL", "NONE", "N/A")
FAILED = {"FAILED", "FAILURE", "ERROR", "RUN_FAILURE", "REFUSAL", "REFUSED",
          "TIMEOUT", "MISSING", "MISSING_RESPONSE", "PARSE_FAILURE", "PARSE_ERROR",
          "TECHNICAL_FAILURE", "INVALID_RESPONSE", "CANCELLED", "CANCELED"}


def _tag(x):
    return str(x or "").strip().upper().replace(" ", "_").replace("-", "_")


def _decision(row):
    raw = _tag(row.get("decision", row.get("verdict")))
    status = _tag(row.get("run_status", row.get("status")))
    if status in FAILED:
        return "failed", status
    for k in ("failed", "error", "failure", "run_failure", "refusal", "parse_error"):
        if _tag(row.get(k)) not in EMPTY:
            return "failed", k.upper()
    if raw not in STATES:
        reason = raw if raw in FAILED else "MISSING_RESPONSE" if raw in EMPTY else "INVALID_RESPONSE"
        return "failed", reason
    return STATES[raw], None


def _row(r):
    if any(r.get(k) in (None, "") for k in ("id", "base_id", "track", "company", "kind", "method")):
        raise ValueError("Empty case or grouping field")
    truth = str(r["supported"]).strip().lower()
    if truth not in ("true", "false", "1", "0"):
        raise ValueError("Missing or invalid control label")
    supported = truth in ("true", "1")
    kind = str(r["kind"]).strip()
    kind = KINDS.get(kind.casefold(), kind)
    if kind == "Control" and not supported:
        raise ValueError("Control labelled as faulty")
    t = r.get("tokens")
    if t is None or str(t).strip().casefold() in ("", "none", "null", "n/a"):
        t = None
    else:
        if isinstance(t, bool) or not isfinite(float(t)) or float(t) < 0:
            raise ValueError("Invalid token count")
        t = float(t)
    d, failure = _decision(r)
    return dict(id=r["id"], base_id=r["base_id"], company=r["company"], track=r["track"],
                method=r["method"], kind="Control" if supported else kind, supported=supported,
                decision=d, failure=failure, tokens=t)


def _summary(rows, kinds, companies, samples, is_x):
    good = [r for r in rows if r["supported"]]
    bad = [r for r in rows if not r["supported"]]
    counts = Counter(r["decision"] for r in rows)

    def measure(subset, event, failed=lambda r: r["decision"] == "failed"):
        # A partial run keeps all planned rows in the denominator. A class with
        # zero returned verdicts has no estimate, even if its input size is known.
        nfail = sum(failed(r) for r in subset)
        values = [] if nfail == len(subset) else [(r["company"], event(r)) for r in subset]
        m = _metric(values, companies, samples)
        m.update(denominator=len(subset), failures=nfail, incomplete=bool(nfail))
        return m

    def reject(r):
        return r["decision"] == "reject"

    def release(r):
        return r["decision"] == "accept"

    def unverified(r):
        return r["decision"] == "unverified"

    by_kind = {k: [r for r in bad if r["kind"] == k] for k in kinds}
    costs = _metric(((r["company"], r["tokens"]) for r in rows if r["tokens"] is not None),
                    companies, samples)
    missing_costs = len(rows) - costs["denominator"]
    costs.update(incomplete=bool(missing_costs))
    out = dict(
        n=len(rows), n_controls=len(good), n_errors=len(bad),
        companies=len({r["company"] for r in rows}),
        decisions={d: counts[d] for d in ("accept", "reject", "unverified", "failed")},
        incomplete=bool(counts["failed"]),
        failure_counts=dict(sorted(Counter(r["failure"] for r in rows if r["failure"]).items())),
        coverage=measure(rows, lambda r: reject(r) or release(r)),
        unverified_rate=measure(rows, unverified),
        unverified_by_kind={k: measure(v, unverified) for k, v in {"Control": good, **by_kind}.items()},
        recall=measure(bad, reject), false_rejection_rate=measure(good, reject),
        error_acceptance=measure(bad, release), control_acceptance=measure(good, release),
        recall_by_kind={k: measure(v, reject) for k, v in by_kind.items()},
        release_by_kind={k: measure(v, release) for k, v in by_kind.items()},
        tokens_per_claim=costs, tokens_missing=missing_costs,
    )
    if is_x:
        def key(r):
            return r["company"], r["base_id"]

        controls = {key(r): r for r in good}
        if len(controls) != len(good):
            raise ValueError("Duplicate X control")
        pairs = [r for r in bad if key(r) in controls]

        def pair(subset):
            return measure(subset, lambda r: release(controls[key(r)]) and reject(r),
                           lambda r: r["failure"] is not None or controls[key(r)]["failure"] is not None)

        out.update(
            missing_acceptance=out["release_by_kind"]["Missing"],
            paired_accuracy=pair(pairs),
            paired_accuracy_by_kind={k: pair([r for r in pairs if r["kind"] == k]) for k in kinds},
            unpaired_errors=len(bad) - len(pairs),
            controls_without_errors=len(controls.keys() - {key(r) for r in bad}),
        )
    return out


def summarize(rows, seed=2417, draws=1000):
    """Accept an iterable of dictionaries or csv.DictReader. Return JSON-ready metrics."""
    if type(draws) is not int or draws <= 0 or type(seed) is not int:
        raise ValueError("Require a positive integer draw count and an integer seed")
    groups = defaultdict(lambda: defaultdict(list))
    seen, metadata = set(), {}
    for raw in rows:
        r = _row(raw)
        identity = (r["track"], r["company"], r["id"])
        fields = (r["base_id"], r["kind"], r["supported"])
        row_id = identity, r["method"]
        if metadata.setdefault(identity, fields) != fields or row_id in seen:
            raise ValueError("Duplicate prediction or inconsistent case metadata")
        seen.add(row_id)
        groups[r["track"]][r["method"]].append(r)

    settings = dict(
        seed=seed, draws=draws, confidence=0.95,
        sampling="Company bootstrap with replacement within track. Identical draws across methods.",
        interval="Linear 2.5% and 97.5% percentiles over draws with a nonzero denominator.",
        recall="Explicit reject / all faulty cases. False rejection is explicit reject / all controls.",
        release="Explicit accept only. Unverified is a separate state and remains in the denominator.",
        failures="Include one row per planned request. Failures stay in denominators, never in verdict "
                 "numerators. Partial metrics are incomplete. All-failed or absent groups are null.",
        tokens="Recorded tokens including zero and known costs of failed requests. Missing counts excluded.",
        X_pair="One control accepted and corresponding error rejected, pooled over available pairs.",
    )
    output = dict(settings=settings, tracks={})
    for track in sorted(groups):
        methods = groups[track]
        records = [r for block in methods.values() for r in block]
        companies = sorted({r["company"] for r in records}, key=lambda c: (str(type(c)), str(c)))
        samples = _samples(companies, seed, draws)
        is_x = track.casefold() == "x"
        kinds = sorted(set(X_KINDS if is_x else S_KINDS) | {r["kind"] for r in records if not r["supported"]})
        output["tracks"][track] = {
            m: _summary(methods[m], kinds, companies, samples, is_x)
            for m in sorted(methods, key=str)
        }
    return output
