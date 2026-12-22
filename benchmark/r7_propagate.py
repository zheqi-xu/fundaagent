"""R7 development replay. No held-out inputs, no model results."""
from collections import Counter, defaultdict
from copy import deepcopy
from decimal import Decimal as D, DecimalException, localcontext,ROUND_HALF_UP
from base import sha,blob,SEED
import r6_propagate as r6
import r6_fin as fin
from single_docs import assemble
from s_faults import alternatives, show
from fin_program import program_check
def inputs(row,item,r):
    a=row['source']['anchor']
    if row['track']=='S1':
        if r['calculation']=='direct':return {a['id']}
        from r3_screen import _replay_s1
        coords={c['id'] for c in _replay_s1(item['record'],r,D(r['value']))}
    else:
        spec=program_check(item['qa'],item['table'])
        off=len(item['table_ori'])-len(item['table'])
        r6.required(off in (0,1) and [len(z) for z in item['table']]==[len(z) for z in item['table_ori'][off:]],'shape_mismatch')
        positions,keys=fin._bindings(item,spec,off)
        coords={item['filename']+'#'+key+':c'+str(n) for key,n in keys if key.startswith('table_')}
    r6.required(a['id'] in coords,'anchor_not_bound')
    return coords

def replacement_pool(row,r):
    old=row['source']['anchor']
    first=row['source']['mutation']
    yield first
    if row['kind']=='Unit':return
    for c in r['cells']:
        if c['id'] in (first['id'],old['id']):continue
        if alternatives(old,dict(r,cells=[c])).get(row['kind'])==c:yield c

def replay(row,control,item):
    r=assemble(item)
    used=inputs(row,item,r)
    old=row['source']['anchor']
    trace=[]
    for alt in replacement_pool(row,r):
        if row['kind']!='Unit' and alt['id'] in used:
            trace.append([alt['id'],'other_operand'])
            continue
        copy=deepcopy(row)
        base=deepcopy(control)
        copy['source']['mutation']=alt
        if row['kind']!='Unit':
            claim=copy['visible']['assertion']['operand']
            claim['value']=alt['value']
            copy['visible']['claim']=base['visible']['claim'].split('. The cited ',1)[0]+'. The cited '+old['period']+' figure for '+old['metric']+' is '+show(alt['value'],old['unit'])+'.'
            if alt['ref'] not in {x['id'] for x in copy['visible']['evidence']}:
                for packet in (copy,base):
                    packet['visible']['evidence'].append(dict(id=alt['ref'],text=r['evidence'][alt['ref']]))
        try:
            out=r6.propagate(copy,base,item)
        except (ValueError,DecimalException) as ex:
            trace.append([alt['id'],str(ex) if isinstance(ex,ValueError) else type(ex).__name__])
            continue
        out['id']=sha(blob([SEED,'r7-propagated',row['id'],alt['id']]))
        out['propagation'].update(used_cells=sorted(used),attempts=trace,
           alternative=alt['id']!=row['source']['mutation']['id'],statement=copy['visible']['claim'],
           paired_control_claim=base['visible']['claim'],paired_evidence_sha256=sha(blob(base['visible']['evidence'])))
        assert row['kind']=='Unit' or alt['id'] not in used
        assert out['propagation']['paired_evidence_sha256']==sha(blob(out['visible']['evidence']))
        return out,trace
    return None,trace
