"""将已筛查的标准场景按 R7/R9 冻结规则组装为 R15 入口接受的传导样本。
只处理内存对象，不打开任何数据文件，不筛查、不审核、不发送请求。
"""
from collections import Counter, defaultdict
from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext
import json
import re

from base import blob,sha
from r6_propagate import KINDS
from r7_propagate import replay
from r9_axis import fix_dev
from r9_cases import exclusion, pair
from r13_render import require
from r13_audit import HARD,UNIT


def _replay(row, control, item):
    # 与 r7_propagate.build 的异常边界保持一致。断言或其他阶段异常直接向上抛出。
    try:
        with localcontext() as ctx:
            ctx.prec=50
            ctx.rounding=ROUND_HALF_UP
            variant,trace=replay(row,control,item)
    except (ValueError,DecimalException) as exc:
        variant=None
        trace=[[None,str(exc) if isinstance(exc,ValueError) else type(exc).__name__]]
    if variant is not None:return variant,trace,None
    reason=next((msg for _,msg in trace if msg!='other_operand'),'no_disjoint_substitute')
    return None,trace,reason


def assemble(standard, *, audit=None):
    """standard 为 [(screened_rows, original_item), ...]，包含完整 S1/S2 来源。
    返回 (propagated_families, 汇总计数)。可选 audit 列表只供本地私有审计。
    """
    require(__debug__,'assertions required')
    groups={name:([],{}, {}) for name in (HARD,UNIT)}
    by_kind=defaultdict(Counter)
    omitted=Counter()
    displayed=Counter()
    variants=set()
    visible=set()
    examined=0
    for family,item in standard:
        # 重现 R3→R7 和 R7→R9 的 JSON 交接，分离内存中同格引用的对象。
        rows=json.loads(blob(list(family)))
        control,=[x for x in rows if x['supported']]
        track=control['track']
        require(track in ('S1','S2') and control['kind']=='Control','invalid family')
        uid=item['record']['financebench_id'] if track=='S1' else item['id']
        require(control['base_id']==uid and control['source']['sha256']==sha(blob(item)),
                'source binding changed')
        for row in rows:
            k=row['kind']
            if k not in KINDS:continue
            require(row['track']==track and row['base_id']==uid and not row['supported'],'mixed family')
            examined+=1
            c=by_kind[track+'/'+k]
            c['examined']+=1
            z,trace,why=_replay(row,control,item)
            if trace and trace[0][1]=='other_operand':c['first_collision']+=1
            rec=dict(track=track,kind=k,parent=row['id'],attempts=trace)
            if z is None:
                # 完整的异常消息仅保存在私有记录中。
                category=why if re.fullmatch('[a-zA-Z_]+',why) else 'other_replay_value_error'
                c['omitted_'+category]+=1
                omitted[category]+=1
                if audit is not None:audit.append(dict(rec,stage='R7',reason=why))
                continue
            x=json.loads(blob(z))
            key=sha(blob(x['visible']))
            require(x['id'] not in variants and key not in visible,'duplicate R7 propagation')
            variants.add(x['id'])
            visible.add(key)
            c['generated']+=1
            if x['propagation']['alternative']:c['fallback']+=1
            r,fix=fix_dev(x,item) if track=='S2' else (x,{})
            p=r['propagation']
            require(r['visible']['evidence']==x['visible']['evidence'] and
                    r['visible']['citations']==x['visible']['citations'] and
                    p['display']==x['propagation']['display'] and
                    p['recomputed_formula']==x['propagation']['recomputed_formula'],
                    'R9 axis drift')
            require(k=='Unit' or r['source']['mutation']['id'] not in p['used_cells'],'operand collision')
            require(control['id']==p['control'],'mismatched control')
            reason=exclusion(p['display'])
            if audit is not None:
                audit.append(dict(rec,stage='R9',reason=reason,variant=x['id'],axis=fix,
                                  source=r['source'],propagation=p))
            if reason:
                c[reason]+=1
                displayed[reason]+=1
                continue
            c['retained']+=1
            c['display_one']+=int(Decimal(p['display'])==1)
            name=UNIT if k=='Unit' else HARD
            pairs,left,right=groups[name]
            links=[]
            for mode,records in [('answer_only',left),('explained',right)]:
                a,b=pair(r,control,mode)
                for record in (a,b):
                    require(records.setdefault(record['id'],record)==record,'duplicate id with different content')
                links.append(dict(group=mode+'_'+name,parent=x['id'],control=a['id'],error=b['id'],
                                  origin=p['parent'],formula=p['recomputed_formula']))
            pairs.append(tuple(links))
    counts={name:dict(errors=len(pairs),controls=len(left)-len(pairs),C=len(left),B=len(right))
            for name,(pairs,left,right) in groups.items()}
    retained=sum(z['errors'] for z in counts.values())
    require(len(variants)+sum(omitted.values())==examined and
            retained+sum(displayed.values())==len(variants),'propagation accounting drift')
    return groups,dict(examined=examined,generated=len(variants),omitted=sum(omitted.values()),
                       omit_reasons=dict(omitted),display_excluded=sum(displayed.values()),
                       display_reasons=dict(displayed),retained=retained,
                       by_kind=dict(by_kind),families=counts)
