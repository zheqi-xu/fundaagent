"""R17 routing and scoring components, without archived verdicts or model calls."""
from collections import Counter,defaultdict
import csv, io
from base import blob,sha
import r17_secondary as secondary
import r17_hypotheses as hyp
from dev_metrics import _samples,_metric
TRACKS=('combined','primary','extension')
METHODS=('M1','M2','M3','M4','M4-R','M5-native','M5-adapted','M6','M7')

def add_routes(pred,owners):
    for k,(t,c) in owners.items():
        assert (k,'M7') not in pred
        first=pred[k,'M6' if t=='X' else 'M5-adapted']
        assert first['decision'] in hyp.STATES and not first['failure']
        use=first['decision']=='INSUFFICIENT'
        z=pred[k,'M4'] if use else first
        pred[k,'M7']=dict(decision=z['decision'],failure=z['failure'],tokens=z['tokens'] if use else 0,routed=use)


def make_table(links,pred):
    groups={}
    for scope in TRACKS:
        roster=[];cases=[];seen=set()
        for r in links:
            if (r['track'],r['section'],r['mode'])!=('S2','challenge','C'):continue
            if scope!='combined' and r['part']!=scope:continue
            q,k,c=r['q'],r['input'],r['control_input']
            if (q,k) in seen:continue
            seen.add((q,k))
            row=dict(hyp.SCOPE,cohort=scope,id=sha(blob([q,k])),company=r['company'],question_id=q,
                     kind=r['k'],supported=r['positive'],base_id=sha(blob([q,c])),input_sha256=k)
            roster.append(row)
            for m in hyp.METHODS:
                p=pred[k,m]
                cases.append(dict(row,method=m,decision=p['decision'],failure=p['failure'],tokens=p['tokens']))
        groups[scope]=hyp.assess(scope,roster,cases)
    return groups


def repeat_audit(mapping,answers,owners):
    triples=defaultdict(dict)
    for k,z in mapping.items():
        if z['namespace']!='repeat':continue
        u=z['case_id'];p=z['replicate']
        assert z['method']=='M4-R' and p not in triples[u]
        triples[u][p]=answers[k]['decision']
    assert len(triples)==100 and all(set(t)=={1,2,3} for t in triples.values())
    data=[];n=0
    for u,t in triples.items():
        valid=all(d in hyp.STATES for d in t.values())
        n+=int(valid)
        data.append((owners[u][1],valid and len(set(t.values()))==1))
    issuers=sorted({c for c,v in data})
    agreement=_metric(data if n else [],issuers,_samples(issuers,2417,1000))
    agreement['denominator']=100
    return dict(issued=300,groups=100,complete=n,incomplete=100-n,agreement=agreement,
        rule='All three new verdicts identical. Main run excluded. Incomplete triplets cannot count as agreements.')


def check_join(main,other):
    for scope,z in main.items():
        b=other['groups'][scope]['C']['challenge']
        assert z['inputs']==b['counts']['n'] and z['unique_inputs']==b['counts']['distinct_inputs']
        for method in hyp.METHODS:
            for metric in ('error_acceptance','control_acceptance'):
                x=z['endpoints'][method][metric];y=b['methods'][method][metric]
                assert all(x[k]==y[k] for k in ('estimate','numerator','denominator','valid_draws','ci95'))
        cost=z['hypotheses']['H3']['components']['tokens']
        if not cost['missing_pairs']:
            for m in ('M4','M7'):assert cost[m]==b['methods'][m]['tokens_total']['estimate']


def derive_envelope(links):
    issuers={}
    for x in links:
        firm=(x['track'],x['company'])
        assert issuers.setdefault(x['input'],firm)==firm
    return issuers


def export_links(links,pred):
    buf=io.StringIO(newline='')
    fields='track part mode question_id company evidence_packet input_id source_case section kind supported method decision failure tokens routed'.split()
    out=csv.DictWriter(buf,fieldnames=fields,lineterminator='\n');out.writeheader()
    for r in links:
        section=r['section']
        if section=='standard' and r['k'] in ('Period','Metric','Unit'):
            section='unit_statement' if r['k']=='Unit' else 'statement'
        for m in METHODS:
            if m=='M6' and r['track']!='X':continue
            d=pred[r['input'],m]
            out.writerow(dict(track=r['track'],part=r['part'],mode=r['mode'],question_id=r['q'],company=r['company'],
                  evidence_packet=r['control_input'],input_id=r['input'],source_case=r['uid'],section=section,
                  kind=r['k'],supported=r['positive'],method=m,decision=d['decision'],failure=d['failure'],
                  tokens=d['tokens'],routed=d.get('routed')))
    return buf.getvalue().encode()


def selftest():
    from r16_primary_tests import sample
    import r16_primary
    s0,old=sample();links=[];pred={}
    for r in s0:
        q=r['company']
        x=dict(part='primary',track='S2',mode='C',section='challenge',q=q,company=q,k=r['kind'],positive=r['supported'],
               input=r['input_sha256'],control_input='sha_'+q+'Control',uid=r['id'])
        links.extend([x,dict(x,q=q+'alias',part='extension')])
    for x in old:
        if x['method']!='M7':
            pred[x['input_sha256'],x['method']]=dict(decision=x['decision'],failure=None,tokens=x['tokens'])
    add_routes(pred,derive_envelope(links))
    main=make_table(links,pred)
    check_join(main,secondary.summarize(links,pred))
    assert main['primary']['hypotheses']==r16_primary.assess(s0,old)['hypotheses']
    assert main['combined']['unique_inputs']==9 and main['combined']['inputs']==18
    assert len(export_links(links,{(r['input'],m):dict(decision='SUPPORTED',failure=None,tokens=0)
           for r in links for m in METHODS}).splitlines())==145
    print('paired transfer, secondary metrics, distinct token counts and tagged exports passed')
