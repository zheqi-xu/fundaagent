"""M5-adapted v1. Single-filing English checks on the public method packet only.

The resolver never uses a case identifier, gold field, sibling cases or a reference
program. Source ids are opaque keys for citation resolution. Unsupported
calculations and ambiguous operand bindings produce unverified. This is an
independent rule implementation, not the historical F024 binary.
"""
from dataclasses import dataclass
from decimal import Decimal as D, DecimalException, ROUND_HALF_UP, localcontext
import re

VERSION = "M5-adapted/3"
YEAR = r"(?<!\d)(?:19|20)\d\d(?![a-z0-9])"
NUM = r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
SCALE = {"thousand": D(1000), "million": D(10)**6, "billion": D(10)**9,
         "trillion": D(10)**12, "usd": D(1), "%": D(1)}
US = re.compile(r"\$|\busd\b|\bdollars?\b", re.I)
SIZES = re.compile(r"(thousand|million|billion|trillion)s?\b", re.I)


class Unclear(Exception):
    """Insufficient input or multiple plausible interpretations."""


class Conflict(Exception):
    """A cited cell, named metric or reconstructed answer is contradicted."""


def norm(x):
    return re.sub(r"[^a-z0-9]", "", x.lower())


def number(x):
    s = str(x).strip().replace(",", "").replace("−", "-").replace("$", "").strip()
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1].strip()
    n = D(s.rstrip("%").strip())
    if not n.is_finite():
        raise Unclear("nonfinite_value")
    return n


def unit(text):
    if "%" in text or re.search(r"\bpercent\b", text, re.I):
        return "%"
    if re.search(r"\b(?:eur|gbp|cny|yen|euros?|pounds?)\b|[€£¥]", text, re.I):
        raise Unclear("unsupported_currency")
    scales = {m.lower() for m in SIZES.findall(text)}
    if len(scales) > 1:
        raise Unclear("mixed_scale")
    return next(iter(scales), "usd" if US.search(text) else "")


def years(x):
    return list(dict.fromkeys(int(y) for y in re.findall(YEAR, x.lower())))


def date_of(x):
    yr = years(x)
    if len(yr) == 1:
        return yr[0]
    full = re.search(r"(?:dec|mar|jun|sep)[a-z. ]+(?:30|31)((?:19|20)\d{2})\b", x.lower())
    if full:
        return int(full[1])
    mt = re.search(r"(?:\d{1,2}/){2}(\d{2})\b", x)
    if mt:
        n = int(mt[1])
        return 1900 + n if n > 69 else 2000 + n
    return None


@dataclass(frozen=True)
class Cell:
    source: str
    row: str
    column: str
    year: int | None
    value: D
    scale: str

    def has_metric(self, metric):
        return norm(metric) in (norm(self.row), norm(self.column))


def parse_table(e):
    """Two-line header/row input, with explicit or whitespace-separated cells."""
    text = e["text"].strip("\n").replace("−", "-")
    if "|" not in text or text.count("\n") != 1:
        return []
    header, row = text.splitlines()
    h = [x.strip() for x in header.split("|")]
    cells = []
    if "|" in row:
        label, *data = [x.strip() for x in row.split("|")]
        if len(data) != len(h)-1:
            return []
        cols = h[1:]
    else:
        cols = [x for x in h if date_of(x)]
        if not cols:
            return []
        match = re.search(r"\s+(?=\$?\s*\(?\s*[-+]?\d)([\d,.$()%+\s-]+)$", row)
        if not match:
            return []
        label = row[:match.start()].strip()
        data = re.findall(r"\(?\s*" + NUM + r"\s*%?\)?", match[1])
        if len(cols) != len(data):
            return []
    for col, raw in zip(cols, data):
        # FinQA's signed value may be followed by the same unsigned magnitude.
        raw = raw.strip().replace("$", "").strip()
        mt = re.fullmatch(r"(" + NUM + r")\s*(%?)(?:\s*\(\s*(" + NUM + r")\s*%?\s*\))?", raw)
        if mt and mt[3] and abs(number(mt[1])) != abs(number(mt[3])):
            continue
        if mt:
            val = number(mt[1])
        elif re.fullmatch(r"\(\s*" + NUM + r"\s*\)", raw):
            val = number(raw)
        else:
            continue
        scale = "%" if "%" in raw else unit(h[0] + " " + col)
        if "|" not in row:
            scale = unit(header)
        cells.append(Cell(e["id"], label, col, date_of(col) or date_of(label), val, scale))
    return cells


