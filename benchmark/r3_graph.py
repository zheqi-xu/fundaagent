"""赛道 X 的离线核验规则。只接受分发给各方法的可见输入。

基础层看两项数值，不检查出处与跨文档一致性。图层逐一连接引文、事实、
报告、期间和科目，重建单季流量；采用常用财务恒等式组合已重建的流量。
不会从外部补证或认证原件。本模块既不依赖数据生成器也不需要参考程序。
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext
import re

_NUM = r'[+\-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'
_MONEY = r'(?:USD|CNY|RMB|US\$|\$|¥|￥)'
_SCALE = {'thousand': 1000, 'million': 10**6, 'billion': 10**9, 'bn': 10**9}
_TOKENS = re.compile(
    rf'(?P<unit>{_MONEY})\s*(?P<value>{_NUM})(?![\d.]\d)\s*(?P<scale>thousand|million|billion|bn)?'
    rf'|(?<![\w.])(?P<amount>{_NUM})\s*(?P<size>thousand|million|billion|bn)?\s*'
    r'(?P<suffix>%|percent(?:age)?\b|USD\b|CNY\b|RMB\b)', re.I)

_ALIAS = {
    'sales': 'revenue', 'netsales': 'revenue', 'revenues': 'revenue',
    'revenuefromcontractwithcustomerexcludingassessedtax': 'revenue',
    'netincomeloss': 'netincome', 'netprofit': 'netincome',
    'netcashprovidedbyusedinoperatingactivities': 'operatingcashflow',
    'netcashfromoperatingactivities': 'operatingcashflow',
    'operatingprofit': 'operatingincome',
    'netprofitmargin': 'netmargin', 'netincomemargin': 'netmargin',
    'grossprofitmargin': 'grossmargin', 'operatingprofitmargin': 'operatingmargin',
}
# 以单季同口径的加总型流量为节点。先分别重建每个科目，后计算比率。
_MARGIN = {
    'grossmargin': 'grossprofit', 'operatingmargin': 'operatingincome',
    'netmargin': 'netincome', 'ebitdamargin': 'ebitda',
    'operatingcashflowmargin': 'operatingcashflow',
}
_LENGTH = {'Q1': 1, 'H1': 2, '9M': 3, 'FY': 4}
_ERRORS = (DecimalException, TypeError, AttributeError, KeyError, ValueError, OverflowError)


def _key(name):
    key = re.sub('[^a-z0-9]', '', name.casefold())
    return _ALIAS.get(key, key)


def _unit(token):
    key = token.upper()
    if key in ('RMB', '¥', '￥'):
        return 'CNY'
    if key in ('US$', '$'):
        return 'USD'
    if key in ('%', 'PERCENT', 'PERCENTAGE', 'PCT'):
        return '%'
    return key


def _number(token):
    number = Decimal(str(token).strip().replace(',', '').replace('−', '-').rstrip('%'))
    if not number.is_finite():
        raise ValueError('nonfinite_quantity')
    return number


def _result(decision, reason):
    return dict(decision=decision, reason=reason)


def _reject(reason):
    return _result('reject', reason)


def _unknown(reason):
    return _result('unverified', reason)


def _claim(v):
    """锚定原句中的金额或比率，不能只相信结构化断言。多金额句不猜指代。"""
    a = v['assertion']
    matches = list(_TOKENS.finditer(v['claim']))
    if len(matches) != 1:
        return _unknown('amount_missing_or_ambiguous')
    found = matches[0]
    if _unit(found['unit'] or found['suffix']) != _unit(a['unit']):
        return _reject('claim_unit_conflict')
    mult = _SCALE.get((found['scale'] or found['size'] or '').lower(), 1)
    value = _number(found['value'] or found['amount']) * mult
    if value != _number(a['value']):
        return _reject('claim_value_conflict')
    target = _declared_period(a)
    fiscal_years = {int(t) for t in re.findall(r'\bFY\s*(\d{4})\b', v['claim'], re.I)}
    quarters = {int(t) for t in re.findall(r'\bQ([1-4])\b', v['claim'], re.I)}
    if (fiscal_years and target[0] not in fiscal_years) or (quarters and target[1] not in quarters):
        return _reject('claim_period_conflict')
    return None


def _check_total(a, result):
    if result.quantize(_number(a['value'])) != _number(a['value']):
        return _reject('arithmetic_mismatch')
    return _result('accept', 'recomputed')


def adapted_x(visible):
    """普通差分，只按截止日选定减法方向。两个数均可用时才复算。"""
    try:
        with localcontext() as ctx:
            ctx.prec, ctx.rounding = 50, ROUND_HALF_UP
            a = visible['assertion']
            facts = list(visible['facts'].values())
            if len(facts) < 2:
                return _unknown('insufficient_inputs')
            if len(facts) != 2 or _unit(a['unit']) not in ('USD', 'CNY'):
                return _unknown('unsupported_calculation')
            issue = _claim(visible)
            if issue:
                return issue
            earlier, later = sorted(facts, key=lambda f: date.fromisoformat(f['end']))
            return _check_total(a, _number(later['value']) - _number(earlier['value']))
    except _ERRORS:
        return _unknown('unparseable_input')


def _declared_period(a):
    fy = re.search(r'\b(?:FY\s*)?(\d{4})\b', a['period'], re.I)
    quarter = re.search(r'\bQ([1-4])\b', a['period'], re.I)
    if not fy or not quarter:
        raise ValueError('missing_target')
    return int(fy[1]), int(quarter[1])


def _document(f, text):
    """检查出处形式、事实值与所给摘录的绑定，不以整个生成模板相等代替核对。"""
    if not re.fullmatch(r'[a-f0-9]{64}', f['source_sha256']):
        return False
    if not all(str(f[k]) in text for k in ('locator', 'document', 'start', 'end', 'company')):
        return False
    if not any(_unit(m['unit'] or m['suffix']) == _unit(f['unit'])
               and _number(m['value'] or m['amount']) == _number(f['value'])
               for m in _TOKENS.finditer(text)):
        return False
    if f['market'] == 'US':
        doc, cik = f['document'], int(f['cik'])
        return (re.fullmatch(r'\d{10}-\d{2}-\d{6}', doc)
                and f['unit'] == 'USD'
                and f['url'] == f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json'
                and f['filing_url'] == f"https://www.sec.gov/Archives/edgar/data/{cik}/{doc.replace('-', '')}/{doc}-index.html"
                and re.fullmatch(r'/facts/us-gaap/' + re.escape(f['metric']) + r'/units/USD/\d+', f['locator']))
    if f['market'] == 'CN':
        header = re.sub(r'\s+', '', f['header'])
        amount = re.search(r'(?<!\d)[−\-]?\s*(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}(?!\d)', f['row'])
        return (f['document'] == f['url'] and f['url'].startswith('https://static.cninfo.com.cn/')
                and f['unit'] == 'CNY' and re.fullmatch(r'p\d+:L\d+-\d+', f['locator'])
                and re.fullmatch(r'p\d+:L\d+', f['header_locator'])
                and f['header'] in text and f['row'] in text
                and ('合并' in header if f['scope'] == 'consolidated' else '母公司' in header)
                and amount and _number(re.sub(r'\s+', '', amount[0])) == _number(f['value']))
    return False


def _period(f, year, length):
    if int(f['fy']) != year or _LENGTH.get(f['duration']) != length:
        return False
    start, end = date.fromisoformat(f['start']), date.fromisoformat(f['end'])
    if f['market'] == 'CN':
        last_day = 30 if length in (2, 3) else 31
        return (start == date(year, 1, 1) and end == date(year, length * 3, last_day)
                and f['form'] == ('M9' if length == 3 else f['duration']))
    # 美股财年可能跨自然年，允许 52/53 周财年。
    size = (end - start).days + 1
    return (f['form'] == ('10-K' if length == 4 else '10-Q')
            and 0 <= (date.fromisoformat(f['filed']) - end).days <= 150
            and 80 * length <= size <= 100 * length)


def _linked(v):
    a = v['assertion']
    year, quarter = _declared_period(a)
    if quarter == 1:
        return _unknown('not_a_cumulative_difference')
    metric = _key(a['metric'])
    ratio = metric in _MARGIN
    require = {_MARGIN[metric], 'revenue'} if ratio else {metric}
    refs = v['citations']
    facts = v['facts']
    evidence = {entry['id']: entry['text'] for entry in v['evidence']}
    needed = 2 * len(require)
    if min(len(set(refs)), len(facts), len(evidence)) < needed:
        return _reject('insufficient_inputs')
    if len(set(refs)) != len(refs) or set(refs) != set(facts) or set(refs) != set(evidence):
        return _reject('source_binding')
    if len(refs) != needed or len(evidence) != len(v['evidence']):
        return _unknown('ambiguous_extra_inputs')
    issue = _claim(v)
    if issue:
        return issue
    graph = defaultdict(list)
    basis = set()
    for k in refs:
        f = facts[k]
        if f['company'] != a['company']:
            return _reject('issuer_mismatch')
        if f['scope'] != a['scope']:
            return _reject('scope_mismatch')
        if not _document(f, evidence[k]):
            return _reject('source_binding')
        if not ratio and _unit(f['unit']) != _unit(a['unit']):
            return _reject('unit_mismatch')
        basis.add((f['market'], f.get('cik'), f['unit']))
        graph[_key(f['metric'])].append(f)
    if len(basis) != 1:
        return _reject('incompatible_reporting_basis')
    if set(graph) != require:
        return _unknown('unsupported_metric') if not ratio and _unit(a['unit']) == '%' else _reject('metric_mismatch')
    values, documents = {}, set()
    for name, pair in graph.items():
        if len(pair) != 2:
            return _reject('insufficient_inputs')
        early, late = sorted(pair, key=lambda f: date.fromisoformat(f['end']))
        if early['metric'] != late['metric']:
            return _reject('metric_mismatch')
        if early['document'] == late['document']:
            return _reject('same_document')
        gap = (date.fromisoformat(late['end']) - date.fromisoformat(early['end'])).days
        if not (early['start'] == late['start'] and 80 <= gap <= 100
                and _period(early, year, quarter-1) and _period(late, year, quarter)):
            return _reject('period_mismatch')
        documents.add((early['document'], late['document'], early['start'], early['end'], late['end']))
        values[name] = _number(late['value']) - _number(early['value'])
    if len(documents) != 1:
        return _reject('inconsistent_filings')
    if ratio:
        if not values['revenue']:
            return _unknown('undefined_denominator')
        if _unit(a['unit']) != '%':
            return _unknown('unsupported_ratio_unit')
        return _check_total(a, 100 * values[_MARGIN[metric]] / values['revenue'])
    return _check_total(a, values[metric])


def graph(visible, adapted_decision):
    """保留基础层的明确反证。其余输入通过引用关系和跨表期间判断。"""
    try:
        action = (adapted_decision['decision'] if isinstance(adapted_decision, dict)
                  else adapted_decision)
        if action == 'reject':
            return _reject(adapted_decision.get('reason', 'adapted_reject')
                           if isinstance(adapted_decision, dict) else 'adapted_reject')
        if action not in ('accept', 'unverified'):
            return _unknown('invalid_upstream_decision')
        with localcontext() as ctx:
            ctx.prec, ctx.rounding = 50, ROUND_HALF_UP
            return _linked(visible)
    except _ERRORS:
        return _unknown('unparseable_input')
