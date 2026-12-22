"""Amendment 3 reference eligibility. Pure item operations, no split access or model calls.
The legacy decoder and fault generator are imported read-only. Never pass audit
fields, programs, or operand locations to a verifier.
"""
import re
from collections import defaultdict
from decimal import Decimal as D, DecimalException, ROUND_HALF_UP, localcontext

import s_faults
from s1_arithmetic import _infer, _norm, _ROWS
from base import blob, sha
from eligibility import fix, number, power_allowed, scalar
from fin_program import calculate, table_op
from single_docs import assemble, cut, scales, tidy

ROW_FAULT = "wrong-row citation"
TYPES = ("Period", "Unit", "Metric", "Arithmetic", ROW_FAULT)
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+"
# A duplicate in a FinQA parenthesis is an annotation, not a second observation.
_SPAN = re.compile(
    r"(?<![\w.+\-,])(?P<neg>[-+]\s*|\(\s*)?(?:\$\s*)?"
    r"(?P<num>" + _NUMBER + r")\s*(?P<pct>%?)(?!\w|\.\d|,\d)"
)
_ECHO = re.compile(r"\s*\(\s*(" + _NUMBER + r")\s*(%?)\s*\)")
_EXPECTED = (ValueError, IndexError, TypeError, KeyError, AttributeError, DecimalException, AssertionError)


def _tokens(text):
    """Return (displayed magnitude with sign, percent marker, offset) in a cited sentence."""
    text = fix(text)
    end = 0
    for m in _SPAN.finditer(text):
        if m.start() < end:
            continue
        val = D(m["num"].replace(",", ""))
        sign = (m["neg"] or "").strip()
        if sign == "(" and not text[m.end():].lstrip().startswith(")"):
            continue
        if not sign and re.search(r"[-(]\s*(?:\$\s*)?$", text[:m.start()]):
            continue
        val = -val if sign in ("(", "-") else val
        yield val, bool(m["pct"]), m.start()
        echo = _ECHO.match(text, m.end())
        if echo and D(echo[1].replace(",", "")) == abs(val) and (sign == "-" or m["pct"]):
            end = echo.end()


def _cited_values(item, flags):
    """Use only cited table *body* cells and cited sentences from the actual source."""
    table = item["table"]
    sentences = item.get("pre_text", []) + item.get("post_text", [])
    by_literal = defaultdict(set)
    for key, original in item["qa"]["gold_inds"].items():
        match = re.fullmatch(r"(table|text)_(\d+)", key)
        if not match or not tidy(original):
            flags.append("invalid_source_location")
            continue
        idx = int(match[2])
        if match[1] == "text":
            if idx >= len(sentences) or tidy(sentences[idx]) != tidy(original):
                flags.append("text_source_mismatch")
                continue
            for val, pct, start in _tokens(original):
                by_literal[val, pct].add((key, start))
        elif idx >= len(table) or not table[idx] or len(table[idx]) != len(table[0]):
            flags.append("invalid_table_row")
        elif idx:
            for j, raw in enumerate(table[idx][1:], 1):
                val = cut(raw)
                if val:
                    by_literal[D(val[0]), bool(val[1])].add((key, j))
    return by_literal