def prose_series(e):
    """Bind an explicit ordered list of amounts to a list of equally many years."""
    s = e["text"].lower().replace("−", "-")
    if "|" in s:
        return []
    ys = years(s)
    matches = list(re.finditer(r"(\$\s*)?(" + NUM + r")\s*(?:(million|thousand|billion)s?\b|(%|percent\b))?", s))
    vals = []
    for m in matches:
        if not (m[1] or m[3] or m[4]):
            continue
        # Ignore duplicate percentages formatted as 12% ( 12 % ).
        if m[4] and re.search(r"%\s*\(\s*$", s[:m.start()]):
            continue
        vals.append((number(m[2]), "%" if m[4] else m[3] or "usd"))
    if len(ys) < 2:
        return []
    currency = [p for p in vals if p[1] != "%"]
    if len(currency) == len(ys):
        vals = currency
    if len(vals) != len(ys) or len({u for _, u in vals}) != 1:
        return []
    if "respectively" not in s and not re.search(r"from|versus|compared|during|fiscal|in (?:19|20)", s):
        return []
    return [Cell(e["id"], s, "", y, n, u) for y, (n, u) in zip(ys, vals)]


def bind(op, cited, others):
    """Verify the explicitly claimed operand against its row, column, sign and scale."""
    yr = date_of(op["period"])
    if not yr or not norm(op["metric"]):
        raise Unclear("operand_key_unknown")
    key = lambda c: c.has_metric(op["metric"]) and c.year == yr
    cand = [c for c in cited if key(c)]
    if not cand:
        if any(key(c) for c in others):
            raise Conflict("cited_row_does_not_bind_operand")
        raise Unclear("operand_not_located")
    if len({(c.value, c.scale) for c in cand}) != 1:
        raise Unclear("ambiguous_operand")
    c = cand[0]
    u = unit(op["unit"])
    if not c.scale or not u:
        raise Unclear("operand_scale_unknown")
    if (u == "%") != (c.scale == "%"):
        raise Conflict("operand_unit_conflict")
    if c.value * SCALE[c.scale] != number(op["value"]) * SCALE[u]:
        raise Conflict("operand_scale_conflict" if u != c.scale else "operand_value_conflict")
    return c


def unique(rows):
    rows = list(rows)
    if not rows or len({(x.value, x.scale) for x in rows}) != 1:
        raise Unclear("ambiguous_cell")
    return rows[0]


def common(rows):
    """Values in one disclosed unit. A missing scale never implies a conversion."""
    if not rows or len({x.scale for x in rows}) != 1:
        raise Unclear("incompatible_units")
    return [x.value for x in rows]


def mean(nums):
    return sum(nums, D(0)) / len(nums)


