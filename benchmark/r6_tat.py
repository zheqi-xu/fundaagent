"""实验二 TAT-QA 训练包的保守适配候选。只读、只在内存中计算。

不推断文本和表文混合证据。不解析比较、计数、复合表头或跨指标算式。
表头依原结构识别。只处理能唯一绑定到同一指标、显式期间和单位的值。
同一原值在多处出现时拒绝，不根据金标猜测位置。机械筛查不能替代语义复核。
生成的结论没有提交引文，调用 inference 时必须使用 explicit_refs=[]。
positions 和 trace 都只供审计。B1 划分、匿名化和正式输出由上层负责。
"""
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
LIT = rf"(?:-?[$£€]?{NUMBER}%?|\(-[$£€]?{NUMBER}%?\))"
SCALE = re.compile(
    r"(?P<thousand>\bthousands?\b|['’]000\b|[$£€]000\b)"
    r"|(?P<million>\bmillions?\b|(?:[$€£]|USD|EUR|GBP|RMB)\s*m\b)"
    r"|(?P<billion>\bbillions?\b)|(?P<percent>%|\bpercent\b)", re.I)
# 这些标签可能切换到股份数、每股额或不同计量单位。不能直接沿用表级金额单位。
OTHER_UNITS = re.compile(
    r"\b(?:per|shares?|EPS|units?|employees?|headcount|volume|ratio|years?|"
    r"months?|days?|number|count|tonnes?|attributable|rate|margin|percentage)\b|%", re.I)
OTHER_BASIS = re.compile(
    r"\b(?:opening|closing|beginning|end|start|at\s+\d+|as of|consolidated|parent|"
    r"subsidiar\w*|group|minority|continuing|discontinued|segment|scope|adjusted|GAAP)\b", re.I)


class Ineligible(ValueError):
    """记录首个未通过的机械筛查步骤。"""


def require(condition, reason):
    if not condition:
        raise Ineligible(reason)


def number(text):
    """仅完整单元格。括号为负号，百分数按显示数值解析。"""
    if re.search(r"\d\s+\d", text):
        return None
    x = re.sub(r"\s+", "", text.strip().replace("−", "-"))
    m = re.fullmatch(rf"([$€£]?)(\()?([-+]?)([$€£]?)({NUMBER})(%?)(\)?)(%?)", x)
    if not m:
        return None
    pre, left, sign, inner, n, pct, right, tail = m.groups()
    if (bool(left) != bool(right) or (left and sign) or (pre and inner) or (pct and tail)
            or ((pre or inner) and (pct or tail))):
        return None
    v = D(n.replace(",", ""))
    return -v if left or sign == "-" else v


def scales(text):
    return {m.lastgroup for m in SCALE.finditer(text)}


def period(text):
    """仅单年列，不从表组空列、比较列或财年范围外推。"""
    years = YEAR.findall(text)
    if len(years) != 1:
        return None
    t = SCALE.sub("", YEAR.sub("", text)).strip()
    t = re.sub(r"\b(?:year|ended|fiscal|fy|as|at|of|(?:jan|feb|mar|apr|may|jun|jul|"
               r"aug|sep|oct|nov|dec)[a-z]*|[0-3]?\d)\b", "", t, flags=re.I)
    if re.fullmatch(r"[ ,.$€£()]*", t):
        return years[0]
    return None


def source_rows(context):
    """只使用原始表格与段落。原文件无跨块阅读顺序，约定先表后文。"""
    table = context["table"]["table"]
    doc = ("tat", context["table"]["uid"])
    rows = []
    body = False
    for i, cells in enumerate(table):
        require(all("|" not in value for value in cells), "delimiter_collision")
        # 空列和原有空白均保留。首个非年份、非单位数值之前属于表头区。
        if any(number(x) is not None and not period(x) and not scales(x) - {"percent"}
               for x in cells[1:]):
            body = True
        unit = all(not x.strip() or scales(x) for x in cells) and any(scales(x) for x in cells)
        kind = "row" if body else "unit" if unit and not YEAR.search(" ".join(cells)) else "header"
        rows.append(dict(ref=(doc, "table", i), kind=kind, text="|".join(cells)))
    for i, paragraph in enumerate(context["paragraphs"]):
        rows.append(dict(ref=(doc, "paragraphs", i), kind="paragraph", text=paragraph["text"]))
    return rows


