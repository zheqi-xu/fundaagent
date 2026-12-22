"""Fact binding and excerpt helpers for track X."""
from hashlib import sha256
import json
LABELS = {
    'revenue': 'revenue',
    'net_income_attributable_to_parent': 'net income attributable to the parent',
    'operating_cash_flow': 'net cash from operating activities',
    'NetIncomeLoss': 'net income (loss)',
    'NetCashProvidedByUsedInOperatingActivities': 'net cash from operating activities',
    'RevenueFromContractWithCustomerExcludingAssessedTax': 'contract revenue excluding assessed tax',
    'Revenues': 'revenue',
}

def _digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False,
                             separators=(',', ':')).encode()).hexdigest()


def _fact(r, side):
    a = r[side]
    f = dict(company=r['company'], market=r['market'], fy=r['fy'], metric=r['metric'],
             unit=a['unit'], scope=a['scope'], value=a['value'], source_sha256=a['sha256'],
             url=a['url'])
    if r['market'] == 'CN':
        assert a['ticker'] == r['company']
        f.update(start=a['period_start'], end=a['period_end'], form=a['report'],
                 duration='9M' if a['report'] == 'M9' else a['report'], document=a['url'],
                 locator=f"p{a['page']}:L{a['line']}-{a['end_line']}",
                 header_locator=f"p{a['header_page']}:L{a['header_line']}",
                 header=a['header'], row=a['raw_row'])
    elif r['market'] == 'US':
        f.update(start=a['start'], end=a['end'], form=a['form'], duration=a['period'],
                 document=a['accession'], locator=a['locator'], cik=r['cik'],
                 filing_url=a['filing_url'], filed=a['filed'])
    else:
        raise ValueError('unknown market')
    return f


def _excerpt(f):
    # 所有方法都能看到同一事实和原位定位。中国报表保留表头和原行。
    text = (f"{f['company']} | {f['form']} FY{f['fy']} | {f['duration']} "
            f"{f['start']} to {f['end']} | {f['scope']} | {LABELS[f['metric']]} "
            f"{f['unit']} {f['value']} | {f['document']} {f['locator']}")
    if f['market'] == 'CN':
        text += f"\n{f['header_locator']} {f['header']}\n{f['row']}"
    return text
