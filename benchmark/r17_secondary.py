"""R17 次要结果。只接收内存中的评价关联和判定，不读取文件、不运行审核器。"""
from collections import Counter, defaultdict
from functools import lru_cache
from dev_metrics import _samples, _quantile

SEED, DRAWS = 2417, 1000
STATES = ('SUPPORTED', 'CONTRADICTED', 'INSUFFICIENT')
TAGS = {'primary': 'S2', 'extension': 'S2', 'S1': 'S1', 'X': 'X'}
TYPES = {'standard': ('Arithmetic', 'wrong-row citation'), 'statement': ('Period','Metric'),
         'unit_statement': ('Unit',), 'magnitude': ('Unit',), 'challenge': ('Period','Metric'),
         'X': ('Missing','Period','Scope','Arithmetic')}


def _check(test, reason):
    if not test:
        raise ValueError(reason)


def _prepare(links):
    # 正确对照按原题号和证据包保留。不同类型共享同一错误输入时，只合并该题的汇总分母。
    groups = defaultdict(list)
    packets, origins, controls, associations = {}, {}, {}, {}
    for x in links:
        part, mode, track = x['part'], x['mode'], x['track']
        q, issuer = x['q'], x['company']
        h, c = x['input'], x['control_input']
        k, group, pos = x['k'], x['section'], x['positive']
        _check(TAGS.get(part) == track and mode in (('X-single',) if track=='X' else ('B','C')),
               '未登记的分区或渲染')
        _check(q not in (None,'') and issuer and h and c and (k=='Control') is pos,
               '缺题号、发行人、输入或原始标签')
        _check(origins.setdefault((track,q),(part,issuer))==(part,issuer), '题号跨分区或发行人')
        identity = (track,mode,issuer,pos)
        _check(packets.setdefault(h,identity)==identity, '同一输入标签、发行人或档位不一致')
        _check((h==c) is pos, '对照关联缺失或存在正误场景碰撞')
        _check(associations.setdefault((track,q,h),c)==c, '同题同输入匹配了不同对照')
        if group=='standard' and k in ('Period','Metric','Unit'):
            group = 'unit_statement' if k=='Unit' else 'statement'
        _check(group in TYPES and (group=='X')==(track=='X') and (pos or k in TYPES[group]),
               '分组与类型不一致')
        _check(group not in ('statement','unit_statement') or mode=='B', '仅陈述错误混入仅答案组')
        row = (issuer,q,h,c,k)
        if pos:
            controls[track,q,h] = row
        for cohort in ((part,'combined') if track=='S2' else (part,)):
            groups[cohort,mode,group].append(row)
    _check(packets,'空评价表')
    for (track,q,h),c in associations.items():
        _check((track,q,c) in controls, '错误缺少同题配对对照')
    return groups, packets, controls


@lru_cache(maxsize=32)
def _weights(n):
    # 完全沿用 dev_metrics 的抽样顺序。矩阵列对应排序后的公司，不对应题目或独立请求。
    import numpy as np
    w=np.zeros((DRAWS,n),dtype=np.int64)
    for i,draw in enumerate(_samples(list(range(n)), SEED, DRAWS)):
        for j,freq in draw:
            w[i,j]=freq
    w.setflags(write=False)
    return w


class _Cluster:
    """同一人群的各方法、指标使用同一组公司抽样及线性百分位插值。"""
    def __init__(self,issuers):
        self.idx={v:i for i,v in enumerate(sorted(set(issuers)))}
        self.w=_weights(len(self.idx))

    def vector(self,values):
        import numpy as np
        per=np.zeros(len(self.idx),dtype=np.int64)
        for company,x in values:
            per[self.idx[company]]+=int(x)
        return int(per.sum()),self.w@per

    def metric(self,values,failures=0,kind='rate',unknown=False):
        # 判定缺失仍保留计划分母，缺失用量不作零成本。
        n=len(values)
        _check(0<=failures<=n,'错误的失败数')
        count=len({g for g,_ in values})
        out=dict(denominator=n,failures=failures,incomplete=bool(failures),contributing_companies=count,
                 estimate=None,numerator=None,ci95=[None,None],valid_draws=0)
        if n==failures or unknown:
            return out
        num,total=self.vector(values)
        if kind=='total':
            draws=total
            out['estimate']=num
        else:
            _,den=self.vector((g,1) for g,_ in values)
            nonzero=den>0
            draws=total[nonzero]/den[nonzero]
            out['estimate']=num/n
        return dict(out,numerator=num,**self.interval(draws))

    @staticmethod
    def interval(draws):
        z=sorted(draws.tolist())
        return dict(ci95=[_quantile(z,p) for p in (.025,.975)],valid_draws=len(z))


def _verdict(p):
    return None if p.get('failure') else p.get('decision')