def _s2(item, flags):
    qa = item["qa"]
    gold = scalar(qa.get("answer", ""))
    if gold is None:
        flags.append("missing_or_unparsed_display_answer")
    if type(qa.get("exe_ans")) not in (int, float) or not D(str(qa["exe_ans"])).is_finite():
        flags.append("non_numeric_execution")
        return
    if not qa.get("gold_inds"):
        flags.append("missing_source")
        return
    numbers = _cited_values(item, flags)
    program = qa.get("program") or ""
    if not program.strip():
        flags.append("missing_formula")
        return
    table_program = program.startswith("table_")
    try:
        if table_program:
            result, _, args = table_op(program, item["table"], qa["gold_inds"])
        else:
            result, _, args = calculate(program)
    except DecimalException:
        flags.append("undefined_or_nonfinite")
        return
    except (ValueError, IndexError):
        flags.append("operation_not_replayed")
        return
    if not result.is_finite():
        flags.append("undefined_or_nonfinite")
        return
    if abs(result-D(str(qa["exe_ans"]))) > D("0.00000500001"):
        flags.append("execution_conflict")
    if gold is not None:
        factors = (1, 100) if "%" in qa["answer"] else (1,)
        matches = {result*s for s in factors if (result*s).quantize(gold) == gold}
        if not matches:
            flags.append("display_execution_conflict")
        elif len(matches) != 1:
            flags.append("ambiguous_display_scale")
    if not args:
        flags.append("missing_source_operand")
    elif table_program:
        # The operation selects one row by name. The column order binds repeated
        # equal values without guessing which cell was meant.
        label = program.split("(", 1)[1].rsplit(", none)", 1)[0]
        rows = [j for j, row in enumerate(item["table"]) if j and row and row[0] == label
                and f"table_{j}" in qa["gold_inds"]]
        if len(rows) != 1:
            flags.append("ambiguous_table_operand")
        else:
            for col, arg in enumerate(args, 1):
                k = (D(arg.rstrip("%")), arg.endswith("%"))
                if (f"table_{rows[0]}", col) not in numbers.get(k, ()):
                    flags.append("unbound_literal")
    else:
        for arg in args:
            # Never conflate 12 with 12%, or +12 with -12 (12).
            matches = numbers.get((D(arg.rstrip("%")), arg.endswith("%")), ())
            if not matches:
                flags.append("unbound_literal")
            elif len(matches) != 1:
                flags.append("ambiguous_literal")


def _direct(item, gold, flags):
    """Recheck only the explicit CP1 locator. Do not search uncited filing text."""
    rec = item["record"]
    q = fix(rec["question"]).lower()
    target = fix(str(rec["answer"])).lower()
    hits = []
    for ref, page in zip(item["locator"]["refs"], rec["evidence"], strict=True):
        full = page["evidence_text_full_page"]
        lo, hi = ref["excerpt"]
        for row in ref["locations"]:
            if row["kind"] == "named_row_cells":
                if not row.get("answer_cell"):
                    continue
                coord = row["answer_cell"]
                if coord not in row["cells"] or len(row["cells"]) != len(row["header_years"]):
                    flags.append("invalid_source_location")
                    continue
                year = row["header_years"][row["cells"].index(coord)]
                if re.search(r"(?:19|20)\d\d", q) and year not in q:
                    flags.append("period_conflict")
                section = full[lo:min(hi, lo+400)]
            elif row["kind"] in ("explicit_sentence", "explicit_row_cell") and len(row["cells"]) == 1:
                coord = row["cells"][0]
                start, end = row["span"]
                if not (lo <= start <= coord[0] < coord[1] <= end <= hi):
                    flags.append("invalid_source_location")
                    continue
                section = full[start:end]
            else:
                flags.append("invalid_source_location")
                continue
            a, b = coord
            if not (0 <= lo <= a < b <= hi <= len(full)):
                flags.append("invalid_source_location")
                continue
            text = full[a:b]
            v = number(text)
            if v is None or not v.is_finite():
                flags.append("unbound_literal")
                continue
            if "capital expenditure" in q and gold >= 0:
                v = abs(v)
            if "%" in text and "%" not in target and "percent" not in target:
                flags.append("unresolved_percentage_unit")
                continue
            source_unit, goal_unit = scales(section), scales(target) or scales(q)
            if source_unit and goal_unit:
                exps = {"thousand":3, "million":6, "billion":9}
                powers = [exps[source_unit]-exps[goal_unit]]
            elif ("%" in target or "percent" in target) and "%" not in text:
                powers = [0, 2]
            else:
                powers = [0]
            matches = {v*D(10)**power for power in powers if power_allowed(rec, full, power)
                       and (v*D(10)**power).quantize(gold) == gold}
            if len(matches) != 1:
                flags.append("ambiguous_display_scale" if matches else "direct_value_conflict")
            hits.append((ref["page_one"], a, b))
    if len(hits) != 1:
        flags.append("ambiguous_direct_source" if hits else "missing_direct_source")


def _replay_s1(rec, r, gold):
    # Eligibility must not depend on whether a wrong alternative can be generated.
    # Replay the same correct expression even if its mutation rounds to the same answer.
    inputs=[]
    def value(role,year):
        hits=[c for c in r['cells'] if c['ref'] in r['refs'] and str(c['period'])==str(year)
              and re.fullmatch(_ROWS[role],_norm(c['metric']))]
        if len(hits)!=1 or hits[0] in inputs:raise ValueError('ambiguous operand')
        inputs.append(hits[0])
        return D(hits[0]['value'])
    try:
        result=_infer(tidy(rec['question']).lower(),value,'%' in rec['answer'],'$' in rec['answer'])
        if result and result[0].is_finite() and result[0].quantize(gold)==gold:
            return inputs
    except (ValueError,DecimalException):
        pass
    return []

