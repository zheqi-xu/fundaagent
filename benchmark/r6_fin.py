"""FinQA 训练题适配候选。仅在内存中评估，无历史运行入口。

沿用 R3 机械筛查和原有十进制解释器，另核对 table_ori 原格与段落原位置。
表格按发布的原顺序保留，包括可能被规范化版合并的上层表头。程序中的
常数和中间量没有原文坐标。同一坐标多次使用时，一次替换所有引用。
不择优改写正确公式，不为未定位者生成候选。候选没有显式行引文。
所有位置、程序、替代和原题号都只供本地审计，不进入推理输入。
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal as D, DecimalException, ROUND_HALF_UP, localcontext
import json
import re

from eligibility import YEAR, fix, scalar
from fin_program import ALT, calculate, program_check, table_op
from r3_screen import _SPAN, _cited_values, screen
from single_docs import code, cut, scales

_UNIT = re.compile(r"[\s($]*(?:dollars?\s+)?(?:in\s+)?(?:thousands?|millions?|billions?)\s*\)?", re.I)
_CELL = re.compile(r"\s*[$]?\s*(?P<sign>[-+(]?)\s*[$]?\s*"
                   r"(?P<num>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
                   r"\s*(?P<pct>%?)\s*(?P<end>\)?)\s*")
_EXPR = re.compile(r"(add|subtract|multiply|divide)\(([^,()]+), ([^,()]+)\)")
_EXCLUDE_METRIC = re.compile(
    r"share|\beps\b|percent|ratio|%|attributable|rate\b|segment|margin|\bper\b|"
    r"adjusted|noncontrolling|weighted|quarter|months?|average|number|units?\b|"
    r"closing|opening|as of|consolidat|parent|group|minority|continuing|non.gaap", re.I)
_MIXED = re.compile(r"\b(?:except|shares?|eps|per|ratio|hours?|units?|employees?|"
                    r"margin|rate|percent|number|headcount)\b|%", re.I)


class _Skip(ValueError):
    """定位或程序的可解释排除状态。"""


def _plain(s):
    return re.sub(r"</?(?:i|b|sup|sub|em|strong)>", "", s, flags=re.I).strip()


def _literal(arg):
    return D(arg.rstrip("%")), arg.endswith("%")


def _original_value(raw):
    # 源表的破折号可能在规范化表里变成数字 2014，绝不能充当数值。
    m = _CELL.fullmatch(fix(_plain(raw)))
    if not m or raw.count("$") > 1 or (m["sign"] == "(") != bool(m["end"]):
        return None
    value = D(m["num"].replace(",", ""))
    return (-value if m["sign"] in {"(", "-"} else value), bool(m["pct"])


def _ref(x, key, offset):
    kind, n = key.split("_")
    i = int(n)
    if kind == "table":
        return (x["filename"], "table", i + offset)
    pre = len(x["pre_text"])
    return (x["filename"], "pre", i) if i < pre else (x["filename"], "post", i-pre)


def _rows(x, offset):
    result = []
    for block in ("pre", "table", "post"):
        if block == "table":
            for i, row in enumerate(x["table_ori"]):
                if any("|" in cell for cell in row):
                    raise _Skip("original_delimiter_collision")
                nonempty = [_plain(cell) for cell in row if _plain(cell)]
                kind = "header" if i <= offset else "row"
                if len(nonempty) == 1 and _UNIT.fullmatch(nonempty[0]):
                    kind = "unit"
                result.append(dict(ref=(x["filename"], block, i), kind=kind, text="|".join(row)))
        else:
            for i, text in enumerate(x[block + "_text"]):
                kind = "unit" if _UNIT.fullmatch(_plain(text)) else "paragraph"
                result.append(dict(ref=(x["filename"], block, i), kind=kind, text=text))
    return result


def _table_position(x, offset, row, col):
    """两个版本均须为同一个有符号标量。列从 0 开始，包括行名列。"""
    src = x["table_ori"][row + offset]
    norm = x["table"][row]
    if not src or code(_plain(src[0])) != code(norm[0]):
        raise _Skip("original_row_label_mismatch")
    token = cut(norm[col])
    if not token or _original_value(src[col]) != (D(token[0]), bool(token[1])):
        raise _Skip("original_cell_unverified")
    return dict(ref=_ref(x, f"table_{row}", offset), column_index=col, raw_value=src[col])


def _text_position(x, key, start):
    # R3 在规范化串上找数字。不能把它的下标直接套回另一条原始字符串。
    ref = _ref(x, key, 0)
    line = x[ref[1] + "_text"][ref[2]]
    if line != x["qa"]["gold_inds"][key] or fix(line) != line:
        raise _Skip("original_text_offset_unverified")
    match = _SPAN.match(line, start)
    if not match:
        raise _Skip("original_text_span_unverified")
    end = start + len(match[0].rstrip())
    if (match["neg"] or "").strip() == "(":
        close = re.match(r"\s*\)", line[end:])
        if not close:
            raise _Skip("original_text_span_unverified")
        end += close.end()
    raw = line[start:end]
    if _original_value(raw) is None:
        raise _Skip("original_text_span_unverified")
    return dict(ref=ref, char_span=[start, end], raw_value=raw)


def _bindings(x, parsed, offset):
    """返回唯一位置清单和每个程序实参对应的位置，保留重复引用关系。"""
    qa = x["qa"]
    flags = []
    values = _cited_values(x, flags)
    if flags:
        raise _Skip(flags[0])
    program = qa["program"]
    if program.startswith("table_"):
        label = program.split("(", 1)[1].rsplit(", none)", 1)[0]
        found = [i for i, row in enumerate(x["table"]) if i and row and row[0] == label
                 and f"table_{i}" in qa["gold_inds"]]
        if len(found) != 1:
            raise _Skip("ambiguous_table_operand")
        coords = [(f"table_{found[0]}", i) for i in range(1, len(parsed["arguments"]) + 1)]
    else:
        coords = []
        for arg in parsed["arguments"]:
            hits = values.get(_literal(arg), ())
            if len(hits) != 1:
                raise _Skip("ambiguous_or_unbound_operand")
            coords.append(next(iter(hits)))
    positions = {}
    for (key, loc), arg in zip(coords, parsed["arguments"], strict=True):
        if (key, loc) not in values.get(_literal(arg), ()):
            raise _Skip("source_coordinate_mismatch")
        if key.startswith("table_"):
            pos = _table_position(x, offset, int(key[6:]), loc)
        else:
            pos = _text_position(x, key, loc)
        if _original_value(pos["raw_value"]) != _literal(arg):
            raise _Skip("original_operand_unverified")
        positions[key, loc] = pos
    return positions, coords


def _steps(program):
    """只接收所有步骤都参与最后结果的有向无环程序。"""
    if program.startswith("table_"):
        return []
    steps = [m.groups() for m in _EXPR.finditer(program)]
    if not steps or _render(steps) != program:
        raise _Skip("program_syntax_unverified")
    used = {len(steps)-1}
    for i in reversed(range(len(steps))):
        if i not in used:
            raise _Skip("unused_program_step")
        for arg in steps[i][1:]:
            if arg.startswith("#"):
                index = int(arg[1:])
                if not 0 <= index < i:
                    raise _Skip("invalid_program_reference")
                used.add(index)
    return steps


def _render(steps):
    return ", ".join(f"{op}({a}, {b})" for op, a, b in steps)


def _replace(steps, coords, target, new_arg):
    refs = iter(coords)
    def substitute(token):
        if token.startswith(("#", "const_")):
            return token
        return new_arg if next(refs) == target else token
    changed = [(op, substitute(a), substitute(b)) for op, a, b in steps]
    if next(refs, None) is not None:
        raise _Skip("program_argument_count_conflict")
    return _render(changed)


def _wrong_operation(steps, change):
    if not steps:
        return change["wrong_formula"]
    op, a, b = steps[-1]
    last = ("divide", b, a) if op == "divide" else (ALT[op], a, b)
    return _render([*steps[:-1], last])


def _claim(answer, value):
    # 正误使用相同模板、精度、符号和单位。只保留原答案明示的单位。
    currency = "$" if "$" in answer else ""
    suffix = "%" if "%" in answer else ""
    if not suffix and scales(answer):
        suffix = " " + scales(answer)
    magnitude = format(abs(value), "f")
    return "The answer is " + ("-" if value < 0 else "") + currency + magnitude + suffix + "."


def _compute(x, program):
    if program.startswith("table_"):
        return table_op(program, x["table"], x["qa"]["gold_inds"])[0]
    return calculate(program)[0]


def _mutation(x, parsed, correct, formula, kind, **details):
    """只在最终显示值有变时产生负例，百分制换算和舍入只发生一次。"""
    try:
        bad = _compute(x, formula)
        display = D(parsed["value"])
        wrong = (bad * parsed["scale"]).quantize(display)
    except (DecimalException, ValueError, IndexError):
        return None, None
    if not bad.is_finite() or not wrong.is_finite() or wrong == display:
        return None, None
    trace = dict(kind=kind, formula=x["qa"]["program"], wrong_formula=formula,
                 display_multiplier=parsed["scale"], rounding="ROUND_HALF_UP",
                 result=str(correct), wrong_result=str(bad), display=str(display),
                 wrong_display=str(wrong), **details)
    return _claim(x["qa"]["answer"], wrong), trace


def _axis(headers, row, col):
    """仅接收一维为单年、另一维为明确科目的表格。"""
    label, head = _plain(row[0]), _plain(headers[col])
    ry, cy = YEAR.findall(label), YEAR.findall(head)
    if len(ry) + len(cy) != 1:
        return None
    year, axis, metric = (ry[0], label, head) if ry else (cy[0], head, label)
    if not re.search("[a-z]", metric, re.I):
        return None
    return ("r" if ry else "c", year, code(YEAR.sub("", axis)), code(metric))


def _alternative_cells(x, offset, positions):
    """Period 优先，同科目同单位换年份。Metric 仅同年同单位相邻科目。

    多组上层表头缺失明确 colspan 时不猜其年份与列的关系。
    """
    table = x["table_ori"]
    if offset and (len(table[0]) != 2 or YEAR.search("|".join(table[0]))):
        return
    head = table[offset]
    needed = {_original_value(pos["raw_value"]) for pos in positions.values()}
    frequencies = Counter(_original_value(s) for row in table[offset+1:] for s in row[1:])
    cells = {}
    for i, row in enumerate(table[offset+1:], 1):
        if len(row) != len(head) or not row or not row[0].strip():
            continue
        for j in range(1, len(row)):
            axis = _axis(head, row, j)
            value = _original_value(row[j])
            if not axis or value is None:
                continue
            context = " ".join((head[0], head[j], row[0]))
            if not value[1] and (_MIXED.search(context) or len(set(re.findall(
                    r"\b(thousand|million|billion)s?\b", context.lower()))) > 1):
                continue
            unit = "%" if value[1] else scales(context)
            if not unit and "$" in row[j]:
                unit = "$"
            if not unit:
                continue
            try:
                pos = _table_position(x, offset, i, j)
            except _Skip:
                continue
            metric = row[0] if axis[0] == "c" else head[j]
            pos.update(metric=metric, period=axis[1], unit=unit)
            cells[f"table_{i}", j] = (axis, value, pos, i, j)
    counts = Counter(v[0] for v in cells.values())
    years = set(YEAR.findall(x["qa"]["question"]))
    for kind in ("Period", "Metric"):
        for target in positions:
            if target not in cells:
                continue
            axis, value, old, i, j = cells[target]
            if counts[axis] != 1 or (years and axis[1] not in years):
                continue
            for other, (alt, number, new, r, c) in cells.items():
                if (other in positions or value == number or number in needed or
                        frequencies[number] != 1 or counts[alt] != 1):
                    continue
                if axis[0] != alt[0] or axis[2] != alt[2] or old["unit"] != new["unit"]:
                    continue
                if kind == "Period":
                    if axis[1] == alt[1] or axis[3] != alt[3] or (i != r if axis[0] == "c" else j != c):
                        continue
                else:
                    if (axis[1] != alt[1] or axis[3] == alt[3] or old["unit"] == "%" or
                            (j != c or abs(i-r) != 1 if axis[0] == "c" else i != r or abs(j-c) != 1)
                            or _EXCLUDE_METRIC.search(old["metric"] + " " + new["metric"])):
                        continue
                new_arg = format(number[0], "f") + ("%" if number[1] else "")
                yield target, kind, old, new, new_arg


def _adapt(x):
    qa = x["qa"]
    offset = len(x["table_ori"]) - len(x["table"])
    if offset not in (0, 1) or [len(r) for r in x["table"]] != [len(r) for r in x["table_ori"][offset:]]:
        raise _Skip("original_table_shape_unverified")
    rows = _rows(x, offset)
    parsed = program_check(qa, x["table"])
    if parsed["issue"]:
        raise _Skip(parsed["issue"])
    if "%" in qa["answer"] and D(parsed["value"]) == 0:
        raise _Skip("zero_display_scale_unresolved")
    positions, coords = _bindings(x, parsed, offset)
    steps = _steps(qa["program"])
    correct = _compute(x, qa["program"])
    if not positions or (correct * parsed["scale"]).quantize(D(parsed["value"])) != D(parsed["value"]):
        raise _Skip("original_replay_conflict")
    result = dict(question=qa["question"], claim=_claim(qa["answer"], D(parsed["value"])),
                  rows=rows, explicit_refs=[], positions=list(positions.values()),
                  wrong_claim=None, kind=None, trace=None, arithmetic_claim=None, arithmetic_trace=None)
    if parsed["arithmetic"]:
        formula = _wrong_operation(steps, parsed["arithmetic"])
        claim, trace = _mutation(x, parsed, correct, formula, "Arithmetic")
        if claim and D(trace["wrong_display"]) == D(parsed["arithmetic"]["wrong"]):
            result.update(arithmetic_claim=claim, arithmetic_trace=trace)
    if steps:
        for target, kind, old, new, replacement in _alternative_cells(x, offset, positions):
            formula = _replace(steps, coords, target, replacement)
            claim, trace = _mutation(x, parsed, correct, formula, kind,
                                     replaced=old, substitute=new,
                                     argument_indexes=[i for i, key in enumerate(coords) if key == target])
            if claim and claim != result["arithmetic_claim"]:
                result.update(wrong_claim=claim, kind=kind, trace=trace)
                break
    return result


def adapt(x):
    """单题机械适配，拒绝时保留首要原因，无法定位不伪装成无需操作数。"""
    with localcontext() as ctx:
        ctx.prec, ctx.rounding = 50, ROUND_HALF_UP
        audit = screen(x)
        flags = set(audit["flags"])
        replayed = not (flags & {"non_numeric_execution", "missing_source", "missing_formula",
                                "operation_not_replayed", "undefined_or_nonfinite", "execution_conflict"})
        record = dict(id=x["id"], reason=audit["primary"] or "eligible",
                      strict=audit["include"], numeric=scalar(x["qa"]["answer"]) is not None,
                      numeric_execution="non_numeric_execution" not in flags, replayed=replayed,
                      item=None)
        if audit["include"]:
            try:
                record["item"] = _adapt(x)
            except _Skip as exc:
                record["reason"] = str(exc)
        return record
