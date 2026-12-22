"""In-memory registration and pairing."""
from r5_api import ARMS
from collections import Counter,defaultdict
from r13_render import (standard_family,propagated,request,held_id,packed,check_pair,require,STATEMENT)
from decimal import Decimal as D
import json

UNIT='magnitude'
HARD='challenge'
STD='standard'
TR=('S1','S2')
MODES=('C','B')

def register(index,record,mode,section,v):
    ident=held_id(v)
    key=record['track'],mode,ident
    if key not in index:index[key]=dict(visible=v,label=record['supported'],refs=[])
    one=index[key]
    require(one['label'] is record['supported'] and packed(one['visible'])==packed(v),'conflicting labels or digest')
    one['refs'].append((record['id'],section,record['kind']))
    return ident


def add_standard(index,items,source):
    rendered=standard_family(items,source)
    for row in items:
        for mode,v in rendered[row['id']].items():register(index,row,mode,STD,v)


def add_propagated(index,group,pairs,left,right):
    matched={}
    for c,b in pairs:
        for label in ('control','error'):
            uid=c[label]
            require(matched.setdefault(uid,b[label])==b[label],'ambiguous pairing')
        require(c['formula']==b['formula'] and c['origin']==b['origin'],'different propagation')
        for side,source in [(c,left),(b,right)]:
            pos,neg=[source[side[k]] for k in ('control','error')]
            require(pos['supported'] and not neg['supported'] and pos['base_id']==neg['base_id']
                    and pos['question_id']==neg['question_id'],'wrong control')
            x,y=pos['visible'],neg['visible']
            require(all(x[k]==y[k] for k in ('question','citations','evidence','calculation')),'different evidence')
            require(D(x['assertion']['value'])!=D(y['assertion']['value'])
                    and D(y['assertion']['value']) not in (0,-100),'invalid propagation display')
    require(set(matched)==set(left) and set(matched.values())==set(right) and len(left)==len(right),'incomplete pool')
    for c,b in matched.items():
        rendered=propagated(left[c],right[b],group)
        for mode,v in rendered.items():register(index,left[c] if mode=='C' else right[b],mode,group,v)
    return matched


def emit(index):
    """One request per unique visible payload and method. Never put audit links into a prompt."""
    for (t,mode,ident),entry in index.items():
        v=entry['visible']
        require(held_id(v)==ident,'mutated projection')
        for arm in ARMS:
            yield (t,mode,ident,arm),request(v,mode,arm)