def _s1(item, r, flags):
    rec = item["record"]
    gold = scalar(rec["answer"])
    if gold is None:
        flags.append("missing_or_unparsed_display_answer")
        return
    if r["calculation"] == "direct":
        _direct(item, gold, flags)
    elif r["calculation"] == "derived":
        anchors=_replay_s1(rec,r,gold)
        if not anchors:
            flags.append("missing_or_unreplayed_formula")
            return
        if len({x['id'] for x in anchors}) != len(anchors):
            flags.append("unbound_formula_operand")
        if any(x["ref"] not in r["refs"] for x in anchors):
            flags.append("uncited_operand")
        if len({x["unit"] for x in anchors}) != 1 or any(not x["unit"] for x in anchors):
            flags.append("incompatible_or_missing_input_unit")
    else:
        flags.append("unsupported_method")


def screen(item):
    """One mutually exclusive primary reason and all detected flags, in stable order."""
    flags = []
    try:
        with localcontext() as ctx:
            ctx.prec = 50
            ctx.rounding = ROUND_HALF_UP
            is_s1 = "record" in item
            if not is_s1:
                _s2(item, flags)
                if "non_numeric_execution" in flags or "missing_source" in flags:
                    return dict(include=False, primary=flags[0], flags=list(dict.fromkeys(flags)))
            elif scalar(item["record"].get("answer", "")) is None:
                flags.append("missing_or_unparsed_display_answer")
            r = assemble(item)
            flags.extend(r["notes"])
            if not r["refs"] or any(not r["evidence"].get(k, "").strip() for k in r["refs"]):
                flags.append("missing_source")
            if is_s1:
                _s1(item, r, flags)
    except _EXPECTED as exc:
        flags.append("reference_decode_" + type(exc).__name__)
    flags = list(dict.fromkeys(flags))
    return dict(include=not flags, primary=flags[0] if flags else None, flags=flags)


def _row(item, ref):
    """Actual body row from the same source. A text excerpt/header is not a row."""
    if "record" in item:
        # named rows and adjacent decoys use the same page:span notation
        return any(c["ref"] == ref for c in assemble(item)["cells"])
    prefix = item["filename"] + "#table_"
    if not ref.startswith(prefix) or not ref[len(prefix):].isdigit():
        return False
    i = int(ref[len(prefix):])
    t = item["table"]
    return (0 < i < len(t) and len(t[i]) == len(t[0]) and bool(tidy(t[i][0]))
            and any(cut(x) is not None for x in t[i][1:]))


def screened_cases(item):
    """Use dev02 as-is, then keep only the five protocol-authorized S fault classes."""
    audit = screen(item)
    is_s1 = "record" in item
    audit.update(track="S1" if is_s1 else "S2",
                 base_id=item["record"].get("financebench_id") if is_s1 else item.get("id"),
                 omitted={})
    if not audit["include"]:
        audit["omitted"] = {k: "excluded_family" for k in TYPES}
        return [], audit
    cases, why = s_faults.generate(item)
    omitted = {ROW_FAULT if k == "Citation" else k:v for k,v in why.items() if k != "Scope"}
    keep = []
    for case in cases:
        kind = case["kind"]
        if kind == "Scope":
            continue
        if kind == "Citation":
            mutation = case["source"]["mutation"]
            a, b = mutation["replaced"], mutation["substitute"]
            if a == b or not _row(item,a) or not _row(item,b):
                omitted[ROW_FAULT] = "requires_two_distinct_real_table_rows"
                continue
            case["kind"] = ROW_FAULT
            case["id"] = sha(blob([case["track"],case["base_id"],ROW_FAULT]))
        keep.append(case)
    assert keep and keep[0]["kind"] == "Control" and keep[0]["supported"] is True
    assert len(keep) + len(omitted) == len(TYPES)+1
    assert len({sha(blob(x["visible"]["evidence"])) for x in keep}) == 1
    audit["omitted"] = omitted
    return keep, audit
