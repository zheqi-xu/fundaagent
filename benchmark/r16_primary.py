"""修订 16 主要假设。仅接收已对齐的内存记录，不提供文件入口、预测或提交。"""
from collections import Counter, defaultdict
from fractions import Fraction
from dev_metrics import _samples, _metric
from r4_metrics import _row

SEED, DRAWS = 2417, 1000
METHODS = ('M3', 'M4', 'M5-adapted', 'M7')
STATES = ('SUPPORTED', 'CONTRADICTED', 'INSUFFICIENT')
SCOPE = dict(track='S2', cohort='primary', render='C', group='challenge', namespace='benchmark')
RATES = ('error_acceptance','control_acceptance')


def check(ok, message):
    if not ok:
        raise ValueError(message)


def pct(xs, rank):
    """有理数线性插值，避免浮点误差改变恰好在阈值上的结论。"""
    i, rem = divmod((len(xs)-1)*rank, 40)
    return xs[i]+(xs[min(i+1,len(xs)-1)]-xs[i])*Fraction(rem,40)


def pooled(values, companies, draws, transform='mean'):
    # 每个元素为 (公司, 指标分子, 分母)。每轮保留同一公司全部成对记录。
    sums = defaultdict(int)
    weights = defaultdict(int)
    for c,a,b in values:
        sums[c]+=a
        weights[c]+=b
    nums=[sums[c] for c in companies]
    den=[weights[c] for c in companies]
    def stat(n,d):
        if transform=='total':return Fraction(n)
        return Fraction(n,d) if d else None
    point=stat(sum(nums),sum(den)) if values else None
    reps=[]
    if point is not None:
        for draw in draws:
            val=stat(sum(nums[j]*k for j,k in draw),sum(den[j]*k for j,k in draw))
            if val is not None:reps.append(val)
    reps.sort()
    ci=[pct(reps,r) for r in (1,39)] if reps else [None,None]
    out=dict(estimate=float(point) if point is not None else None,
             ci95=[None if v is None else float(v) for v in ci],valid_draws=len(reps))
    return out,ci


def index_primary(roster, predictions):
    """roster 是生成时的预登记成员表。不得从成功返回的预测反推成员。"""
    cases={}
    controls=set()
    errors=set()
    packets=set()
    for x in roster:
        check(all(x[k]==v for k,v in SCOPE.items()),'包含非主要样本')
        check(x['kind'] in ('Period','Metric','Control') and
              x['supported'] is (x['kind']=='Control'),'错误类型或对照标记不符')
        check(all(isinstance(x[k],str) and x[k].strip() for k in ('id','company','base_id','input_sha256')),
              '缺样本、公司、题目证据包或输入指纹')
        key=x['company'],x['base_id']
        check(x['id'] not in cases and x['input_sha256'] not in packets,'输入没有去重')
        if x['supported']:
            check(key not in controls,'正确对照不能按错误类型重复')
            controls.add(key)
        else:errors.add(key)
        packets.add(x['input_sha256'])
        cases[x['id']]=x
    check(controls==errors,'未配对的错误或孤立对照，须报告并暂停，不可静默排除')
    tab={m:{} for m in METHODS}
    for x in predictions:
        m=x['method'];uid=x['id']
        check(m in tab and uid in cases and uid not in tab[m],'未知或重复的判定')
        check(all(x[k]==cases[uid][k] for k in (*SCOPE,'base_id','company','kind','supported','input_sha256')),
              '方法与预登记输入错位')
        row=_row(x)
        check(row['decision']=='failed' or x['decision'] in STATES,'必须使用三态或技术失败')
        if m=='M4':
            check(x.get('tokens') is None or type(x['tokens'])==int and x['tokens']>=0,'token 必须为非负整数')
        tab[m][uid]=row
    check(all(block.keys()==cases.keys() for block in tab.values()),'每个计划编号都要有判定或显式技术失败')
    for uid in cases:
        first,full,last=(tab[m][uid] for m in ('M5-adapted','M4','M7'))
        used=first['decision']=='unverified'
        src=full if used else first
        check(last['decision']==src['decision'] and last['tokens']==(full['tokens'] if used else 0),
              'M7 未按预登记分流或有重复用量')
    return cases,tab


