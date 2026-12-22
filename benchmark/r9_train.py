"""Construct training renderings in memory."""
import re
from base import sha,blob
from decimal import Decimal as D
from collections import Counter, defaultdict
TAG='R9-development-1'
# 只读取首个句号前的答案，不截断小数；完整复核币种、符号、精度和后缀。
PAT=re.compile(r'^(?:\[[^\]]+\] )?(The answer is (-?\$?\d+(?:\.\d+)?)(%| thousand| million| billion| trillion)?\.)(?: The .*)?$',re.S)

def parse(claim):
    m=PAT.fullmatch(claim)
    if not m:raise ValueError('unsupported R7 answer pattern')
    return m[1],D(m[2].replace('$','')),('$' in m[2],m[3],max(0,-D(m[2].replace('$','')).as_tuple().exponent))


def alias(*parts):
    # 输入含 R7 已加密匿名的高熵 ID。不可通过原始题号或标签猜测。
    return sha(blob([TAG,*parts]))[:32]


def variants(group,fix):
    # 所有声明共用前一版本的真实引用。旧版错行照旧，不纠正到操作数来源。
    original,control=group[0]
    assert control['scenario']=='control' and sum(a['y'] for p,a in group)==1
    corrected=[];excluded=[];adjust=[];negatives=defaultdict(list)
    answer,value,template=parse(original['claim'])
    assert value==D(control['trace']['display'])
    for p,a in group:
        assert p['question']==original['question'] and p['rows']==original['rows']
        assert all(a[t]==control[t] for t in ('question_id','split','source','company_group_id'))
        raw,n,style=parse(p['claim'])
        claim,meta=fix(p,a) if a['source']=='fin' else (p['claim'],{'changed':False,'unresolved':False})
        assert (claim!=p['claim'])==meta['changed']
        assert parse(claim)==(raw,n,style)
        skip=False
        if a['scenario']=='propagated':
            assert a['error_type'] in ('Period','Metric','Unit') and template==style and raw!=answer
            assert n==D(a['trace']['wrong_display']) and n!=value
            assert p['claim_cited_row_ids']==original['claim_cited_row_ids']
            if n in {D(0),D(-100)}:
                excluded.append(dict(id=p['id'],question_id=p['question_id'],kind=a['error_type'],
                                     reason='display_zero' if not n else 'display_minus_100',
                                     literal=raw))
                skip=True
            else:
                negatives[raw].append(a)
        if meta['changed'] or meta['unresolved']:
            adjust.append(dict(id=p['id'],question_id=p['question_id'],retained=not skip,meta=meta))
        if not skip:corrected.append((dict(p,claim=claim),a))
    visible=[]
    prop=[a for p,a in corrected if a['scenario']=='propagated']
    allk=sorted(a['error_type'] for a in prop)
    for p,a in corrected:
        kinds=allk if a['y'] else [a['error_type']]
        ref=original['id'] if a['scenario']=='propagated' else None
        visible.append((p,[a],'existing',kinds,ref))
    if negatives:
        cid=alias(original['id'],'answer_only')
        visible.append((dict(original,claim=answer,id=cid),[control],'answer_only',allk,None))
        for raw,parents in negatives.items():
            kinds=sorted(v['error_type'] for v in parents)
            assert len({b['error_type'] for b in parents})==len(parents)
            uid=alias(sorted(t['id'] for t in parents),'answer_only')
            visible.append((dict(original,claim=raw,id=uid),parents,'answer_only',kinds,cid))
    # 去重范围限定同一原题；两个不同错误类型若渲染完全一致，仅贡献一个学习样本。
    assert len({(p['claim'],tuple(p['claim_cited_row_ids'])) for p,*_ in visible})==len(visible)
    return visible,excluded,adjust
