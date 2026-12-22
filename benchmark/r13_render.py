"""Formal S presentation contract. No file access or provider calls."""
from decimal import Decimal
from copy import deepcopy
from hashlib import sha256
import json,re

from r9_axis import _label
from single_docs import tidy
from s_faults import show

STATEMENT={'Period','Metric','Unit'}
STANDARD=STATEMENT|{'Control','Arithmetic','wrong-row citation'}
FIELDS={'claim','question','evidence','citations','calculation','assertion'}
SUFFIX=re.compile(r' The cited .+? figure for .+? is .+?\.',re.S)

def require(ok,reason):
    if not ok:raise ValueError(reason)

def packed(x):
    return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()

def held_id(x):
    return sha256(packed(x)).hexdigest()

def answer(a):
    u,v=a['unit'],a['value']
    require(type(u)==type(v)==str and re.fullmatch(r'-?\d+(?:\.\d+)?',v) and Decimal(v).is_finite(),'invalid displayed value')
    return 'The answer is '+show(v,'' if u=='UNKNOWN' else u)+'.'

def validate(v,mode):
    require(mode in ('B','C') and set(v)==FIELDS,'wrong visible fields')
    a=v['assertion']
    require(set(a)=={'value','unit'},'unexpected assertion metadata')
    require(type(v['question'])==str and v['question'].strip() and type(v['claim'])==str,'missing text')
    require(v['calculation'] in ('direct','derived'),'unexpected operation')
    require(type(v['evidence'])==list and all(set(e)=={'id','text'} and type(e['text'])==str
            and type(e['id'])==str for e in v['evidence']),'extra row metadata')
    refs={e['id'] for e in v['evidence']}
    require(len(refs)==len(v['evidence']) and type(v['citations'])==list and v['citations']
            and set(v['citations'])<=refs,'unbound citation')
    prefix=answer(a)
    require(v['claim'].startswith(prefix),'value or precision mismatch')
    extra=v['claim'][len(prefix):]
    require(not extra if mode=='C' else SUFFIX.fullmatch(extra) and extra.count(' The cited ')==1,
            'unexpected explanation')
    return v

def project(v,mode):
    a=v['assertion']
    clean=dict(value=a['value'],unit=a['unit'])
    require(v['claim'].startswith(answer(clean)),'claim disagrees with display')
    public=dict(question=v['question'],claim=v['claim'] if mode=='B' else answer(clean),
                citations=deepcopy(v['citations']),calculation=v['calculation'],
                evidence=[dict(id=e['id'],text=e['text']) for e in v['evidence']],assertion=clean)
    return validate(public,mode)

def check_pair(c,b):
    validate(c,'C');validate(b,'B')
    require(packed(c)==packed(dict(b,claim=c['claim'])),'non-sentence difference')
    delta=packed(b['claim'][len(c['claim']):])[1:-1]
    require(packed(b).count(delta)==1 and packed(b).replace(delta,b'',1)==packed(c),'byte mismatch')

def standard(row,finqa=None):
    """Apply only to the output of the existing mechanical screen."""
    require(row['track'] in ('S1','S2') and row['kind'] in STANDARD,'unexpected standard case')
    require(row['supported'] is (row['kind']=='Control'),'unknown reference label')
    v=deepcopy(row['visible'])
    a=v['assertion']
    if row['track']=='S2' and 'operand' in a:
        anchor=row['source']['anchor']
        if anchor['group'].startswith('r'):
            require(finqa and finqa['id']==row['base_id'],'missing axis source')
            i,j=anchor['col'],anchor['row']
            tab=finqa['table']
            ref=finqa['filename']+'#table_'+str(i)
            require(anchor['id']==ref+':c'+str(j) and anchor['raw']==tab[i][j]
                    and anchor['metric']==tidy(tab[0][j]),'wrong source cell')
            label,_=_label(tab[i][0],j,tab[0][j],anchor['period'])
            old=f"The cited {anchor['period']} figure for {anchor['metric']} is "
            new=f"The cited {anchor['period']} figure for {label} is "
            require(v['claim'].count(old)==1,'untraceable explanation')
            v['claim']=v['claim'].replace(old,new,1)
    c=project(v,'C')
    if c['claim']==v['claim']:
        require(row['kind'] not in STATEMENT,'statement-only fault missing explanation')
        return {'C':c}
    b=project(v,'B')
    check_pair(c,b)
    if row['kind'] in STATEMENT:return {'B':b}
    return {'C':c,'B':b}

def standard_family(rows,finqa=None):
    require(len({(x['track'],x['base_id']) for x in rows})==1,'multiple source problems')
    require(len({x['kind'] for x in rows})==len(rows),'duplicate standard case')
    control,=[x for x in rows if x['kind']=='Control']
    rendered={x['id']:standard(x,finqa) for x in rows}
    ref=rendered[control['id']]
    for row in rows:
        if row is control:continue
        arms=rendered[row['id']]
        require(set(arms)<=set(ref),'no same-mode control')
        for mode,v in arms.items():
            base=ref[mode]
            require(packed(v)!=packed(base),'negative equals positive')
            if row['kind'] in STATEMENT:
                require(mode=='B' and packed(project(v,'C'))==packed(ref['C']),'invalid statement fault')
            elif row['kind']=='Arithmetic':
                require(Decimal(v['assertion']['value'])!=Decimal(base['assertion']['value'])
                        and v['citations']==base['citations'],'arithmetic disappeared')
            elif row['kind']=='wrong-row citation':
                require(v['citations']!=base['citations'] and v['claim']==base['claim'],'wrong-row disappeared')
    return rendered

def propagated(c,b,family):
    """Input is the sibling pair emitted by R9 for one case or its control."""
    require(family in ('challenge','magnitude'),'unknown stratum')
    for k in ('track','question_id','kind','company','supported'):require(c[k]==b[k],'wrong pair')
    require(c['kind'] in ({'Control','Unit'} if family=='magnitude' else {'Control','Period','Metric'}),
            'contaminated stratum')
    require(c['supported'] is (c['kind']=='Control'),'label drift')
    x=project(c['visible'],'C');y=project(b['visible'],'B')
    check_pair(x,y)
    require(packed(x)==packed(c['visible']),'changed answer-only packet')
    return {'C':x,'B':y}

def request(v,mode,arm):
    """Only visible text and the validated contract reach the historic prompt builder."""
    from r5_batch import make
    validate(v,mode)
    spec=make({'visible':v,'id':held_id(v)},arm)
    require(json.loads(spec['body']['input'][1]['content'].split('\n\n',1)[1])==v,'serialization drift')
    return spec

def native_input(v,mode):
    """The unmodified native API requires slots. Do not read metadata to fill them."""
    validate(v,mode)
    return dict(deepcopy(v),assertion=dict(v['assertion'],company='UNKNOWN',metric='UNKNOWN',
                                         period='UNKNOWN',scope='UNKNOWN'))