def classify(test,lo,hi,*,both_zero=False):
    if lo is None or hi is None:return 'NOT_ESTIMABLE'
    if test=='H1':
        if both_zero:
            check(lo==hi==0,'双零区间应退化')
            return 'TIE_ZERO_DEGENERATE'
        supported=hi<0
    elif test=='H2':supported=lo>0
    elif test=='H3_control':supported=lo>Fraction(-5,100)
    elif test=='H3_error':supported=hi<=Fraction(2,100)
    else:raise ValueError('未登记的判定')
    return 'SUPPORTED' if supported else 'NOT_SUPPORTED'


def joint(outcomes):
    if 'NOT_ESTIMABLE' in outcomes:return 'NOT_ESTIMABLE'
    if all(x=='SUPPORTED' for x in outcomes):return 'SUPPORTED'
    if all(x=='TIE_ZERO_DEGENERATE' for x in outcomes):return 'TIE_ZERO_DEGENERATE'
    return 'NOT_SUPPORTED'


def assess(roster,predictions):
    """传入 M3、M4、M5-adapted、M7 四组同输入的完整计划表，包括失败行。"""
    cases,tab=index_primary(roster,predictions)
    companies=sorted({x['company'] for x in cases.values()})
    draws=_samples(companies,SEED,DRAWS)
    sets={k:[u for u,r in cases.items() if r['supported']==(k=='control_acceptance')] for k in RATES}
    endpoints={}
    def val(m,u):
        return int(tab[m][u]['decision']=='accept')
    for m,rows in tab.items():
        endpoints[m]={}
        for k,ids in sets.items():
            fails=Counter(rows[u]['failure'] for u in ids if rows[u]['decision']=='failed')
            pairs=[(cases[u]['company'],val(m,u)) for u in ids] if len(ids)>sum(fails.values()) else []
            endpoints[m][k]=dict(_metric(pairs,companies,draws),denominator=len(ids),
                                 technical_failures=dict(fails),incomplete=bool(fails))
    def contrast(test,key,a,b):
        x,y=(endpoints[m][key] for m in (a,b))
        complete=not(x['incomplete'] or y['incomplete'])
        values=[(cases[u]['company'],val(a,u)-val(b,u),1) for u in sets[key]] if complete else []
        result,ci=pooled(values,companies,draws)
        verdict=classify(test,*ci,both_zero=(x['estimate']==y['estimate']==0))
        return dict(left=a,right=b,rate=key,units='fraction',denominator=len(sets[key]),
                    incomplete=not complete,decision=verdict,**result)
    h1={m:contrast('H1',RATES[0],'M5-adapted',m) for m in ('M3','M4')}
    h2={m:contrast('H2',RATES[1],m,'M5-adapted') for m in ('M3','M4')}
    cost=[]
    for u,row in cases.items():
        x,y=tab['M7'][u]['tokens'],tab['M4'][u]['tokens']
        if x is not None and y is not None:cost.append((row['company'],int(x),int(y)))
    missing=len(cases)-len(cost)
    token_ok=not missing and bool(cost)
    delta=[(g,x-y,1) for g,x,y in cost] if token_ok else []
    relative=[(g,y-x,y) for g,x,y in cost] if token_ok else []
    m7=sum(x for g,x,y in cost);m4=sum(y for g,x,y in cost)
    token=dict(known_pairs=len(cost),missing_pairs=missing,M7=m7 if token_ok else None,M4=m4 if token_ok else None,
               total_M7_minus_M4=pooled(delta,companies,draws,'total')[0],
               per_input_M7_minus_M4=pooled(delta,companies,draws)[0],
               saved_fraction=pooled(relative,companies,draws)[0],
               routed=_metric([(r['company'],r['decision']=='unverified') for r in tab['M5-adapted'].values()],
                              companies,draws),
               decision=('SUPPORTED' if m7<m4 else 'NOT_SUPPORTED') if token_ok else 'NOT_ESTIMABLE')
    h3={'tokens':token,'control':contrast('H3_control',RATES[1],'M7','M4'),
        'error':contrast('H3_error',RATES[0],'M7','M4')}
    return dict(scope=SCOPE,companies=len(companies),inputs=len(cases),seed=SEED,draws=DRAWS,confidence=.95,
                counts=dict(Counter(r['kind'] for r in cases.values())),endpoints=endpoints,
                hypotheses={key:dict(components=parts,decision=joint([v['decision'] for v in parts.values()]))
                            for key,parts in [('H1',h1),('H2',h2),('H3',h3)]})
