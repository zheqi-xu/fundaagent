"""X scenario generation using supplied facts."""
from base import sha,blob
from collections import Counter,defaultdict
from copy import deepcopy
from decimal import Decimal as D,localcontext,ROUND_HALF_UP
from x_development import _fact,_excerpt,_digest,LABELS
def P(f):return (f['company'],f['metric'],f['scope'],f['unit'])
def chooser(seed,k):return int(sha(f'2417|{seed}|{k}'.encode()),16)
def render(case,amount,facts,style):
    row=case['row'];metric=case['metric'];value=format(amount,'f')
    unit=case['unit'];quarter=row['quarter'];fy=row['fy']
    issuer=row['company'];period=f'FY{fy} {quarter}';scope=row['left']['scope']
    label='net profit margin' if metric=='net_profit_margin' else LABELS[metric]
    display=f'{unit} {value}' if unit!='%' else f'{value}%'
    q=f"What was {issuer}'s {scope} {label} in {quarter} of FY{fy} alone, based on the cited cumulative reports?"
    if style=='canonical':
        claim=f'{issuer} {period} {scope} {label} was {display}.'
    else:
        # All siblings use the same writing style. No generic judgement or trend is asserted.
        noun=row['name'].strip()
        group='consolidated' if scope=='consolidated' else 'company-wide'
        options=[
          f"After isolating {quarter} from the year-to-date disclosures, we put {noun}’s {group} {label} at {display} for the quarter (FY{fy}).",
          f"Our reading of {noun}’s FY{fy} filings puts {group} {label} for {quarter} alone at {display}.",
          f"For {noun}, the cumulative figures imply {display} in {group} {label} for {quarter} of FY{fy}.",
          f"On a standalone-quarter basis, we calculate {noun}’s {group} {label} at {display} in {quarter} FY{fy}.",
          f"Looking through the cumulative figures in {noun}’s accounts, we estimate {quarter} FY{fy} {group} {label} of {display}.",
          f"We derive a {quarter} FY{fy} figure of {display} for {noun}’s {group} {label} from the two filings."
        ]
        claim=options[chooser('wording',case['id'])%len(options)]
    # Common extraction is disclosed. None of the methods receives the operation, study IDs or scenario flags.
    a=dict(company=issuer,metric=metric,value=value,period=period,unit=unit,scope=scope)
    d={_digest(f)[:16]:f for f in facts}
    assert len(d)==len(facts)
    keys=sorted(d)
    return dict(question=q,claim=claim,assertion=a,citations=keys,
        evidence=[dict(id=k,text=_excerpt(d[k])) for k in keys],facts={k:d[k] for k in keys})
def compute(facts,margin=False,wrong=False):
    v=[D(f['value']) for f in facts]
    amount=v[0]+v[1] if wrong else v[0]-v[1]
    if margin:
        amount=(100*amount/(v[2]-v[3])).quantize(D('0.01'),rounding=ROUND_HALF_UP)
    return amount
