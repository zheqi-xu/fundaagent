"""Construct paired display variants in memory."""
from base import sha,blob
from s_faults import show
from collections import defaultdict,Counter
from decimal import Decimal as D
from copy import deepcopy
UNP='UNP/2013/page_54.pdf-3'

def exclusion(display):
    n=D(display)
    assert n.is_finite()
    return 'zero' if n==0 else 'minus_100' if n==-100 else None


def answer(v):
    a=v['assertion']
    unit=a['unit']
    claim='The answer is '+show(a['value'],'' if unit=='UNKNOWN' else unit)+'.'
    assert v['claim'].startswith(claim+' The cited ')
    return dict(question=v['question'],claim=claim,calculation=v['calculation'],
        citations=v['citations'],evidence=v['evidence'],assertion=dict(value=a['value'],unit=unit))


def pair(r,c,rendering):
    track=r['track']
    assert r['base_id']==c['base_id'] and c['supported'] and not r['supported']
    x=r['propagation']
    neg=deepcopy(r['visible']);pos=deepcopy(c['visible'])
    assert sha(blob(neg['evidence']))==x['paired_evidence_sha256']
    assert pos['citations']==neg['citations'] and pos['citations']
    assert set(neg['citations'])<={u['id'] for u in neg['evidence']}
    assert neg['evidence'][:len(pos['evidence'])]==pos['evidence']
    pos['evidence']=neg['evidence']
    pos['claim']=x['paired_control_claim']
    if 'operand' in pos['assertion']:
        pos['assertion']['operand']['metric']=neg['assertion']['operand']['metric']
    assert pos['assertion']['unit']==neg['assertion']['unit']
    assert D(pos['assertion']['value'])==D(x['original_display'])!=D(neg['assertion']['value'])==D(x['display'])
    if rendering=='answer_only':
        pos,neg=answer(pos),answer(neg)
        assert dict(pos,claim='',assertion={})==dict(neg,claim='',assertion={})
    assert pos['claim']!=neg['claim']
    # 同一题的强制匹配依据为原题及证据包，不能合并证据不同的对照。
    packet=sha(blob([track,r['base_id'],rendering,pos]))
    def put(v,y):
        return dict(id=sha(blob([2417,'R9',packet,v])),base_id=packet,question_id=r['base_id'],
                    track=track,company=r['company'],kind='Control' if y else r['kind'],supported=y,
                    rendering=rendering,visible=v,annotation_noise=r['base_id']==UNP)
    return put(pos,True),put(neg,False)
