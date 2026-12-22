"""Independent visible-input checks and original synthetic fixtures."""
import json
import re
from collections import Counter
from decimal import Decimal

def require(flag, reason):
    if not flag:
        raise ValueError(reason)


def _check_extreme(packet, locator):
    """Resolve the physical winner from visible row cells. Never infer truth from the claim.

    The displayed operand can intentionally differ from the winning cell. The supporting
    physical coordinates, when needed, are passed separately, never in the public packet.
    """
    from single_docs import cut, tidy, year
    from r9_axis import _label
    from r13_render import answer
    require(type(locator) is dict and set(locator) == {'op', 'source_id', 'value_id', 'value_column'},
            'unexpected locator fields')
    require(locator['op'] in ('min', 'max'), 'not an extremum')
    evidence = {row['id']: row['text'] for row in packet['evidence']}

    def parts(ref):
        require(ref in evidence, 'source absent from visible evidence')
        lines = evidence[ref].splitlines()
        require(len(lines) == 2, 'ambiguous source row')
        header, row = [[tidy(s) for s in line.split('|')] for line in lines]
        require(len(header) == len(row) >= 3, 'ambiguous source columns')
        return header, row

    def cell(text):
        parsed = cut(text)
        require(parsed, 'non-numeric source cell')
        return Decimal(parsed[0]) / (100 if parsed[1] else 1)

    header, row = parts(locator['source_id'])
    cells = [cell(v) for v in row[1:]]
    target = min(cells) if locator['op'] == 'min' else max(cells)
    col = 1 + cells.index(target)
    ry, cy = year(row[0]), year(header[col])
    require(bool(ry) != bool(cy), 'ambiguous year')
    name = _label(row[0], col, header[col], ry)[0] if ry else row[0]
    prefix = answer(packet['assertion']) + f' The cited {ry or cy} figure for {name} is '
    require(packet['claim'].startswith(prefix), 'wrong extremum period or metric')
    other_header, other = parts(locator['value_id'])
    used = locator['value_column']
    require(other_header == header and type(used) is int and 0 < used < len(other),
            'unresolved operand position')
    require(locator['source_id'] == locator['value_id'] or col == used,
            'off-row operand at a different period')
    number, pct = cut(other[used]) or (None, None)
    require(number and re.fullmatch(re.escape(number) + (r'%' if pct else r' (?:thousand|million|billion)') +
                                    r'\.', packet['claim'][len(prefix):]), 'wrong displayed source value')


def verify_visible(mode, pre, located, final, locator=None):
    """Check three unlabelled snapshots of *one* input, returning only aggregate flags.

    pre: projected B/C before R14 extrema. located: after extrema, before units.
    final: exact visible request. The exporting code is responsible for complete coverage
    and for passing a locator on every standard B extremum, never on C. No file I/O.
    """
    from r13_render import validate, project, packed, check_pair
    import r13_units
    import r14_units
    for packet in (pre, located, final):
        validate(packet, mode)
    if mode == 'C':
        require(locator is None and packed(pre) == packed(located) == packed(final),
                'C is not byte-stable')
        return {'C': 1}
    c = project(pre, 'C')
    check_pair(c, located)
    check_pair(c, final)
    if locator is None:
        require(packed(pre) == packed(located), 'unregistered extremum change')
    else:
        _check_extreme(located, locator)
    step = r13_units.visible(located, 'B')
    expected = r14_units.visible(step, 'B')
    require(packed(expected) == packed(final), 'incomplete or unexpected unit correction')
    require(packed(r14_units.visible(r13_units.visible(final, 'B'), 'B')) == packed(final),
            'non-idempotent units')
    return dict(B=1, extrema=int(locator is not None), changed_extrema=int(pre != located),
                money_header=int(located != step), quantity_header=int(step != expected))

# Entirely invented cells, prompts and in-memory metadata for the existing dispatcher.
# Every family starts at 2010. Its minimum is in 2012, maximum in 2011, sum anchor in 2010.
FIXTURES = (
    ('min', '$ in millions', 'sales', 'million', 'billion'),
    ('max', '$ in millions', 'sales', 'million', 'billion'),
    ('sum', '$ in millions', 'number of employees', 'employees', 'thousand employees'),
    ('sum', '(thousands of barrels per day)', 'output', 'thousand barrels per day', 'million barrels per day'),
    ('max', '(thousands of acres)', 'lots', 'thousand acres', 'million acres'),
)

