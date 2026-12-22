"""Cohort draw and agreement statistics. Historical archive omitted."""
from collections import Counter
from base import sha
from dev_metrics import _metric, _samples
from r4_prompts import STATES
from r13_render import require
ARMS = ('M3', 'M4')
SEED, DRAWS, SAMPLE_SIZE = 2417, 1000, 100

def rank(case_id):
    return sha(f'2417|drift|{case_id}'.encode('utf-8'))


def selected(ids):
    require(len(ids)==len(set(ids))==359,'需要完整的 359 个开发集 C 档 ID')
    return sorted(ids,key=lambda k:(rank(k),k))[:SAMPLE_SIZE]


def transport_id(case_id, arm):
    return sha(f'2417|drift-call|{arm}|{case_id}'.encode('utf-8'))


def unique(items):
    index={}
    for item in items:
        k=item['custom_id']
        require(k and k not in index,'缺失或重复的请求编号')
        index[k]=item
    return index


def agreement(mapping, decisions):
    """仅本批次最终、去重判定。三态逐一比对，不把无法核验与矛盾合并。"""
    expected=unique(mapping)
    require(len(expected)==200 and set(decisions)<=set(expected),'非漂移记录或不完整清单')
    sample={}
    for k,r in expected.items():
        uid=r['case_id'];arm=r['method']
        require(arm in ARMS and r['original_decision'] in STATES and r['namespace']=='drift'
                and r['include_in_benchmark'] is False and k==transport_id(uid,arm),'非法漂移条目')
        require(sample.setdefault(uid,r['company'])==r['company'],'跨方法公司不一致')
    require(len(sample)==SAMPLE_SIZE and set(expected)=={transport_id(i,m) for i in sample for m in ARMS},
            '缺少配对')
    companies=sorted(set(sample.values()))
    samples=_samples(companies,SEED,DRAWS)
    report={}
    for arm in ARMS:
        transitions=Counter(); failures=Counter(); pairs=[]
        for k,ref in expected.items():
            if ref['method']!=arm:continue
            d=decisions.get(k,{'failure':'missing'})
            if d.get('failure'):
                require(d.get('decision') is None,'技术失败不应附带判定')
                failures[d['failure']]+=1
                continue
            prev=ref['original_decision'];new=d.get('decision')
            require(new in STATES,'无效三态判定')
            transitions[prev+' -> '+new]+=1
            pairs.append((ref['company'],int(prev==new)))
        n=len(pairs)
        require(sum(failures.values())+n==SAMPLE_SIZE,'漂移分母不一致')
        hits=sum(y for _,y in pairs)
        alerted=n>0 and hits*100<95*n
        status='INCOMPLETE' if n<SAMPLE_SIZE else ('POSSIBLE_DRIFT' if alerted else 'NO_ALERT')
        report[arm]=dict(planned=SAMPLE_SIZE,valid=n,technical_failures=dict(failures),status=status,
            agreement=_metric(pairs,companies,samples),transitions=dict(transitions),below_95_observed=alerted)
    return dict(methods=report,possible_drift=any(x['below_95_observed'] for x in report.values()),
                complete=all(x['valid']==SAMPLE_SIZE for x in report.values()),
                seed=SEED,draws=DRAWS,confidence=.95,cluster='company',include_in_benchmark=False)
