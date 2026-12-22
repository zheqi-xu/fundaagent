"""修订 17 的合并、原主样本和扩展三组配对分析。只接受内存数据。
三项假设、区间、技术失败和判定沿用修订 16。仅变更适用分区及重复输入计数。
"""
from collections import Counter
from dev_metrics import _samples, _metric
from r4_metrics import _row
from r16_primary import SCOPE, SEED, DRAWS, METHODS, RATES, STATES, check, pooled, classify, joint

COHORTS = ('combined', 'primary', 'extension')


def _index(scope, roster, predictions):
    """计划表须已按题号和输入合并同题路径。跨题复用只减少调用和 token，不减少评分关联。"""
    cases, packets, questions, bases = {}, {}, {}, {}
    seen, controls, errors = set(), set(), set()
    for x in roster:
        check(all(x[k] == v for k, v in scope.items()), '分区或输入档位错误')
        check(x['kind'] in ('Period', 'Metric', 'Control') and
              x['supported'] is (x['kind'] == 'Control'), '错误类型或对照标记不符')
        check(all(isinstance(x[k], str) and x[k].strip()
                  for k in ('id', 'question_id', 'company', 'base_id', 'input_sha256')),
              '缺样本、原题、公司、题目证据包或输入指纹')
        u, q, co, h = x['id'], x['question_id'], x['company'], x['input_sha256']
        key = co, x['base_id']
        check(u not in cases and (q, h) not in seen, '题内输入或编号重复')
        check(questions.setdefault(q, co) == co and bases.setdefault(key, q) == q,
              '题号、公司或证据包错位')
        seen.add((q, h))
        if h in packets:
            original = cases[packets[h]]
            check(original['company'] == co and original['supported'] is x['supported'],
                  '跨题同输入的公司或标签不一致')
        else:
            packets[h] = u
        if x['supported']:
            check(key not in controls, '同一证据包的正确对照重复')
            controls.add(key)
        else:
            errors.add(key)
        cases[u] = x
    check(controls == errors, '未配对的错误或孤立对照，须报告并暂停')
    tab = {m: {} for m in METHODS}
    shared = {}
    for x in predictions:
        m, u = x['method'], x['id']
        check(m in tab and u in cases and u not in tab[m], '未知或重复的判定')
        check(all(x[k] == cases[u][k] for k in
                  (*scope, 'question_id', 'base_id', 'company', 'kind', 'supported', 'input_sha256')),
              '判定与计划错位')
        row = _row(x)
        check(row['decision'] == 'failed' or x['decision'] in STATES, '必须使用三态或技术失败')
        if m == 'M4':
            check(x.get('tokens') is None or (type(x['tokens']) is int and x['tokens'] >= 0),
                  'token 必须为非负整数')
        # 同一判定可有多个题号关联，保留每个关联，禁止复用中修改判定、用量或费用。
        sig = (row['decision'], row['failure'], row['tokens'], x.get('cost'), x.get('usd'))
        check(shared.setdefault((m, x['input_sha256']), sig) == sig, '复用输入的判定或费用不一致')
        tab[m][u] = row
    check(all(block.keys() == cases.keys() for block in tab.values()), '每个编号都要有判定或显式失败')
    for u in cases:
        first, full, last = (tab[m][u] for m in ('M5-adapted', 'M4', 'M7'))
        used = first['decision'] == 'unverified'
        check(last['decision'] == (full if used else first)['decision'] and
              last['tokens'] == (full['tokens'] if used else 0), 'M7 分流或用量错误')
    return cases, tab, list(packets.values()), len(questions)


def _tokens(cases, tab, unique, companies, draws):
    """正确对照与错误合并后的独立可见输入计费。按公司同步重抽，不随题号重复加权。"""
    costs, routed = [], []
    for u in unique:
        co = cases[u]['company']
        x, y = tab['M7'][u]['tokens'], tab['M4'][u]['tokens']
        if x is not None and y is not None:
            costs.append((co, int(x), int(y)))
        routed.append((co, tab['M5-adapted'][u]['decision'] == 'unverified'))
    missing = len(unique) - len(costs)
    complete = not missing and bool(costs)
    delta = [(g, x-y, 1) for g, x, y in costs] if complete else []
    relative = [(g, y-x, y) for g, x, y in costs] if complete else []
    m7 = sum(x for g, x, y in costs)
    m4 = sum(y for g, x, y in costs)
    return dict(known_pairs=len(costs), missing_pairs=missing,
                M7=m7 if complete else None, M4=m4 if complete else None,
                total_M7_minus_M4=pooled(delta, companies, draws, 'total')[0],
                per_input_M7_minus_M4=pooled(delta, companies, draws)[0],
                saved_fraction=pooled(relative, companies, draws)[0],
                routed=_metric(routed, companies, draws),
                decision=('SUPPORTED' if m7 < m4 else 'NOT_SUPPORTED') if complete else 'NOT_ESTIMABLE')


