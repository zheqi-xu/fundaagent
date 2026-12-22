"""Downstream fault variants. Source-locked development diagnostics only."""
from collections import Counter,defaultdict
from copy import deepcopy
from decimal import Decimal as D, DecimalException, localcontext, ROUND_HALF_UP
from base import sha,blob,SEED
import r6_fin as fin
from s1_arithmetic import _infer,_ROWS,_norm
from single_docs import assemble,tidy
from s_faults import show,UNITS
from fin_program import calculate,program_check,numeric_token
import re
POW={'thousand':3,'million':6,'billion':9}
KINDS=('Period','Metric','Unit')
def required(value,label):
    if not value:raise ValueError(label)
def swapped(row):
    old=row['source']['anchor']
    other=row['source']['mutation']
    kind=row['kind']
    if kind=='Unit':
        assert old==other
        src=old['unit']
        dst=UNITS[src]
        assert row['visible']['assertion']['operand']['unit']==dst
        return D(old['value'])*(D(10)**(POW[dst]-POW[src]))
    assert old['table']==other['table'] and old['unit']==other['unit'] and other['ref'] in {
        r['id'] for r in row['visible']['evidence']}
    if kind=='Period':
        assert other['period']!=old['period'] and other['metric']==old['metric']
    else:
        assert other['period']==old['period'] and other['metric']!=old['metric']
    return D(other['value'])

def s1(row,item,value,gold):
    old=row['source']['anchor']
    r=assemble(item)
    if r['calculation']=='direct':
        if ('capital expenditure' in r['question'].lower() and gold>=0
                and abs(D(old['value']))==gold and old['unit'] in r['unit']):
            return abs(value),'abs(input)','abs(replacement)'
        required(D(old['value'])==gold and old['unit'] in r['unit'],'unresolved_direct_scale')
        return value,'identity','identity'
    rec=item['record']
    q=tidy(rec['question']).lower()
    def replay(changed):
        seen=[]
        def operand(role,year):
            hits=[c for c in r['cells'] if c['ref'] in r['refs'] and str(c['period'])==str(year)
                  and re.fullmatch(_ROWS[role],_norm(c['metric']))]
            required(len(hits)==1,'ambiguous_binding')
            c=hits[0]
            seen.append(c['id'])
            return value if changed and c['id']==old['id'] else D(c['value'])
        outcome=_infer(q,operand,'%' in rec['answer'],'$' in rec['answer'])
        required(outcome is not None and old['id'] in seen,'unknown_formula')
        return outcome[0],outcome[1]
    result,formula=replay(False)
    required(result.quantize(gold)==gold,'original_replay_mismatch')
    wrong,new=replay(True)
    return wrong,formula,new
def s2(row,item,value,gold):
    qa=item['qa']
    spec=program_check(qa,item['table'])
    required(not spec['issue'] and not ('%' in qa['answer'] and gold==0),'unresolved_scale')
    steps=fin._steps(qa['program'])
    off=len(item['table_ori'])-len(item['table'])
    required(off in (0,1) and [len(r) for r in item['table']]==[len(r) for r in item['table_ori'][off:]],'shape_mismatch')
    positions,coords=fin._bindings(item,spec,off)
    anchor=row['source']['anchor']
    def location(cell):
        m=re.fullmatch(r'(.+)#(table_\d+):c(\d+)',cell['id'])
        required(m and m[1]==item['filename'],'unbound_cell')
        rid,col=m[2],int(m[3])
        v=fin._table_position(item,off,int(rid[6:]),col)
        required(fin._original_value(v['raw_value'])==(D(cell['value']),cell['unit']=='%'),'original_mismatch')
        return rid,col
    key=location(anchor)
    required(key in positions,'anchor_not_used')
    if row['kind']!='Unit':location(row['source']['mutation'])
    tok=format(value,'f')+('%' if anchor['unit']=='%' else '')
    if not steps:
        old=[numeric_token(a) for a in spec['arguments']]
        required(coords.count(key)==1 and len(old)==len(coords),'ambiguous_aggregate')
        altered=old.copy()
        altered[coords.index(key)]=numeric_token(tok)
        agg=qa['program'].split('(',1)[0]
        op={'table_average':lambda v:sum(v)/len(v),'table_min':min,'table_max':max,'table_sum':sum}[agg]
        required((op(old)*spec['scale']).quantize(gold)==gold,'original_replay_mismatch')
        show_args=lambda nums:agg+'('+','.join(map(str,nums))+')'
        return op(altered)*spec['scale'],show_args(old),show_args(altered)
    new=fin._replace(steps,coords,key,tok)
    src=qa['program']
    required(new!=src,'unchanged_program')
    required((calculate(src)[0]*spec['scale']).quantize(gold)==gold,'original_replay_mismatch')
    return calculate(new)[0]*spec['scale'],src,new
def propagate(row,control,item):
    with localcontext() as ctx:
        ctx.prec=50
        ctx.rounding=ROUND_HALF_UP
        assert row['kind'] in KINDS and row['source']['sha256']==sha(blob(item))
        assert row['base_id']==control['base_id'] and control['supported']
        initial=row['visible']
        original=control['visible']
        assert initial['question']==original['question'] and initial['evidence']==original['evidence']
        assert initial['citations']==original['citations']
        gold=D(original['assertion']['value'])
        x=swapped(row)
        wrong,expression,new=(s1 if row['track']=='S1' else s2)(row,item,x,gold)
        rounded=wrong.quantize(gold)
        required(rounded.is_finite() and rounded!=gold,'unchanged_display')
        # Keep both original and perturbed operand assertion. Only propagate to the leading answer.
        result=deepcopy(row)
        v=result['visible']
        unit=v['assertion']['unit']
        unit='' if unit=='UNKNOWN' else unit
        prefix='The answer is '+show(v['assertion']['value'],unit)+'.'
        assert v['claim'].startswith(prefix)
        v['assertion']['value']=format(rounded,'f')
        v['claim']='The answer is '+show(format(rounded,'f'),unit)+'.'+v['claim'][len(prefix):]
        assert v['claim']!=initial['claim'] and v['claim']!=original['claim']
        result['id']=sha(blob([SEED,'r6-propagated',row['id']]))
        result['propagation']=dict(parent=row['id'],control=control['id'],formula=expression,
             recomputed_formula=new,original_display=str(gold),display=str(rounded),
             modified_input=str(x),precision=str(gold.as_tuple().exponent),rounding='ROUND_HALF_UP')
        return result
