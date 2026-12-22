"""实验二训练包 TAT-QA 变体。输入限 r6_tat.candidate 通过的原题。

题级 answer_from=table 只表明证据类型。源表、数字唯一匹配、derivation、
题序以及 rel_paragraphs 都不能充当题级行号。该版本没有可替换的行引文。
本模块只构造内存中的陈述和审计信息，不读取文件或生成推理侧行标识。
"""
import re
from decimal import Decimal as D, ROUND_HALF_UP, localcontext

import r6_tat as tat

# 与实验一 s_faults.UNITS 和 r6_propagate.swapped 同向。输入折回原单位复算。
_SCALES = {"thousand": ("million", D("1000")), "million": ("billion", D("1000")),
           "billion": ("million", D("0.001"))}
_NO_CITATION = "no_explicit_question_row_annotation"


def _claim(answer, scale, positions, values, units):
    """对照与变体都列明同一组数值角色。位置、引用来源与变更原因不进入陈述。"""
    sentences = [tat.claim(answer, scale)]
    for pos, value, unit in zip(positions, values, units, strict=True):
        metric = " ".join(pos["metric"].split())
        suffix = "%" if unit == "percent" else " " + unit
        sentences.append(f"The {pos['period']} figure for {metric} is {value:f}{suffix}.")
    return " ".join(sentences)


def _choices(kind, table, rows, positions, inputs, index, operation, skips):
    """按原式输入顺序、源表坐标顺序查找。剔除重复值及其它输入占用的单元。"""
    periods, _, labels, locations, values = index
    occupied = {(p["ref"][2], p["column_index"]) for p in positions}
    for k, pos in enumerate(positions):
        i, j = pos["ref"][2], pos["column_index"]
        unit = pos["unit"]
        if kind == "Unit":
            if unit not in _SCALES or inputs[k] == 0:
                continue
            new_unit, factor = _SCALES[unit]
            # 原始单元不变，只有陈述使用的量级改变。折算后数值相等不算占用另一格。
            yield k, pos, inputs[k], new_unit, factor
            continue

        if kind == "Period":
            cells = ((i, col) for col in sorted(periods) if col != j)
        else:
            # 延续实验一：只允许同列相邻的、同口径且单位兼容的另一指标。
            cells = ((r, j) for r in (i - 1, i + 1))
        for r, col in cells:
            value = values.get((r, col))
            if value is None:
                continue
            if (r, col) in occupied:
                skips.add("operand_collision")
                continue
            if value in inputs or len(locations[value]) != 1:
                skips.add("ambiguous_alternate_value")
                continue
            if ("%" in table[r][col]) != ("%" in table[i][j]):
                continue
            if operation == "growth" and k == 1 and value <= 0:
                continue
            if kind == "Metric":
                metric = pos["metric"].strip().casefold()
                other = table[r][0].strip().casefold()
                if (unit == "percent" or not other or labels[other] != 1 or tat.YEAR.search(other)
                        or tat.OTHER_UNITS.search(other) or tat.OTHER_BASIS.search(metric + " " + other)
                        or re.findall("[a-z]+", other) == re.findall("[a-z]+", metric)):
                    continue
            substitute = dict(ref=rows[r]["ref"], column_index=col, raw_value=table[r][col],
                              metric=table[r][0], period=periods[col], unit=unit)
            yield k, substitute, value, unit, D(1)


def variants(context, q, item):
    """返回平行陈述和缺失原因。只要有非碰撞替换，就保留仅陈述型。"""
    if item["explicit_refs"] or q["rel_paragraphs"] or q["answer_from"] != "table":
        raise ValueError("unexpected_tat_citation_schema")
    rows, positions = item["rows"], item["positions"]
    if rows != tat.source_rows(context) or q["question"] != item["question"]:
        raise ValueError("tat_source_mismatch")
    table = context["table"]["table"]
    index = tat.table_index(context, rows)
    op, inputs, answer = tat.formula(q)
    quantum = D(1).scaleb(answer.as_tuple().exponent)
    units = [p["unit"] for p in positions]
    for pos, value in zip(positions, inputs, strict=True):
        r, col = pos["ref"][2], pos["column_index"]
        if (rows[r]["ref"] != pos["ref"] or table[r][col] != pos["raw_value"]
                or table[r][0] != pos["metric"] or index[0][col] != pos["period"]
                or tat.number(pos["raw_value"]) != value):
            raise ValueError("tat_position_mismatch")

    omissions = {"wrong-row citation": _NO_CITATION}
    cases = []
    base = dict(operation=op, positions=positions, original_derivation=q["derivation"],
                original_inputs=list(map(str, inputs)), formula=tat.expression(op, inputs),
                scale=q["scale"], display=str(answer), quantum=str(quantum),
                rounding="ROUND_HALF_UP", precision=50, citation_status=_NO_CITATION)

    def add(kind, mode, output, numbers, scales, changes):
        trace = dict(base, **changes, kind=kind, mode=mode, claimed_display=str(output),
                     stated_inputs=list(map(str, numbers)), stated_units=scales)
        cases.append(dict(kind=kind, mode=mode, refs=[], trace=trace,
                          claim=_claim(output, q["scale"], positions, numbers, scales)))

    with localcontext() as ctx:
        ctx.prec, ctx.rounding = 50, ROUND_HALF_UP
        if tat.recompute(op, inputs, quantum) != answer or tat.claim(answer, q["scale"]) != item["claim"]:
            raise ValueError("tat_control_mismatch")
        add("Control", "control", answer, inputs, units, {})
        for kind, reason in (("Period", "no_unique_alternate_period"),
                             ("Metric", "no_compatible_adjacent_metric"),
                             ("Unit", "no_nonzero_explicit_scale")):
            skips = set()
            selection = None
            for choice in _choices(kind, table, rows, positions, inputs, index, op, skips):
                k, substitute, value, unit, factor = choice
                changed = inputs.copy()
                changed[k] = value * factor
                result = tat.recompute(op, changed, quantum)
                # 优先同一替换可成对生成。若所有替换复算显示不变，保留原序首条陈述。
                if selection is None or result != answer:
                    selection = choice, changed, result
                if result != answer:
                    break
            if selection is None:
                omissions[kind] = next((why for why in ("ambiguous_alternate_value", "operand_collision")
                                        if why in skips), reason)
                continue
            (k, substitute, value, unit, factor), changed, result = selection
            numbers, scales = inputs.copy(), units.copy()
            numbers[k], scales[k] = value, unit
            changes = dict(operand_index=k, replaced=positions[k], substitute=substitute,
                           input_unit_factor=str(factor), changed_inputs=list(map(str, changed)),
                           wrong_formula=tat.expression(op, changed), wrong_display=str(result))
            add(kind, "statement_only", answer, numbers, scales, changes)
            if result == answer:
                omissions[kind] = "unchanged_display"
            else:
                add(kind, "propagated", result, numbers, scales, changes)
    return cases, omissions
