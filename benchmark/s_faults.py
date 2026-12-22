"""One fault generator, after dataset-specific parsing. All variability is deterministic."""
import re
from decimal import Decimal as D
from base import blob,sha,SEED
from single_docs import assemble,code,tidy
from eligibility import YEAR
KINDS=['Period','Unit','Scope','Metric','Arithmetic','Citation']
UNITS={'thousand':'million','million':'billion','billion':'million'}
def scopepair(x,z):
    a,b=map(code,[x['metric'],z['metric']])
    return any((a==k and b.startswith(k+'attributableto')) or
               (b==k and a.startswith(k+'attributableto')) for k in
               ('netincome','netearnings','netincomeloss','profit','netprofit'))
def alternatives(x,r):
    if not x:return {}
    alts={}
    for c in r['cells']:
        if c['table']!=x['table'] or c['group']!=x['group'] or c['unit']!=x['unit']:continue
        if D(c['value'])==D(x['value']):continue
        if c['row']==x['row'] and c['metric']==x['metric'] and c['period']!=x['period']:
            alts.setdefault('Period',c)
        elif c['col']==x['col'] and c['period']==x['period'] and code(c['metric'])!=code(x['metric']):
            if scopepair(c,x):alts.setdefault('Scope',c)
            elif (c['row']==x['row']+1 if r['track']=='S1' else abs(c['row']-x['row'])==1) and not re.search(
                    r'per share|\beps\b|percent|ratio|share[s ]|%|attributable|rate\b|segment|margin',x['metric']+' '+c['metric'],re.I):
                alts.setdefault('Metric',c)
    if x['unit'] in UNITS and D(x['value'])!=0:alts['Unit']=x
    return alts

def bind(r):
    candidates=[]
    for x in r['anchors']:
        if not x['unit'] or not x['period'] or not x['metric'] or x['ref'] not in r['refs']:continue
        if x['period'] not in r['question'] and YEAR.search(r['question']) and r['track']=='S2':continue
        if r['track']=='S2' and re.search('average shares|number of shares|shares outstanding|shares used',x['metric']):continue
        if sum(c['metric']==x['metric'] and c['period']==x['period'] and c['table']==x['table'] for c in r['cells'])!=1:continue
        candidates.append(x)
    # Stable source order, independent of the number of faults a cell permits.
    return candidates[0] if candidates else None

def citation(r,x):
    # A real but irrelevant row in the same document. Do not synthesize a page number.
    old=x['ref'] if x else r['refs'][0]
    target=r['evidence'][old]
    block={code(r['evidence'][k]) for k in r['refs']}
    for k,text in r['evidence'].items():
        if k in r['refs'] or code(text) in block or not k.startswith(r['doc']+'#'):continue
        if x:
            if code(x['metric']) in code(text) or str(x['value']) in text:continue
            if not any(z['ref']==k and z['metric']!=x['metric'] for z in r['cells']):continue
        else:
            if not r['change'] or not r.get('arguments'):continue
            if not any(t.rstrip('%') in target and all(t.rstrip('%') not in r['evidence'][s]
                    for s in [k,*r['refs'][1:]]) for t in r['arguments']):continue
        return old,k

def show(v,unit):
    if unit=='%':return f'{v}%'
    if unit.startswith('USD'):return f"USD {v} {unit[3:].strip()}".strip()
    return f'{v} {unit}'.strip()

def generate(item):
    r=assemble(item)
    x=bind(r)
    opts=alternatives(x,r)
    if r['change']:opts['Arithmetic']=r['change']
    alt_ref=citation(r,x)
    if alt_ref:opts['Citation']=dict(replaced=alt_ref[0],substitute=alt_ref[1])
    if r['notes']:opts={};alt_ref=None
    why={}
    regular=dict(Period='no_unique_alternate_period',Metric='no_compatible_adjacent_metric',
            Unit='no_nonzero_explicit_scale',Scope='no_same_measure_scope_pair',
            Arithmetic='no_verified_nontrivial_formula',Citation='no_independent_wrong_locator')
    for k in KINDS:
        if k not in opts:why[k]='pending_reference_review' if r['notes'] else regular[k]
    # Same set and order for control and all mutations, including a possible decoy.
    refs=list(r['refs'])
    extras=[v['ref'] for k,v in opts.items() if k in ('Metric','Scope','Period')]
    if alt_ref:extras.append(alt_ref[1])
    ids=sorted(set(refs+extras),key=lambda z:sha(blob([SEED,r['base_id'],z])))
    evidence=[dict(id=k,text=r['evidence'][k]) for k in ids]
    result=[]
    for kind in ['Control',*KINDS]:
        if kind!='Control' and kind not in opts:continue
        change=opts.get(kind)
        ref=refs.copy()
        if kind=='Citation':ref[ref.index(alt_ref[0])]=alt_ref[1]
        val=change['wrong'] if kind=='Arithmetic' else r['value']
        q=r['question']
        claim=f"The answer is {show(val,r['unit'])}."
        assertion=dict(metric='UNKNOWN',value=val,unit=r['unit'] or 'UNKNOWN',
                     period='UNKNOWN',scope='UNKNOWN',company=r['company'])
        if x:
            input_val=change['value'] if kind in ('Metric','Scope','Period') else x['value']
            input_unit=UNITS[x['unit']] if kind=='Unit' else x['unit']
            claim+=f" The cited {x['period']} figure for {x['metric']} is {show(input_val,input_unit)}."
            assertion['operand']=dict(value=input_val,metric=x['metric'],period=x['period'],unit=input_unit)
            if r['calculation']=='direct' and D(val)==D(input_val):
                assertion.update(metric=x['metric'],period=x['period']+'FY')
        v=dict(claim=claim,question=q,citations=ref,evidence=evidence,calculation=r['calculation'],assertion=assertion)
        result.append(dict(id=sha(blob([r['track'],r['base_id'],kind])),base_id=r['base_id'],
            track=r['track'],company=r['company'],kind=kind,supported=kind=='Control',
            visible=v,source=dict(**r['source'],anchor=x,mutation=change),quality_flags=r['notes']))
        if r['notes']:
            result[-1]['supported']=None
            result[-1]['kind']='PendingControl'
    assert len({sha(blob(z['visible'])) for z in result})==len(result)
    assert len({sha(blob(z['visible']['evidence'])) for z in result})==1
    assert len(why)+len(result)==7
    return result,why