def alternative(case,pool,correct):
    facts=case['facts']
    for idx in sorted(range(len(facts)),key=lambda i:chooser(case['id'],i)):
        old=facts[idx]
        for fact in sorted(pool[P(old)].values(),key=lambda x:chooser(case['id'],_digest(x))):
            if fact['end']==old['end'] or fact['document'] in {x['document'] for x in facts}:continue
            swapped=list(facts);swapped[idx]=fact
            if swapped[idx//2*2]['end']<=swapped[idx//2*2+1]['end']:continue
            if len(swapped)==4 and D(swapped[2]['value'])==D(swapped[3]['value']):continue
            number=compute(swapped,case['margin'])
            if number!=correct:return swapped,number,'wrong_period_input'
    # A real alternative exists in the same two filings when the same period has another fiscal comparator.
    # Do not substitute an invented source or silently label a correct claim.
    return None
def construct(rows,tag,parents):
    pool=defaultdict(dict);pairs={};base=[]
    for r in sorted(rows,key=lambda z:z['id']):
        facts=[_fact(r,k) for k in ('left','right')]
        for f in facts:pool[P(f)][_digest(f)]=f
        assert compute(facts)==D(r['answer'])
        case=dict(row=r,metric=r['metric'],unit=r['unit'],id=r['id'],facts=facts,margin=False)
        base.append(case)
        if r['market']=='US':pairs.setdefault((r['company'],r['fy']),{})[r['metric']]=case
    if tag=='test':
        for (t,y),by in sorted(pairs.items()):
            num=by.get('NetIncomeLoss');den=by.get('Revenues') or by.get('RevenueFromContractWithCustomerExcludingAssessedTax')
            if not num or not den:continue
            if not all(all(a[k]==b[k] for k in ('document','start','end','scope','unit','company'))
                        for a,b in zip(num['facts'],den['facts'])):continue
            if not compute(den['facts']):continue
            base.append(dict(row=num['row'],metric='net_profit_margin',unit='%',id=f'X-US-{t}-{y}-Q4-net-margin',
                          facts=num['facts']+den['facts'],margin=True))
    narrative=set()
    if tag=='test':
        for ratio in (False,True):
            names=[b['id'] for b in base if b['margin']==ratio]
            narrative.update(sorted(names,key=lambda n:chooser('style',n))[::2])
    scenarios=[];inventory=[];gaps=Counter()
    for b in base:
        i=b['id'];r=b['row'];facts=b['facts'];style='prose' if i in narrative else 'canonical'
        correct=compute(facts,b['margin'])
        included=[('Control',facts,correct,'correct')]
        missing=chooser('missing',i)%len(facts)
        included.append(('Missing',facts[:missing]+facts[missing+1:],correct,f'omit_{missing}'))
        alt=alternative(b,pool,correct)
        if alt:included.append(('Period',*alt))
        else:gaps['Period_missing_alternate']+=1
        wrong=compute(facts,b['margin'],True)
        if wrong!=correct:included.append(('Arithmetic',facts,wrong,'first_pair_add'))
        else:gaps['Arithmetic_unchanged']+=1
        if r['market']=='CN':
            parent=parents.get((r['company'],r['left']['report'],r['metric']))
            if parent:
                top=_fact(dict(r,left=parent),'left')
                assert top['scope']=='parent-only' and '母公司' in top['header']
                assert all(top[k]==facts[0][k] for k in ('metric','unit','start','end','company','document','source_sha256'))
                mixed=[top,facts[1]];bad=compute(mixed)
                if bad!=correct:included.append(('Scope',mixed,bad,'parent_instead_of_group'))
                else:gaps['Scope_identical']+=1
            else:gaps['Scope_no_compatible_fact']+=1
        for kind,e,amount,op in included:
            packet=render(b,amount,e,style)
            assert all(z in packet['facts'] for z in packet['citations'])
            assert len({x['company'] for x in e})==1
            scenarios.append(dict(track='X',company=r['company'],base_id=i,id=sha(blob([i,kind])),kind=kind,
                supported=kind=='Control',visible=packet,source=dict(operation=op,style=style,margin=b['margin'],market=r['market'])))
        inventory.append(dict(id=i,company=r['company'],market=r['market'],name=r['name'],metric=b['metric'],
           quarter=r['quarter'],fy=r['fy'],style=style,margin=b['margin'],inputs=facts,
           answer=str(correct),annual_check=r.get('annual_quarter_table_check','not_assessed')))
    assert len({v['id'] for v in inventory})==len(inventory)
    assert len({v['id'] for v in scenarios})==len(scenarios)
    assert len({sha(blob(v['visible'])) for v in scenarios})==len(scenarios)
    if tag=='dev':assert not narrative and all(not v['margin'] for v in inventory)
    else:assert narrative and any(v['margin'] for v in inventory)
    split=dict(issuers=len(set(r['company'] for r in inventory)),companies=Counter(r['company'] for r in inventory),
        base=len(inventory),scenarios=len(scenarios),by_kind=Counter(c['kind'] for c in scenarios),
        strata=Counter(('ratio' if c['margin'] else 'difference')+'_'+c['style'] for c in inventory),
        markets=Counter(r['market'] for r in inventory),quarters=Counter(v['quarter'] for v in inventory),
        gaps=gaps,disclosure_check=Counter(r['annual_check'] for r in inventory))
    return inventory,scenarios,split