def _cost(cluster,distinct,pred,method):
    # 同一输入在多个题号/类型中可有多条评价关联，但一项对比内只计算一次用量和转交。
    n=len(distinct)
    items=[(company,pred[h,method]) for h,company in distinct.items()]
    known=[(c,p['tokens']) for c,p in items if p.get('tokens') is not None]
    missing=n-len(known)
    totals=cluster.metric(known,kind='total',unknown=bool(missing))
    out=dict(tokens_missing=missing,known_tokens=sum(v for _,v in known),
             tokens_total=dict(totals,denominator=n,incomplete=bool(missing),failures=missing),
             tokens_per_claim=dict(cluster.metric(known,unknown=bool(missing)),
                 denominator=n,incomplete=bool(missing),failures=missing))
    if method!='M7':
        return out
    routing=[(c,p['routed']) for c,p in items if type(p.get('routed')) is bool]
    gap=n-len(routing)
    out['routed']=dict(cluster.metric(routing,unknown=bool(gap)),
                       denominator=n,incomplete=bool(gap),failures=gap)
    full=[(c,pred[h,'M4']['tokens']) for h,c in distinct.items() if pred.get((h,'M4'),{}).get('tokens') is not None]
    diff=cluster.metric([],kind='total')
    ratio=dict(estimate=None,ci95=[None,None],valid_draws=0)
    if not missing and len(full)==n:
        diff=cluster.metric([(c,v-u) for (c,v),(_,u) in zip(known,full,strict=True)],kind='total')
        m7,d7=cluster.vector(known)
        m4,d4=cluster.vector(full)
        if m4:
            ok=d4>0
            ratio=dict(estimate=1-m7/m4,**cluster.interval(1-d7[ok]/d4[ok]))
    out['M7_minus_M4_tokens']=dict(diff,denominator=n,incomplete=missing>0 or len(full)!=n)
    out['saved_fraction']=dict(ratio,incomplete=missing>0 or len(full)!=n)
    return out


def _block(rows,pred,methods,subset=None):
    # 只取该类型所匹配的正确对照，同一题若有两个证据包则两个都保留。
    controls={(q,h):r for r in rows for _,q,h,c,k in [r] if k=='Control'}
    errors={}
    for r in rows:
        issuer,q,h,c,k=r
        if k=='Control' or (subset and k!=subset):
            continue
        errors[q,h]=r
    required={(q,c) for _,q,_,c,_ in errors.values()}
    _check(required<=controls.keys(),'分层缺关联对照')
    if subset:
        controls={key:row for key,row in controls.items() if key in required}
    pos=list(controls.values())
    neg=list(errors.values())
    pool=pos+neg
    ids={h:issuer for issuer,q,h,c,k in pool}
    companies={r[0] for r in pool}
    cl=_Cluster(companies)
    missing=[r for r in neg if r[-1]=='Missing']
    counts=dict(n=len(pool),questions=len({r[1] for r in pool}),distinct_inputs=len(ids),issuers=len(companies),
                n_controls=len(pos),n_errors=len(neg),unique_controls=len({r[2] for r in pos}),
                unique_errors=len({r[2] for r in neg}),pairs=len(neg),unpaired_errors=0,
                controls_without_errors=len(controls.keys()-required))
    results={}
    for method in methods:
        results[method]=res={}
        states={h:_verdict(pred[h,method]) for h in ids}

        def rate(block,state):
            return cl.metric([(r[0],states[r[2]]==state) for r in block],
                             sum(states[r[2]] is None for r in block))

        def pairs(allowed):
            vals=[(g,states[c]=='SUPPORTED' and states[h] in allowed) for g,q,h,c,k in neg]
            return cl.metric(vals,sum(states[c] is None or states[h] is None for g,q,h,c,k in neg))

        res.update(error_acceptance=rate(neg,'SUPPORTED'),control_acceptance=rate(pos,'SUPPORTED'),
                   recall=rate(neg,'CONTRADICTED'),false_rejection_rate=rate(pos,'CONTRADICTED'),
                   unverified_rate=rate(pool,'INSUFFICIENT'),error_unverified_rate=rate(neg,'INSUFFICIENT'),
                   control_unverified_rate=rate(pos,'INSUFFICIENT'),
                   paired_accuracy=pairs(('CONTRADICTED','INSUFFICIENT')),
                   strict_paired_accuracy=pairs(('CONTRADICTED',)))
        if missing:
            res['missing_acceptance']=rate(missing,'SUPPORTED')
        failed=[pred[r[2],method].get('failure') or 'missing' for r in pool if states[r[2]] is None]
        res.update(failures=len(failed),failure_counts=dict(Counter(failed)),
                   unique_failures=sum(v is None for v in states.values()),**_cost(cl,ids,pred,method))
    return dict(counts=counts,methods=results)


def summarize(links,predictions):
    """键为 groups[part][mode][section]，同块下 methods 及 by_kind[kind].methods。"""
    groups,packets,controls=_prepare(links)
    methods=defaultdict(set)
    for h,m in predictions:
        if h in packets:
            methods[packets[h][0]].add(m)
    pred={}
    for h,(track,mode,issuer,positive) in packets.items():
        _check(methods[track],'该赛道缺全部方法')
        for m in methods[track]:
            r=predictions.get((h,m)) or dict(decision=None,failure='missing',tokens=None)
            _check(_verdict(r) in (*STATES,None),'未识别的三态判定')
            t=r.get('tokens')
            _check(t is None or (type(t) is int and t>=0),'用量非法')
            pred[h,m]=r
    out={}
    for (part,mode,section),rows in groups.items():
        track='S2' if part=='combined' else TAGS[part]
        active=sorted(methods[track])
        # 联接的对照可以从 standard 共享给 B 诊断分组。保留该组全部原有对照。
        block=list(rows)
        for g,q,h,c,k in rows:
            if k!='Control':
                block.append(controls[track,q,c])
        obj=_block(block,pred,active)
        obj['by_kind']={k:_block(block,pred,active,k) for k in TYPES[section] if any(r[4]==k for r in block)}
        out.setdefault(part,{}).setdefault(mode,{})[section]=obj
    return dict(settings=dict(seed=SEED,draws=DRAWS,confidence=.95,cluster='issuer',
               rates='Each question and distinct input once. By type, each matching control once per question and evidence packet.',
               tokens='Distinct packets only within each table. Sections and cohorts overlap. Never sum their costs.',
               failures='Preserve planned denominators. Suppress all-failed rates and incomplete token estimates.',
               strict='CONTRADICTED only. Strict pair also requires a SUPPORTED control. Supplementary only.'),
               groups=out)