def assess(cohort, roster, predictions):
    """每个分区独立调用。inputs 为题号×输入评价关联数，unique_inputs 为独立输入数。"""
    check(cohort in COHORTS, '未登记的样本分区')
    scope = dict(SCOPE, cohort=cohort)
    cases, tab, unique, questions = _index(scope, roster, predictions)
    companies = sorted({r['company'] for r in cases.values()})
    draws = _samples(companies, SEED, DRAWS)
    sets = {rate: [u for u, x in cases.items() if x['supported'] == (rate == 'control_acceptance')]
            for rate in RATES}

    def val(m, u):
        return int(tab[m][u]['decision'] == 'accept')

    endpoints = {}
    for m, rows in tab.items():
        endpoints[m] = {}
        for rate, ids in sets.items():
            fails = Counter(rows[u]['failure'] for u in ids if rows[u]['decision'] == 'failed')
            pairs = [(cases[u]['company'], val(m, u)) for u in ids] if len(ids) > sum(fails.values()) else []
            endpoints[m][rate] = dict(_metric(pairs, companies, draws), denominator=len(ids),
                                      technical_failures=dict(fails), incomplete=bool(fails))

    def contrast(test, key, a, b):
        x, y = (endpoints[m][key] for m in (a, b))
        complete = not (x['incomplete'] or y['incomplete'])
        values = [(cases[u]['company'], val(a, u) - val(b, u), 1) for u in sets[key]] if complete else []
        result, ci = pooled(values, companies, draws)
        verdict = classify(test, *ci, both_zero=(x['estimate'] == y['estimate'] == 0))
        return dict(left=a, right=b, rate=key, units='fraction', denominator=len(sets[key]),
                    incomplete=not complete, decision=verdict, **result)

    h1 = {m: contrast('H1', RATES[0], 'M5-adapted', m) for m in ('M3', 'M4')}
    h2 = {m: contrast('H2', RATES[1], m, 'M5-adapted') for m in ('M3', 'M4')}
    h3 = dict(tokens=_tokens(cases, tab, unique, companies, draws),
              control=contrast('H3_control', RATES[1], 'M7', 'M4'),
              error=contrast('H3_error', RATES[0], 'M7', 'M4'))
    return dict(scope=scope, companies=len(companies), inputs=len(cases), unique_inputs=len(unique),
                questions=questions, seed=SEED, draws=DRAWS, confidence=.95,
                counts=dict(Counter(r['kind'] for r in cases.values())), endpoints=endpoints,
                hypotheses={k: dict(components=parts, decision=joint([p['decision'] for p in parts.values()]))
                            for k, parts in [('H1', h1), ('H2', h2), ('H3', h3)]})


def selftest():
    """仅内存构造。参照 R16 完整输出，包含空集、缺失、双零与不等公司内题量。"""
    from copy import deepcopy
    from r16_primary import assess as original
    from r16_primary_tests import sample

    def compare(plan, pred):
        expected = original(plan, pred)
        for cohort in COHORTS:
            def scoped(x):
                return dict(x, question_id=x['company']+'-Q', cohort=cohort)
            check(assess(cohort, map(scoped, plan), map(scoped, pred)) ==
                  dict(expected, scope=dict(SCOPE, cohort=cohort), questions=expected['companies'],
                       unique_inputs=len(plan)), '无重复时须与 R16 完全相同')

    compare([], [])
    plan, pred = sample()
    compare(plan, pred)
    compare(plan[:-1], pred[:-4])
    for key in ('zero', 'failure', 'tokens'):
        records = deepcopy(pred)
        if key == 'zero':
            for x in records:
                if not x['supported']:
                    x['decision'] = 'CONTRADICTED'
        elif key == 'failure':
            records[4].update(decision=None, failure='timeout')
        else:
            records[5]['tokens'] = None
        compare(plan, records)

    # 第四道题复用第一题的对照及 Period。正确放行和错误放行保留复用关联，成本不变。
    def annotated(x):
        return dict(x, question_id=x['company']+'-Q', cohort='combined')

    def reuse(x):
        return dict(x, question_id='A-Q2', base_id='A-packet2', id=x['id']+'-alias')

    plan, pred = list(map(annotated, plan)), list(map(annotated, pred))
    before = assess('combined', plan, pred)
    plan.extend(map(reuse, plan[:2]))
    pred.extend(map(reuse, pred[:8]))
    after = assess('combined', plan, pred)
    check((after['companies'], after['questions'], after['inputs'], after['unique_inputs']) == (3, 4, 11, 9),
          '跨题复用计数')
    check(after['endpoints']['M3']['error_acceptance']['estimate'] == 4/7 and
          after['endpoints']['M3']['control_acceptance']['denominator'] == 4, '题号关联权重')
    check(before['hypotheses']['H3']['components']['tokens'] == after['hypotheses']['H3']['components']['tokens'],
          '复用不增加成本')
    check(after == assess('combined', reversed(plan), reversed(pred)), '顺序不影响结果')
    for issue in ('company', 'labels', 'question', 'cost', 'decision', 'scope', 'route', 'pair'):
        a, b = deepcopy(plan), deepcopy(pred)
        if issue == 'company':
            for x in a[-2:]+b[-8:]:
                x['company'] = 'B'
        elif issue == 'labels':
            for x in a[-1:]+b[-4:]:
                x['input_sha256'] = a[0]['input_sha256']
        elif issue == 'question':
            for x in a[-2:]+b[-8:]:
                x['question_id'] = 'A-Q'
        elif issue == 'cost':
            b[-4]['tokens'] += 1
        elif issue == 'decision':
            b[-4]['decision'] = 'INSUFFICIENT'
        elif issue == 'scope':
            b[-1]['cohort'] = 'extension'
        elif issue == 'route':
            b[11]['tokens'] += 1
        elif issue == 'pair':
            a.pop()
            b = b[:-4]
        try:
            assess('combined', a, b)
        except ValueError:
            continue
        raise AssertionError(issue)
    return 'R17 synthetic equivalence, repeated-input weighting, failure and scope checks passed'


if __name__ == '__main__':
    import sys
    if sys.argv[1:] != ['selftest']:
        raise SystemExit('selftest')
    print(selftest())