def table_index(context, rows):
    table = context["table"]["table"]
    start = next((i for i, row in enumerate(rows) if row["kind"] == "row"), len(table))
    heads = table[:start]
    require(0 < start < len(table), "header_unresolved")
    periods = {}
    for row in heads:
        found = {j: period(a) for j, a in enumerate(row) if j and period(a)}
        if found:
            require(not periods and len(set(found.values())) == len(found), "ambiguous_period")
            periods = found
        elif sum(bool(x.strip()) for x in row[1:]) > 1:
            # 不传播跨列分组表头。
            require(all(not x.strip() or scales(x) for x in row[1:]), "column_groups")
    require(periods, "period_unresolved")
    units = scales(" ".join(a for row in heads for a in row))
    require(len(units) <= 1, "mixed_units")
    currencies = set(re.findall(r"[$£€]", " ".join(x for row in table for x in row)))
    require(len(currencies) <= 1, "mixed_currency")
    locations = defaultdict(list)
    values = {}
    labels = Counter(row[0].strip().casefold() for row in table[start:])
    for i, row in enumerate(table[start:], start):
        for j, cell in enumerate(row[1:], 1):
            value = number(cell)
            if value is not None:
                locations[value].append((i, j))
                values[i, j] = value
    return periods, units, labels, locations, values


def formula(q):
    """固定语法，只允许原始单元值和显式平均项数，百分比变化分母须对应基期。"""
    derivation = q["derivation"]
    if q["answer_type"] == "span":
        require(not derivation.strip() and isinstance(q["answer"], list) and len(q["answer"]) == 1,
                "not_direct")
        v = number(q["answer"][0])
        require(v is not None, "non_numeric")
        return "direct", [v], v
    answer = number(str(q["answer"]))
    require(answer is not None, "non_numeric")
    require(not re.search(r"\d\s+\d", derivation), "unsupported_derivation")
    expr = re.sub(r"\s+", "", derivation.replace("−", "-"))
    question = q["question"].casefold()

    def literal(x):
        if x.startswith("(") and x.endswith(")"):
            x = x[1:-1]
        return number(x)

    if m := re.fullmatch(rf"\(({LIT})-({LIT})\)/({LIT})", expr):
        a, b, c = map(literal, m.groups())
        require(b == c and b > 0, "invalid_base")
        require("percent" in question or "%" in question or "growth" in question, "operation_unclear")
        return "growth", [a, b], answer
    if m := re.fullmatch(rf"({LIT})-({LIT})", expr):
        require(re.search(r"chang|differ|increas|decreas|reduc|declin|growth|movement", question),
                "operation_unclear")
        return "difference", list(map(literal, m.groups())), answer
    added = rf"{LIT}(?:\+{LIT})+"
    if m := re.fullmatch(rf"\(({added})\)/(\d+)", expr):
        operands = list(map(literal, m[1].split("+")))
        require(len(operands) == int(m[2]), "invalid_divisor")
        require("average" in question or "mean" in question, "operation_unclear")
        return "average", operands, answer
    if re.fullmatch(added, expr):
        require(re.search(r"total|sum|combined|aggregate", question), "operation_unclear")
        return "sum", list(map(literal, expr.split("+"))), answer
    raise Ineligible("unsupported_derivation")


def recompute(op, operands, quantum):
    total = sum(operands)
    if op == "growth":
        require(operands[1] != 0, "invalid_base")
        result = (operands[0] - operands[1]) * 100 / operands[1]
    elif op == "difference":
        result = operands[0] - operands[1]
    elif op == "average":
        result = total / len(operands)
    elif op in ("sum", "direct"):
        result = total
    else:
        raise Ineligible("unsupported_derivation")
    return result.quantize(quantum, rounding=ROUND_HALF_UP)


def claim(value, scale):
    suffix = "%" if scale == "percent" else " " + scale
    return f"The answer is {format(value.copy_abs() if not value else value, 'f')}{suffix}."


def expression(op, operands):
    """审计侧的标准化算式。增长率写全分母，重复使用同一基期位置。"""
    values = [f"({v})" for v in operands]
    if op == "growth":
        return f"({values[0]} - {values[1]}) * 100 / {values[1]}"
    if op == "difference":
        return " - ".join(values)
    total = " + ".join(values)
    return f"({total}) / {len(values)}" if op == "average" else total


