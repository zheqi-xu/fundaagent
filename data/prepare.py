"""Create ID-only inventories. Downloaded data must stay outside the repository."""

from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
import argparse
import json
import math
from pathlib import Path
import sys

from download import DATASETS, MANIFEST, HERE, external, check_file, checked_tree
from splits import check_locator, choose, fin_key, grouped, pilot_companies, sha

sys.path.insert(0, str(HERE.parent / "benchmark"))
import eligibility
from base import blob
from r3_screen import screen
import r6_tat


def load(folder, dataset, name, **kwargs):
    digest = DATASETS[dataset]["files"][name]
    data = check_file((folder / name).read_bytes(), digest, name)
    if name.endswith(".jsonl"):
        return [json.loads(line, **kwargs) for line in data.splitlines() if line.strip()]
    return json.loads(data, **kwargs)


def inventory_fb(folder):
    docs = load(folder, "fb", "reports.jsonl")
    meta = defaultdict(list)
    for entry in docs:
        meta[entry["doc_name"]].append(entry)
    tree = checked_tree((folder / "fb_tree.json").read_bytes(), DATASETS["fb"])
    pdfs = {Path(name).stem.casefold(): obj["sha"] for name, obj in tree.items() if name.endswith(".pdf")}
    eligible = defaultdict(list)
    reasons = Counter()
    for row in load(folder, "fb", "fb.jsonl"):
        reason, hit = eligibility.locate(row, meta, pdfs)
        reasons[reason] += 1
        if hit:
            check_locator(row, hit)
            hit["source_git_blob"] = pdfs[row["doc_name"].casefold()]
            eligible[row["company"]].append({"record": row, "locator": hit})
    dev = grouped(eligible, pilot_companies(docs))
    groups = {"development": dev, "holdout": set(eligible) - dev}
    outputs = {}
    for tag, companies in groups.items():
        rows = sorted((x for c in companies for x in eligible[c]),
                      key=lambda x: x["record"]["financebench_id"])
        if sha(b"".join(map(blob, rows))) != MANIFEST["s1"][tag]:
            raise ValueError(f"FinanceBench {tag}: split mismatch")
        outputs[tag] = [x["record"]["financebench_id"] for x in rows]
    return {"ids": outputs, "eligibility": reasons}


def numeric_cohort(rows, count):
    index, issuers = {}, defaultdict(list)
    seen = set()
    for row in rows:
        uid = row["id"]
        if not uid or uid in seen or len(uid.splitlines()) != 1:
            raise ValueError("Missing or repeated FinQA ID")
        seen.add(uid)
        value = row["qa"]["exe_ans"]
        if type(value) not in (float, int) or not math.isfinite(value):
            continue
        issuers[fin_key(row)[0]].append(uid)
        index[uid] = row
    primary = choose(issuers, count)
    return index, primary, sorted(index.keys() - set(primary))


def inventory_fin(folder):
    # Draw by ID and issuer before applying the downstream reference screen.
    index, first, extra = numeric_cohort(load(folder, "fin", "fin_test.json"), 300)
    for name, ids in [("primary", first), ("extension", extra), ("combined", first + extra)]:
        expected = MANIFEST["s2"][name]
        if (len(ids) != expected["questions"] or
                sha("".join(i + "\n" for i in ids).encode()) != expected["ids_sha256"] or
                sha(b"".join(blob(index[i]) for i in ids)) != expected["jsonl_sha256"]):
            raise ValueError(f"FinQA {name}: split mismatch")
    stats = {}
    for name, group in [("primary", first), ("extension", extra)]:
        stats[name] = Counter(screen(index[i])["primary"] or "eligible" for i in group)
    return {"ids": {"primary": first, "extension": extra}, "screen": stats}


def tat_candidates(contexts):
    seen, ids, reasons = set(), [], Counter()
    for context in contexts:
        rows = r6_tat.source_rows(context)
        for q in context["questions"]:
            uid = q["uid"]
            if not uid or uid in seen:
                raise ValueError("Missing or repeated TAT-QA question UID")
            seen.add(uid)
            try:
                with localcontext() as ctx:
                    ctx.prec, ctx.rounding = 50, ROUND_HALF_UP
                    r6_tat.candidate(q, context, rows)
            except r6_tat.Ineligible as exc:
                reasons[str(exc)] += 1
            else:
                ids.append(uid)
    return {"ids": {"candidate_before_issuer_exclusions": ids}, "excluded": reasons}


def inventory_tat(folder):
    return tat_candidates(load(folder, "tat", "tat_train.json", parse_float=Decimal))


INVENTORIES = {"fb": inventory_fb, "fin": inventory_fin, "tat": inventory_tat}


def main():
    if not __debug__:
        raise SystemExit("Keep Python assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=external)
    parser.add_argument("output", type=external)
    parser.add_argument("datasets", nargs="+", choices=sorted(DATASETS))
    args = parser.parse_args()
    if not args.raw.is_dir():
        parser.error("Specify an existing download directory")
    args.output.mkdir(parents=True, exist_ok=False)
    for key in dict.fromkeys(args.datasets):
        report = INVENTORIES[key](args.raw)
        (args.output / (key + ".json")).write_bytes(blob(report))
        print(key, {tag: len(ids) for tag, ids in report["ids"].items()})


if __name__ == "__main__":
    main()
