"""单文档财务算术变体。按题意、行名、财年绑定，不使用公司名、题号或参考解析。
只在唯一绑定后按原答精度复算，禁止依次试多种解释挑出与金标匹配的一种。
"""
from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext
import re

# 标签先消除排版造成的空格、标点和末尾附注。保留口径限定词。
_ROWS = {
    'sales': r'(?:total)?(?:net)?(?:sales|revenues?)',
    'op': r'(?:operating(?:income|profit)(?:loss)?|incomefromoperations)',
    'da': r'depreciationandamortization(?:expense)?',
    'capex': r'(?:capital(?:expenditures?|spending)|purchasesofpropertyplantandequipment(?:ppe)?)',
    'ppe': r'(?:property(?:plant)?andequipmentnet|netpropertyplantandequipment|ppenet)',
    'payable': r'(?:trade)?accountspayable',
    'stock': r'inventor(?:ies|y)(?:net)?',
    'cogs': r'costof(?:sales|goodssold|revenues?)',
    'assets': r'totalassets',
    'income': r'netincome(?:loss)?',
    'gross': r'grossprofit',
}


def _norm(label):
    flat = re.sub('[^a-z0-9]', '', label.lower())
    return re.sub(r'notes?\d+$', '', flat)


def _infer(q, cell, percent, money):
    years = [int(y) for y in re.findall(r'\bfy\s*(\d{4})\b', q)]
    if not years or re.search(r'\b(?:quarter|quarterly|q[1-4]|adjusted|median|weighted)\b', q):
        return
    y = years[0]
    span = re.search(r'\bfy\s*(\d{4})\s*(?:-|–|—|to|through)\s*fy\s*(\d{4})\b', q)
    if span:
        lo, hi = map(int, span.groups())
        if lo >= hi or hi - lo > 10 or set(years) != {lo, hi}:
            return
        dates = list(range(lo, hi + 1))
    else:
        dates = [y]
    if 'days payable outstanding' in q or re.search(r'\bdpo\b', q):
        # 只处理明确采用采购成本法的题。常见 COGS 口径不是同一公式。
        if (percent or money or span or not all(t in q for t in
              ('365', 'average accounts payable', 'cogs', 'change in inventory'))
              or set(years) != {y, y - 1}
              or not re.search(r'cogs\s*(?:\+|plus)\s*change in inventory', q)):
            return
        a, b = cell('payable', y-1), cell('payable', y)
        c, end, begin = cell('cogs', y), cell('stock', y), cell('stock', y-1)
        num = Decimal(365) * (a + b) / 2
        base = f'365 * (({a} + {b}) / 2)'
        return (num / (c + end - begin), f'{base} / ({c} + {end} - {begin})',
                num / (c + begin - end), f'{base} / ({c} + {begin} - {end})')
    if 'fixed asset turnover' in q or 'return on assets' in q:
        fixed = 'fixed asset turnover' in q
        if (money or percent or span or set(years) != {y, y - 1}
                or ('average pp&e' if fixed else 'average total assets') not in q
                or ('revenue' if fixed else 'net income') not in q):
            return
        # 只允许不带归母或分部限定的净利润。分母误用合计代替平均。
        v = cell('sales' if fixed else 'income', y)
        row = 'ppe' if fixed else 'assets'
        a, b = cell(row, y - 1), cell(row, y)
        return (v / ((a + b) / 2), f'{v} / (({a} + {b}) / 2)',
                v / (a + b), f'{v} / ({a} + {b})')

    if set(years) != {dates[0], dates[-1]}:
        return
    ebitda = 'ebitda' in q
    if ebitda and not ('unadjusted ebitda' in q and 'operating income' in q
                       and ('depreciation and amortization' in q or 'd&a' in q)):
        return
    if ebitda and re.search(r'ebitda\s+(?:less|minus)\s+capex\b', q):
        if percent or span:
            return
        op, da, cap = cell('op', y), cell('da', y), cell('capex', y)
        return (op + da - abs(cap), f'{op} + {da} - abs({cap})',
                op + da + abs(cap), f'{op} + {da} + abs({cap})')

    if not percent:
        return
    # 百分比相对变化与百分点差不能混为一谈。
    change = re.search(r'\b(?:change|growth|increase|decrease)\b', q)
    if change and (len(dates) != 2 or 'percentage points' not in q):
        return
    if span and not change:
        stated = re.search(r'\b(\d+)[ -]*years?\s+average\b', q)
        if not stated or int(stated[1]) != len(dates):
            return
    elif 'average' in q:
        return
    if re.search(r'capex as a (?:%|percentage) of revenue', q):
        kind = 'capex'
    elif 'margin' in q:
        if ebitda:
            kind = 'ebitda'
        elif 'operating income' in q or 'operating margin' in q:
            kind = 'op'
        elif 'gross profit' in q or 'gross margin' in q:
            kind = 'gross'
        else:
            return
    else:
        return
    values, terms = [], []
    for t in dates:
        if kind == 'ebitda':
            op, da = cell('op', t), cell('da', t)
            num, expr = op + da, f'({op} + {da})'
        elif kind == 'capex':
            cap = cell('capex', t)
            num, expr = abs(cap), f'abs({cap})'
        else:
            num = cell(kind, t)
            expr = str(num)
        den = cell('sales', t)
        values.append(num / den)
        terms.append(f'{expr} / {den}')
    if change:
        diff = (values[-1] - values[0]) * 100
        return (diff, f'100 * ({terms[-1]} - {terms[0]})',
                -diff, f'100 * ({terms[0]} - {terms[-1]})')
    if span:
        total = sum(values, Decimal(0)) * 100
        expr = '100 * (' + ' + '.join(terms) + ')'
        return total / len(values), f'{expr} / {len(values)}', total, expr
    if kind == 'ebitda':
        return (values[0] * 100, f'100 * {terms[0]}',
                (op - da) * 100 / den, f'100 * ({op} - {da}) / {den}')
    return values[0] * 100, f'100 * {terms[0]}', den * 100 / num, f'100 * {den} / {expr}'


def mutate(question: str, cells: list[dict], answer: str) -> dict | None:
    """缺失、冲突、解释不明确、舍入不匹配或扰动后答案相同，都跳过。"""
    inputs = []

    def cell(row, year):
        chosen = [c for c in cells if str(c['period']) == str(year)
                  and re.fullmatch(_ROWS[row], _norm(c['metric']))]
        if len(chosen) != 1:
            raise ValueError('missing or ambiguous operand')
        c = chosen[0]
        if not c['id'] or c['id'] in inputs:
            raise ValueError('indistinguishable sources')
        inputs.append(c['id'])
        value = Decimal(str(c['value']).replace(',', ''))
        if not value.is_finite():
            raise ValueError('nonfinite operand')
        return value

    try:
        with localcontext() as ctx:
            ctx.prec = 50
            ctx.rounding = ROUND_HALF_UP
            gold = answer.strip().replace(',', '')
            if not re.fullmatch(r'\$?[+-]?\d+(?:\.\d+)?%?', gold):
                return
            expected = Decimal(gold.strip('$%'))
            q = ' '.join(question.casefold().split())
            result = _infer(q, cell, gold.endswith('%'), gold.startswith('$'))
            if not result:
                return
            correct, formula, bad, wrong_formula = result
            if correct.quantize(expected) != expected:
                return
            wrong = bad.quantize(expected)
            if wrong == expected:
                return
            return {'wrong': format(wrong, 'f'), 'formula': formula,
                    'wrong_formula': wrong_formula, 'inputs': inputs}
    except (ValueError, TypeError, KeyError, AttributeError, DecimalException):
        return
