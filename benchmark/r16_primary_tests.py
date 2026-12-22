"""只使用内存构造样例，不从磁盘读取试题或判定。"""
from fractions import Fraction as F
from unittest import TestCase, main
from r16_primary import SCOPE,METHODS,assess,classify,pooled,joint
from dev_metrics import _samples,_metric

def sample():
    roster=[];results=[]
    for company in ['A','B','C']:
        for kind in ['Control','Period','Metric']:
            uid=company+kind
            x=dict(**SCOPE,id=uid,input_sha256='sha_'+uid,company=company,base_id=company+'-packet',
                   kind=kind,supported=kind=='Control')
            roster.append(x)
            for m in METHODS:
                if m=='M5-adapted' and kind=='Control':
                    d='INSUFFICIENT'
                elif kind=='Control' or m in ('M3','M4') and kind=='Period':
                    d='SUPPORTED'
                else:
                    d='CONTRADICTED'
                tok=10 if m in ('M3','M4') or (m=='M7' and kind=='Control') else 0
                results.append(dict(x,method=m,decision=d,tokens=tok))
    return roster,results


class Primary(TestCase):
    def test_hypotheses_and_denominators(self):
        r=assess(*sample())
        self.assertEqual(set(r['hypotheses']),{'H1','H2','H3'})
        self.assertTrue(all(x['decision']=='SUPPORTED' for x in r['hypotheses'].values()))
        self.assertEqual(r['endpoints']['M3']['control_acceptance']['denominator'],3)
        self.assertEqual(r['endpoints']['M3']['error_acceptance']['denominator'],6)
        self.assertEqual(r['hypotheses']['H1']['components']['M3']['ci95'],[-.5,-.5])
        cost=r['hypotheses']['H3']['components']['tokens']
        self.assertEqual((cost['M7'],cost['M4']),(30,90))
        self.assertEqual(cost['saved_fraction']['estimate'],2/3)
        self.assertEqual(cost['total_M7_minus_M4']['estimate'],-60)
        self.assertEqual(cost['per_input_M7_minus_M4']['estimate'],-60/9)
        self.assertEqual(cost['routed']['estimate'],1/3)
    def test_zeros_and_partial(self):
        plan,rows=sample()
        for x in rows:
            if x['method']=='M3' and x['kind']=='Period':x['decision']='CONTRADICTED'
        h=assess(plan,rows)['hypotheses']['H1']
        self.assertEqual(h['decision'],'NOT_SUPPORTED')
        self.assertEqual(h['components']['M3']['decision'],'TIE_ZERO_DEGENERATE')
        self.assertEqual(h['components']['M3']['ci95'],[0,0])
        for x in rows:
            if x['method']=='M4' and x['kind']=='Period':x['decision']='CONTRADICTED'
        self.assertEqual(assess(plan,rows)['hypotheses']['H1']['decision'],'TIE_ZERO_DEGENERATE')
    def test_exact_inequalities(self):
        self.assertEqual(classify('H1',-1,0),'NOT_SUPPORTED')
        self.assertEqual(classify('H2',0,1),'NOT_SUPPORTED')
        self.assertEqual(classify('H3_control',F(-5,100),1),'NOT_SUPPORTED')
        self.assertEqual(classify('H3_control',F(-49999,1000000),1),'SUPPORTED')
        self.assertEqual(classify('H3_error',-1,F(2,100)),'SUPPORTED')
        self.assertEqual(classify('H3_error',-1,F(20001,1000000)),'NOT_SUPPORTED')
        self.assertEqual(joint(['SUPPORTED','NOT_SUPPORTED','SUPPORTED']),'NOT_SUPPORTED')
    def test_failure_is_not_abstention_or_zero_tie(self):
        plan,rows=sample()
        rows[4].update(decision=None,failure='timeout')
        r=assess(plan,rows)
        self.assertEqual(r['hypotheses']['H1']['decision'],'NOT_ESTIMABLE')
        self.assertEqual(r['hypotheses']['H1']['components']['M3']['ci95'],[None,None])
        self.assertEqual(r['hypotheses']['H1']['components']['M4']['decision'],'SUPPORTED')
        self.assertEqual(r['endpoints']['M3']['error_acceptance']['denominator'],6)
        self.assertTrue(r['endpoints']['M3']['error_acceptance']['incomplete'])
        for x in rows:
            if x['method']=='M3' and not x['supported']:x.update(decision=None,failure='missing')
        self.assertIsNone(assess(plan,rows)['endpoints']['M3']['error_acceptance']['estimate'])
    def test_missing_usage(self):
        plan,rows=sample()
        rows[5]['tokens']=None
        h=assess(plan,rows)['hypotheses']['H3']
        self.assertEqual(h['decision'],'NOT_ESTIMABLE')
        self.assertIsNone(h['components']['tokens']['M4'])
    def test_no_token_savings(self):
        plan,rows=sample()
        for x in rows:
            if x['method']=='M5-adapted':x['decision']='INSUFFICIENT'
            if x['method']=='M7':
                x.update(tokens=10,decision='CONTRADICTED' if x['kind']=='Metric' else 'SUPPORTED')
        h=assess(plan,rows)['hypotheses']['H3']
        self.assertEqual(h['decision'],'NOT_SUPPORTED')
        self.assertEqual(h['components']['tokens']['saved_fraction']['estimate'],0)
    def test_no_contamination(self):
        for field,value in [('track','S1'),('cohort','extension'),('render','B'),('kind','Unit'),
                ('group','standard'),('namespace','drift'),('namespace','repeat'),('kind','Arithmetic')]:
            plan,rows=sample()
            plan[1][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):assess(plan,rows)
    def test_misaligned_duplicates_bad_route(self):
        p,r=sample()
        for bad in (r[:-1],r+r[:1],[dict(r[0],input_sha256='drift')]+r[1:]):
            with self.assertRaises(ValueError):assess(p,bad)
        with self.assertRaises(ValueError):assess(p+[p[0]],r)
        with self.assertRaises(ValueError):assess(p[1:],r[4:])
        r[3]['tokens']=0
        with self.assertRaises(ValueError):assess(p,r)
    def test_cluster_matches_existing_engine(self):
        vals=[('A',1),('B',-1),('B',0),('B',-1),('C',1)]
        co=list('ABCD')
        draws=_samples(co,2417,1000)
        ref=_metric(vals,co,draws)
        est,_=pooled([(c,x,1) for c,x in vals],co,draws)
        self.assertEqual(est['valid_draws'],ref['valid_draws'])
        self.assertEqual(est['estimate'],ref['estimate'])
        for a,b in zip(est['ci95'],ref['ci95']):self.assertAlmostEqual(a,b)
        self.assertEqual(assess(*sample()),assess(*sample()))
    def test_empty_and_unequal_issuer_counts(self):
        r=assess([],[])
        self.assertTrue(all(h['decision']=='NOT_ESTIMABLE' for h in r['hypotheses'].values()))
        p,rows=sample()
        r=assess(p[:-1],rows[:-4])
        self.assertEqual(r['hypotheses']['H1']['components']['M4']['estimate'],-3/5)
        self.assertEqual(r['endpoints']['M4']['control_acceptance']['denominator'],3)

if __name__=='__main__':main()