def synthetic(index, op, heading, label):
    from r3_screen import screened_cases
    tab = [[heading, '2010', '2011', '2012'], [label, '31', '47', '12'], ['auxiliary', '8', '21', '73']]
    result = {'min': '12', 'max': '47', 'sum': '90'}[op]
    item = dict(id='fixture_' + str(index), filename='fixture_' + str(index) + '.pdf',
                table=tab, table_ori=[line[:] for line in tab],
                qa=dict(question=f'What is the {op} of {label}?', gold_inds={'table_1': 'source'},
                        program=f'table_{op}({label}, none)', answer=result, exe_ans=int(result)))
    rows, _ = screened_cases(item)
    require(len(rows) == 6, 'synthetic screen drift')
    return rows, item


def check_dispatch():
    from r13_dispatch import prepare
    from r13_render import project, held_id, packed, standard_family
    from r13_audit import add_standard
    from r14_extreme import formal_index
    families = [synthetic(i, *args[:3]) for i, args in enumerate(FIXTURES)]
    pre, index, expected = {}, {}, {}
    for i, (group, item) in enumerate(families):
        pre.update(standard_family(group, item))
        add_standard(index, group, item)
        op, _, label, unit, wrong_unit = FIXTURES[i]
        col = {'min': 3, 'max': 2, 'sum': 1}[op]
        for row in group:
            kind = row['kind']
            r = 2 if kind == 'Metric' else 1
            j = (1 if col == 2 else 2) if kind == 'Period' else col
            locator = None
            if op in ('min', 'max'):
                ref = item['filename'] + '#table_'
                locator = dict(op=op, source_id=ref + '1', value_id=ref + str(r), value_column=j)
            suffix = f' The cited {2009+col} figure for {label} is {item["table"][r][j]} '
            expected[row['id']] = (locator, suffix + (wrong_unit if kind == 'Unit' else unit) + '.')
    located = {(uid, mode): entry['visible']
               for (_, mode, _), entry in formal_index(index, families).items()
               for uid, _, _ in entry['refs']}
    stats, seen, arms = Counter(), {}, {'M3', 'M4', 'M4-R'}
    negative_tests = set()
    variants = {k: ([], {}, {}) for k in ('challenge', 'magnitude')}
    for call, meta in prepare(families, variants, []):
        mode, method = meta['mode'], meta['method']
        uid = meta['links'][0]['id']  # synthetic only
        key = uid, mode
        wire = call['body']['input'][1]['content'].split('\n\n', 1)[1].encode()
        visible = json.loads(wire)
        require(wire == packed(visible), 'unexpected serialized bytes')
        require(held_id(visible) == meta['input_id'], 'request digest mismatch')
        by_arm = seen.setdefault(key, {})
        require(method in arms and method not in by_arm, 'unexpected or duplicate method')
        by_arm[method] = wire
        if len(by_arm) != 1:
            continue
        before, midpoint = pre[uid][mode], located[key]
        locator, suffix = expected[uid]
        flags = verify_visible(mode, before, midpoint, visible, locator if mode == 'B' else None)
        stats.update(flags)
        if mode == 'B':
            require(visible['claim'] == project(before, 'C')['claim'] + suffix, 'unexpected synthetic suffix')
            for test, bad_mid, bad_final in [('extrema', before, before), ('units', midpoint, midpoint)]:
                if (test == 'extrema' and not locator) or (test == 'units' and midpoint == visible):
                    continue
                try:
                    verify_visible(mode, before, bad_mid, bad_final, locator)
                except ValueError:
                    negative_tests.add(test)
                else:
                    raise ValueError('failed to detect stale synthetic ' + test)
    expected_keys = {(uid, mode) for uid, entries in pre.items() for mode in entries}
    require(set(seen) == set(located) == expected_keys and all(set(bodies) == arms and len(set(bodies.values())) == 1
                                               for bodies in seen.values()), 'method drift')
    require(negative_tests == {'extrema', 'units'}, 'missing negative tests')
    require(stats == Counter(B=30, C=15, extrema=18, changed_extrema=18, money_header=6,
                             quantity_header=12), 'synthetic coverage drift')
    stats.update(serializations=3 * len(seen), negative_tests=len(negative_tests))
    return stats