def financial(q, cells, yrs):
    """Standard single-filing metrics with named rows and explicit annual periods."""
    if not yrs:
        return None
    y = yrs[0]
    roles = {
        "sales": r"(?:total)?(?:net)?(?:revenues?|sales)(?:net)?",
        "income": r"(?:total)?operating(?:income|profit)(?:loss)?|incomefromoperations",
        "da": r"depreciationandamortization(?:expense)?",
        "capex": r"(?:capital(?:spending|expenditures?)|(?:purchasesof|additionsto|paymentsfor)property(?:plantand|and)equipment(?:ppe)?)",
        "ppe": r"property(?:plantand|and)equipment(?:net)?",
        "assets": r"totalassets", "equity": r"total(?:stockholders|shareholders)?equity",
        "ni": r"net(?:incomeloss|income|loss)(?:attributableto.*)?",
        "payable": r"accountspayable", "inv": r"inventor(?:y|ies)(?:net)?",
        "cost": r"costof(?:sales|goodssold|revenues?)", "cfo": r"netcash(?:providedby|from)operatingactivities",
    }
    used = []

    def get(role, yy):
        c = unique(c for c in cells if c.year == yy and re.fullmatch(roles[role], re.sub(
            r"note\d+$", "", norm(c.row))))
        used.append(c)
        return c.value

    def avg(role):
        return (get(role, y)+get(role, y-1))/2

    def measure(yy):
        if "free cash flow" in q:
            return get("cfo", yy) - abs(get("capex", yy))
        if "ebitda" in q:
            n = get("income", yy) + get("da", yy)
            if "less capex" in q or "minus capex" in q:
                return n - abs(get("capex", yy))
            if "margin" in q:
                return n / get("sales", yy)
            return n
        if re.search(r"operating (?:income |profit )?(?:% )?margin", q):
            return get("income", yy) / get("sales", yy)
        if re.search(r"capex|capital expenditure", q):
            n = abs(get("capex", yy))
            return n / get("sales", yy) if re.search(r"of (?:net )?(?:revenue|sales)", q) else n
        raise Unclear("unsupported_measure")

    if "days payable outstanding" in q or re.search(r"\bdpo\b", q):
        z = 365 * avg("payable") / (get("cost", y) + get("inv", y) - get("inv", y-1))
        typ = "scalar"
    elif "fixed asset turnover" in q:
        z, typ = get("sales", y) / avg("ppe"), "scalar"
    elif re.search(r"return on (?:assets|equity)", q):
        z = get("ni", y) / avg("assets" if "assets" in q else "equity")
        typ = "ratio"
    elif re.search(r"ebitda|capex|capital expenditure|operating (?:income |profit )?(?:% )?margin|free cash flow", q):
        typ = "ratio" if "margin" in q or re.search(r"of (?:net )?(?:revenue|sales)", q) else "amount"
        if "average" in q and len(yrs) >= 2 and 0 < yrs[1] - y <= 10:
            z = mean([measure(j) for j in range(y, yrs[1]+1)])
        elif "change" in q and len(yrs) == 2:
            z = measure(max(yrs)) - measure(min(yrs))
        elif len(yrs) == 1:
            z = measure(y)
        else:
            raise Unclear("unsupported_time_window")
    else:
        return None
    common(used)
    return z, typ, used[0].scale, "named_financial_formula"


STOP = set("a an and or of in on as at year ended us to for per from by what the is was were did does "
           "amount value percentage percent billion thousand million dollar total fiscal during change "
           "how many with company ratio debtors these which other average".split())


