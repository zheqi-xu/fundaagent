"""For the label custodian only. In-memory probability-to-decision bridge, no I/O.
Inputs already restricted to a registered cohort/variant. Record keys are unique.
cohort[id] = (question_key, anonymous_company_group, binary_label).
probabilities[seed][id] = unrounded score for the given variant.
comparators[method][id] = SUPPORTED/CONTRADICTED/INSUFFICIENT only where
the original question, evidence and rendering are aligned by the custodian.
An absent decision denotes missing/unaligned, never an implicit rejection.
"""
from numbers import Real
import numpy as np
from compare import DECISIONS,_rates
from metrics import bootstrap_indices,estimate
from h2_preregistered import SEEDS

CUT={2417:.45,2418:.56,2419:.47}
KEYS=('error_release_rate','control_release_rate')
def _rate_summary(y,c,mat):
    # Every column uses the same draw, including the three-seed mean.
    def counts(i):
        return np.array([[_rates(y[i],col[i])[key] for key in KEYS] for col in mat])
    obs=counts(np.arange(len(y)))
    rep=np.stack([counts(i) for i in bootstrap_indices(c,2417)])
    support=[len(set(c[~y])),len(set(c[y]))]
    def score(v,b):
        return {k:estimate(v[j],b[:,j],support[j]) for j,k in enumerate(KEYS)}
    a=[score(v,rep[:,i]) for i,v in enumerate(obs)]
    if len(mat)==1:return a[0]
    summary=score(obs.mean(0),rep.mean(1))
    for j,key in enumerate(KEYS):
        if np.isfinite(obs[:,j]).all():
            summary[key].update(minimum=float(obs[:,j].min()), maximum=float(obs[:,j].max()))
    return dict(per_seed=dict(zip(SEEDS,a)),mean=summary)
def release(cohort,probabilities,comparators=None):
    """Compute full-cohort H2 rates and separately H2 vs each comparator on common coverage."""
    if not cohort or set(probabilities)!=set(SEEDS):raise ValueError('Missing cohort or seed')
    for sid,(question,company,truth) in cohort.items():
        if truth not in (0,1) or not all(isinstance(x,str) and x.strip() for x in [sid,question,company]):
            raise ValueError('Invalid cohort')
    def part(comp=None):
        valid=[];missing={s:0 for s in SEEDS};unmatched=0
        for sid in sorted(cohort):
            ok=True
            for seed in SEEDS:
                x=probabilities[seed].get(sid)
                if x is None:missing[seed]+=1;ok=False
                elif isinstance(x,bool) or not isinstance(x,Real) or not np.isfinite(x) or not 0<=x<=1:
                    raise ValueError('Invalid probability')
            if comp is not None:
                if comp.get(sid) is None:unmatched+=1;ok=False
                elif comp[sid] not in DECISIONS:raise ValueError('Invalid three-state decision')
            if ok:valid.append(sid)
        total=len(cohort)
        result=dict(eligible_records=total,eligible_questions=len({v[0] for v in cohort.values()}),
                common_records=len(valid),common_questions=len({cohort[s][0] for s in valid}),outside_common=total-len(valid),
                missing_seed_records=missing,missing_or_unaligned_comparator=unmatched)
        if any(missing.values()) or not valid:
            return dict(**result,status='INCOMPLETE')
        y=np.array([cohort[s][2] for s in valid],bool);c=np.array([cohort[s][1] for s in valid])
        result.update(status='OK',error_denominator=int((~y).sum()),control_denominator=int(y.sum()),companies=len(set(c)))
        mat=[np.array([probabilities[seed][s]>=CUT[seed] for s in valid],int) for seed in SEEDS]
        result['H2']=_rate_summary(y,c,mat)
        if comp is not None:
            x=np.array([DECISIONS[comp[s]] for s in valid])
            result['comparator']=_rate_summary(y,c,[x])
            result['insufficient']=int(sum(x==-1))
        return result
    return dict(standalone=part(),aligned={k:part(d) for k,d in (comparators or {}).items()})

if __name__=='__main__':
    fake={'a':('q','A',1),'b':('q','A',0),'c':('r','B',0),'d':('r','B',1)}
    pp={s:{'a':CUT[s],'b':.1,'c':.99,'d':.4} for s in SEEDS}
    out=release(fake,pp,{'toy':{'a':'SUPPORTED','b':'INSUFFICIENT','c':'CONTRADICTED'}})
    r=out['aligned']['toy']
    assert r['error_denominator']==2 and r['control_denominator']==1 and r['outside_common']==1
    assert r['insufficient']==1 and r['comparator']['error_release_rate']['value']==0.
    assert r['H2']['mean']['control_release_rate']['value']==1.
    assert r['H2']['mean']['control_release_rate']['ci95'] is None
    assert out['standalone']['H2']['mean']['control_release_rate']['value']==.5
    del pp[2419]['a']
    assert release(fake,pp)['standalone']['status']=='INCOMPLETE'
    print('Synthetic release checks passed')
