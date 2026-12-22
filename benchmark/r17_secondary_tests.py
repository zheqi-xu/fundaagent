"""纯内存 R17 合成测试，不打开任何实验文件。"""
import json
from r17_secondary import summarize
from dev_metrics import _metric,_samples

def test():
    links=[]
    pred={}
    def item(part,q,g,m,s,k,h,c,d,fail=None,pay=20):
        track={'S1':'S1','X':'X'}.get(part,'S2')
        links.append(dict(part=part,q=q,company=g,track=track,mode=m,section=s,k=k,positive=k=='Control',
                          input=h,control_input=c))
        p=dict(decision=d,failure=fail,tokens=pay)
        pred[h,'M4']=p
        pred[h,'M7']=dict(p,tokens=0 if d=='SUPPORTED' else pay,routed=d!='SUPPORTED')
    for part,num in [('primary','Q1'),('extension','Q2')]:
        item(part,num,'A','C','challenge','Control','a','a','SUPPORTED')
        for kind in ('Period','Metric'):
            item(part,num,'A','C','challenge',kind,'b','a','INSUFFICIENT')
    item('extension','Q3','B','C','challenge','Control','c','c','SUPPORTED')
    item('extension','Q3','B','C','challenge','Period','d','c','CONTRADICTED')
    item('extension','Q3','B','C','challenge','Control','e','e','INSUFFICIENT')
    item('extension','Q3','B','C','challenge','Metric','f','e','SUPPORTED')
    item('extension','Q3','B','C','standard','Control','c','c','SUPPORTED')
    item('extension','Q3','B','C','standard','Arithmetic','d','c','CONTRADICTED')
    item('S1','Q4','C','B','standard','Control','g','g','CONTRADICTED')
    item('S1','Q4','C','B','standard','Period','h','g',None,'http_error',None)
    item('S1','Q4','C','B','standard','Unit','i','g','SUPPORTED')
    item('X','Q5','D','X-single','X','Control','j','j','SUPPORTED')
    item('X','Q5','D','X-single','X','Missing','k','j','SUPPORTED')
    item('X','Q5','D','X-single','X','Scope','l','j',None,'missing',None)
    item('X','Q6','E','X-single','X','Control','m','m','CONTRADICTED')
    item('X','Q6','E','X-single','X','Period','n','m','INSUFFICIENT')
    obj=summarize(links,pred)
    json.dumps(obj,allow_nan=False)
    a=obj['groups']
    b=a['combined']['C']['challenge']
    metrics=b['methods']['M7']
    assert b['counts']['pairs']==4 and b['counts']['distinct_inputs']==6 and b['counts']['questions']==3
    assert metrics['error_acceptance']['estimate']==.25
    assert metrics['control_acceptance']['estimate']==.75
    assert metrics['recall']['estimate']==.25
    assert metrics['unverified_rate']['estimate']==3/8
    assert metrics['routed']['estimate']==.5
    assert metrics['paired_accuracy']['estimate']==.75
    assert metrics['strict_paired_accuracy']['estimate']==.25
    assert metrics['tokens_total']['estimate']==60 and metrics['M7_minus_M4_tokens']['estimate']==-60
    assert metrics['saved_fraction']['estimate']==.5
    assert b['by_kind']['Metric']['counts']['pairs']==3 and b['by_kind']['Period']['counts']['n_controls']==3
    assert b['by_kind']['Period']['methods']['M4']['paired_accuracy']['estimate']==1
    assert a['primary']['C']['challenge']['counts']['n_errors']==1
    assert a['extension']['C']['standard']['counts']['n_errors']==1
    assert a['S1']['B']['statement']['methods']['M4']['error_acceptance']['estimate'] is None
    assert a['S1']['B']['unit_statement']['methods']['M4']['false_rejection_rate']['estimate']==1
    x=a['X']['X-single']['X']['methods']['M7']
    assert x['missing_acceptance']['estimate']==1
    assert x['tokens_total']['estimate'] is None and x['tokens_per_claim']['estimate'] is None
    assert x['error_acceptance']['estimate']==1/3 and x['paired_accuracy']['failures']==1
    draw=_samples(['A','B'],2417,1000)
    reference=_metric([('A',0),('A',0),('B',0),('B',1)],['A','B'],draw)
    assert all(metrics['error_acceptance'][key]==value for key,value in reference.items())
    try:
        summarize(links+[dict(links[0],positive=False,k='Period')],pred)
    except ValueError:pass
    else:raise AssertionError('同题正误碰撞未拦截')
    print('R17 secondary synthetic tests passed')

if __name__=='__main__':
    test()