def terms(s):
    return {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", s.lower()) if w not in STOP}


def relevance(q, c):
    return len(terms(q) & terms(c.row+" "+c.column))


def series(q, cells, yrs, anchor):
    rows = {}
    for c in cells:
        if c.year:
            # A table can have years in the first column or in the headers.
            axis = c.row if date_of(c.column) else c.column + " " + c.row
            axis = re.sub(YEAR, "", axis.lower())
            k = norm(axis)
            rows.setdefault(k, []).append(c)
    choices = []
    for row in rows.values():
        yearmap = sorted({x.year for x in row})
        if len(yearmap) < 2:
            continue
        if len(yrs) >= 2:
            start, end = min(yrs),max(yrs)
        elif len(yrs) == 1:
            end = yrs[0]
            start = end - 1
            if "return" in q:
                mt = re.search(r"(\d+)[ -]year", q)
                if mt:
                    start = end - int(mt[1])
                elif len(yearmap) == 2:
                    start = yearmap[0]
        else:
            start, end = yearmap[0], yearmap[-1]
        if not (start in yearmap and end in yearmap):
            continue
        seq = [unique(x for x in row if x.year == year) for year in yearmap if start <= year <= end]
        if anchor and anchor not in row:
            continue
        score = max(relevance(q, c) for c in seq)
        if not score and not anchor:
            continue
        choices.append((score, seq))
    if not choices:
        raise Unclear("no_matching_time_series")
    candidates = [row for score,row in choices if score == max(x[0] for x in choices)]
    if len(candidates) != 1:
        raise Unclear("ambiguous_time_series")
    return candidates[0]


def ratio_direction(q,a,b):
    """A total on a component row (e.g. total tier capital) is not a denominator hint."""
    if a.row==b.row:
        texts=(a.column,b.column)
    else:
        texts=(a.row,b.row)
    # No complete definition of a regulatory ratio follows from row proximity.
    if re.search(r'\b(?:cet\d?|tier\s*\d+)\b',q) and 'ratio' in q and ' to ' not in q:
        raise Unclear('regulatory_ratio_not_defined')
    parts=re.search(r'\b(?:portion|percentage|proportion|fraction|percent|part|share)\s+of\s+(.+?)\s+(?:is|was|were|are|comes?|came|went|goes?)\s+(.+)',q)
    ratio=re.search(r'\bratio of (.+?)\s+to\s+(.+)',q)
    other=re.search(r'(.+?)\s+as (?:a |an )?(?:percent(?:age)?|fraction|proportion)\s+of\s+(.+)',q)
    m=parts or ratio or other
    if not m:return None
    den,num=m.groups() if parts else m.groups()[::-1]
    if parts:
        # If a source explicitly labels one side as the total, the part uses that base.
        total=[bool(re.match(r'^(?:grand )?total\b',s.strip().lower())) for s in texts]
        if total[0]!=total[1] and ('total' in den or any(s.strip().lower()=='total' for s in texts)):
            return (b,a) if total[0] else (a,b)
    terms_a,terms_b=map(terms,texts)
    def supports(candidate,altern,phrase):
        return len((candidate-altern)&terms(phrase))
    forward=supports(terms_a,terms_b,num)+supports(terms_b,terms_a,den)
    reverse=supports(terms_a,terms_b,den)+supports(terms_b,terms_a,num)
    if forward==reverse:return None
    if parts and not max(supports(terms_a,terms_b,num),supports(terms_b,terms_a,num)):
        raise Unclear('part_not_identified')
    if other and not (max(supports(terms_a,terms_b,num),supports(terms_b,terms_a,num))
                      and max(supports(terms_a,terms_b,den),supports(terms_b,terms_a,den))):
        raise Unclear('ratio_relation_incomplete')
    return (a,b) if forward>reverse else (b,a)

def compare_rows(q, cells, yrs, anchor, ratio):
    if len(yrs)==2 and "ratio" in q and " to " in q:
        ss=series(q,cells,yrs,anchor)
        num=unique(c for c in ss if c.year==yrs[0])
        den=unique(c for c in ss if c.year==yrs[1])
        common([num,den])
        return num.value/den.value,"ratio","","ratio_across_years"
    if len(yrs)>1:
        raise Unclear("multi_year_comparison")
    subset = [c for c in cells if not yrs or c.year == yrs[0]]
    if not subset and yrs and all(c.year is None for c in cells):
        subset = cells
    if len(subset)>2 and ratio:
        # Retain an explicitly requested column in both records, else a unique total column.
        explicit = [c for c in subset if terms(c.column) and terms(c.column) <= terms(q)
                    and "total" not in c.column.lower()]
        totals = [c for c in subset if re.search(r"\btotal\s*$",c.column,re.I)]
        if len(explicit)==2 and len({c.column for c in explicit})==1:
            subset=explicit
        elif len(totals)==2 and not explicit:
            subset=totals
        elif len(totals)==1 and len({c.row for c in subset})==1:
            if re.search(r"(?:within|next) (?:12 months|one year|1 year)",q):
                explicit = [c for c in subset if re.search(r"less than 1 year|within 1 year|first year",c.column.lower())]
            if len(explicit)==1:
                subset=[explicit[0],totals[0]]
    if len(subset) != 2 or (anchor and anchor not in subset):
        raise Unclear("ambiguous_row_comparison")
    a, b = subset
    common(subset)
    total = lambda x: bool(re.search(r"\btotal\b", (x.row if a.row!=b.row else x.column), re.I))
    directed=ratio_direction(q,a,b) if ratio else None
    if directed:
        a,b=directed
    elif ratio and total(a) != total(b):
        if total(a):
            a,b = b,a
        if not relevance(q, a) and not (a.year and a.year in yrs):
            raise Unclear("part_not_identified")
    else:
        def position(c):
            words = terms(c.row+" "+c.column) - terms(b.row+" "+b.column if c==a else a.row+" "+a.column)
            return min((m.start() for w in words for m in [re.search(r"\b"+re.escape(w)+r"s?\b",q)] if m),default=-1)
        pa, pb = position(a), position(b)
        if min(pa, pb)<0 or pa==pb:
            raise Unclear("ambiguous_row_order")
        if pa>pb:
            a,b=b,a
    if ratio:
        return a.value/b.value, "ratio", "", "ratio_of_rows"
    return a.value-b.value, "amount", a.scale, "difference_of_rows"


def compute(q, cells, anchor, declared_unit, direct):
    yrs = years(q)
    known = financial(q, cells, yrs)
    if known is not None:
        return known
    if direct:
        options = [c for c in cells if (not yrs or c.year in yrs) and relevance(q,c)]
        if anchor:
            options = [c for c in options if c == anchor]
        c = unique(options)
        return c.value, "amount", c.scale, "direct_fact"
    change = re.search(r"\b(?:change|changes|growth|grew|increase|increased|decrease|decreased|difference|return|decline|fell|rise|rose|reduction|gain|gained|drop|variation)\b",q)
    percent = re.search(r"percent|%|growth rate|rate of (?:change|increase)|return",q)
    avg = re.search(r"\baverage\b|\bmean\b",q)
    if re.search(r"weighted.average|compound|annualized|annualised|cagr|excluding|without|adjusted for|excluding|if |instead of",q):
        raise Unclear("complex_qualifier")
    if change and "difference" in q and "return" in q and len({c.row for c in cells})>1:
        raise Unclear("comparative_returns_not_supported")
    if change and re.search(r"\b(?:percent(?:age)?|part|portion) of (?:the )?(?:net )?(?:change|increase|decrease).*\bdue to\b|\breturn on (?:total )?(?:assets|equity)\b",q):
        raise Unclear("change_attribution_or_return_on_base")
    if not change and not avg and (percent or re.search(r"\b(?:ratio|fraction|portion|part|proportion|multiple)\b",q)):
        return compare_rows(q,cells,yrs,anchor,True)
    if change or avg or re.search(r"\b(?:sum|total|aggregate|combined|highest|lowest|maximum|minimum)\b", q):
        try:
            row = series(q, cells, yrs, anchor)
        except Unclear:
            if change and "difference" in q and not percent:
                return compare_rows(q,cells,yrs,anchor,False)
            if not change and not avg and re.search(r"ratio|fraction|portion|percent|%",q):
                return compare_rows(q,cells,yrs,anchor,True)
            raise
        vals = common(row)
        scale = row[0].scale
        if change:
            if avg or "per year" in q or len(yrs)>2:
                raise Unclear("complex_change")
            if not yrs and len(vals)>2 and "return" not in q:
                raise Unclear("change_interval_unclear")
            delta = vals[-1] - vals[0]
            if "basis point" in q:
                if scale!="%":
                    raise Unclear("basis_not_explicit")
                return delta*100,"scalar","","basis_point_change"
            if percent and not ("percentage point" in q or
                                (scale=="%" and "percentage change" not in q and "percent change" not in q)):
                if vals[0] <= 0:
                    raise Unclear("nonpositive_growth_base")
                return delta/vals[0], "ratio", "", "relative_change"
            if re.search("decline|decrease|reduction|drop", q) and delta < 0:
                raise Unclear("ambiguous_decrease_sign")
            return delta,"amount",scale,"absolute_change"
        if len(yrs)==1 or row[-1].year-row[0].year+1 != len(row) or (len(yrs)>2 and set(yrs)!={c.year for c in row}):
            raise Unclear("incomplete_reporting_window")
        if re.search(r"\b(?:ratio|percent|portion|fraction)\b", q) and not avg:
            return compare_rows(q,cells,yrs,anchor,True)
        if avg:
            return mean(vals),"amount",scale,"series_mean"
        if re.search(r"\b(highest|maximum|lowest|minimum)\b",q):
            fn = max if re.search(r"highest|maximum", q) else min
            return fn(vals),"amount",scale,"series_extreme"
        if len(yrs)==2 or re.search(r"\b(?:sum|combined|aggregate)\b", q):
            return sum(vals),"amount",scale,"series_total"
    if percent or re.search(r"\b(?:ratio|fraction|portion|part|proportion|multiple)\b",q):
        return compare_rows(q,cells,yrs,anchor,True)
    raise Unclear("no_supported_formula")


def displayed(z, typ, source, target):
    if typ=="ratio":
        if target not in ("","%"):
            raise Unclear("ratio_display_unknown")
        return 100*z if target=="%" else z
    if typ=="scalar":
        if target:
            raise Unclear("scalar_display_unknown")
        return z
    if target and source and target != source:
        if "%" in (target, source):
            raise Unclear("display_dimension_unknown")
        return z*SCALE[source]/SCALE[target]
    if target and not source and target=="%":
        raise Unclear("percentage_scale_unknown")
    return z


def missing_named_row(q, cited, uncited):
    """Check a requested row explicitly present elsewhere in the same packet.

    Only count an exact multiword label or a unique single-word line item with
    clear boundaries. Other evidence can identify a miscitation, never supply
    a missing operand for a recomputation.
    """
    def phrase(s):
        return " ".join(re.findall(r"[a-z0-9]+",s.lower()))
    question = " "+phrase(q)+" "
    for e in uncited:
        if "|" not in e["text"] or "\n" not in e["text"]:
            continue
        label = e["text"].splitlines()[-1].split("|")[0]
        name = phrase(re.sub(r"\(\s*\d+\s*\)$", "", label))
        content = terms(name)
        if not content or " "+name+" " not in question:
            continue
        if len(content)==1 and (len(name)<7 or name in {
            "operating","revenue","revenues","expenses","payments","interest","securities",
            "payments","obligations","liabilities","receivables","inventory","earnings","balances",
            "operating income","net income","depreciation","investments","contracts","outstanding"}):
            continue
        if not re.search(r"\b(?:change|difference|growth|increase|decrease|portion|percentage|ratio|average|percent|sum|amount|total)\b",q):
            continue
        if not any(content & terms(e["text"]) for e in cited):
            return True
    return False


def review(visible):
    diag = dict(version=VERSION)

    def result(decision, reason):
        return dict(decision=decision, reason=reason, diagnostics=diag)

    try:
        with localcontext() as context:
            context.prec = 48
            if visible.get("calculation") not in ("derived","direct"):
                raise Unclear("not_single_document")
            citations=visible["citations"]
            if not citations:
                raise Unclear("no_citation")
            evidence={e["id"]: e for e in visible["evidence"]}
            if len(evidence)!=len(visible["evidence"]):
                raise Unclear("ambiguous_citation")
            if any(i not in evidence for i in citations):
                raise Conflict("unresolved_citation")
            a=visible["assertion"]
            cells=[]
            for i in dict.fromkeys(citations):
                cells.extend(parse_table(evidence[i]) or prose_series(evidence[i]))
            diag["cited_cells"]=len(cells)
            anchor=None
            if a.get("operand"):
                extra=[c for i,e in evidence.items() if i not in citations for c in parse_table(e)]
                anchor=bind(a["operand"],cells,extra)
                diag["operand_bound"]=True
            q=" ".join(visible["question"].lower().split())
            if not anchor and missing_named_row(q,[evidence[i] for i in citations],
                                                [e for i,e in evidence.items() if i not in citations]):
                raise Conflict("cited_row_omits_named_metric")
            if not cells:
                raise Unclear("no_parseable_cells")
            target=unit(a["unit"])
            z,typ,source,formula=compute(q,cells,anchor,target,visible["calculation"]=="direct")
            diag["formula"]=formula
            amount=displayed(z,typ,source,target)
            answer=number(a["value"])
            rounded=amount.quantize(D(1).scaleb(answer.as_tuple().exponent),rounding=ROUND_HALF_UP)
            diag["recomputed"]=str(rounded)
            if rounded != answer:
                raise Conflict("calculation_conflict")
            return result("accept","citation_and_calculation_verified")
    except Conflict as exc:
        return result("reject",str(exc))
    except Unclear as exc:
        return result("unverified",str(exc))
    except (DecimalException, ZeroDivisionError, ValueError, KeyError, TypeError, AttributeError):
        return result("unverified","unrepresentable_packet")