def candidate(q, context, rows):
    require(q["answer_type"] in ("span", "arithmetic"), "unsupported_answer_type")
    require(not q["req_comparison"], "comparison")
    require(q["answer_from"] == "table" and not q["rel_paragraphs"], "not_table_only")
    op, operands, answer = formula(q)
    require(None not in operands and len(set(operands)) == len(operands), "ambiguous_operands")
    quantum = D(1).scaleb(answer.as_tuple().exponent)
    require(recompute(op, operands, quantum) == answer, "replay_mismatch")
    periods, units, labels, locations, values = table_index(context, rows)
    table = context["table"]["table"]
    require(all(locations[n] for n in operands), "unbound_operands")
    require(all(len(locations[n]) == 1 for n in operands), "ambiguous_operands")
    cells = [locations[n][0] for n in operands]
    i = cells[0][0]
    require(all(r == i and j in periods for r, j in cells), "not_one_dated_metric")
    years = [periods[j] for _, j in cells]
    requested = set(YEAR.findall(q["question"]))
    require(requested == set(years) or (not requested and op in ("average", "sum")
                                        and set(years) == set(periods.values())), "question_period")
    if op in ("growth", "difference"):
        require(years[0] > years[1], "period_direction")
        direction = re.search(r"\bfrom\b[^0-9]*?(?:\d{1,2}[, ]+)?((?:19|20)\d{2})\b.*?"
                              r"\bto\b.*?((?:19|20)\d{2})", q["question"], re.I)
        if direction:
            require(list(direction.groups()) == years[::-1], "period_direction")
    metric = table[i][0].strip().casefold()
    require(metric and labels[metric] == 1 and not YEAR.search(metric), "ambiguous_metric")
    words = re.findall("[a-z]+", metric)
    label = " ".join(words)
    question_words = " ".join(re.findall("[a-z]+", q["question"].casefold()))
    require(label and f" {label} " in f" {question_words} ", "metric_not_explicit")
    require(label not in {"total", "other", "net", "subtotal"}, "ambiguous_metric")
    if op == "direct":
        require(not re.search(r"\b(?:increase|decrease|change|difference|average|growth|ratio)\b",
                              question_words.replace(label, "")), "operation_unclear")
    if all("%" in table[r][j] for r, j in cells):
        units = {"percent"}
    require(len(units) == 1, "unit_unresolved")
    unit = next(iter(units))
    require(unit == "percent" or (not OTHER_UNITS.search(metric)
                                  and all("%" not in table[r][j] for r, j in cells)), "metric_unit")
    require(op not in ("growth", "difference") or unit != "percent", "rate_change_ambiguous")
    require(unit == "percent" or "%" not in q["derivation"], "metric_unit")
    require(op != "difference" or not re.search(r"percent|%", q["question"], re.I), "metric_unit")
    require(q["scale"] == ("percent" if op == "growth" else unit), "scale_mismatch")

    def position(r, j):
        return dict(ref=rows[r]["ref"], column_index=j, raw_value=table[r][j],
                    metric=table[r][0], period=periods[j], unit=unit)

    positions = [position(*c) for c in cells]
    item = dict(question=q["question"], claim=claim(answer, q["scale"]), rows=rows,
                explicit_refs=[], positions=positions, kind=None, wrong_claim=None, trace=None,
                arithmetic_claim=None, arithmetic_trace=None)
    # 固定按输入和列序遍历。不能拿所需的另一列充当干扰项。
    for k, (_, j) in enumerate(cells):
        alternatives = [("Period", i, col) for col in periods if (i, col) not in cells]
        alternatives.extend(("Metric", r, j) for r in (i - 1, i + 1))
        for kind, r, col in alternatives:
            value = values.get((r, col))
            if value is None or value in operands or len(locations[value]) != 1:
                continue
            other = table[r][0].strip().casefold()
            if kind == "Metric" and (not other or labels[other] != 1 or OTHER_UNITS.search(other)
                                     or unit == "percent" or YEAR.search(other)
                                     or OTHER_BASIS.search(metric + " " + other)
                                     or re.findall("[a-z]+", other) == words):
                continue
            if ("%" in table[r][col]) != ("%" in table[i][j]):
                continue
            if op == "growth" and k == 1 and value <= 0:
                continue
            altered = operands.copy()
            altered[k] = value
            wrong = recompute(op, altered, quantum)
            if wrong == answer:
                continue
            trace = dict(kind=kind, operation=op, original_derivation=q["derivation"], operand_index=k,
                         replaced=positions[k], substitute=position(r, col),
                         formula=expression(op, operands), wrong_formula=expression(op, altered),
                         original_inputs=list(map(str, operands)), changed_inputs=list(map(str, altered)),
                         display=str(answer), wrong_display=str(wrong), scale=q["scale"],
                         rounding="ROUND_HALF_UP", quantum=str(quantum))
            item.update(kind=kind, wrong_claim=claim(wrong, q["scale"]), trace=trace)
            return item
    return item
