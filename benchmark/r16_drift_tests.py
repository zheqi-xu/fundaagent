"""Synthetic drift checks only."""
import unittest
from copy import deepcopy
import r16_drift as d

class Agreement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mapping=[]
        for i in range(100):
            for arm in d.ARMS:
                cls.mapping.append(dict(case_id=str(i),method=arm,custom_id=d.transport_id(str(i),arm),
                    original_decision='INSUFFICIENT',company='x' if i<10 else 'y',
                    namespace='drift',include_in_benchmark=False))

    def simulate(self,bad_first=0,bad_second=0):
        return {m['custom_id']:dict(decision='CONTRADICTED' if
            int(m['case_id'])<(bad_first if m['method']=='M3' else bad_second) else 'INSUFFICIENT')
                for m in self.mapping}

    def test_threshold_and_issuer_resampling(self):
        report=d.agreement(self.mapping,self.simulate(5,6))
        self.assertTrue(report['possible_drift'] and report['complete'])
        m3=report['methods']['M3']
        self.assertEqual(m3['status'],'NO_ALERT')
        self.assertEqual(m3['agreement']['ci95'],[.5,1.0])
        self.assertEqual(m3['agreement']['valid_draws'],1000)
        self.assertAlmostEqual(m3['agreement']['estimate'],.95)
        m4=report['methods']['M4']
        self.assertEqual(m4['status'],'POSSIBLE_DRIFT')
        self.assertEqual(m4['transitions']['INSUFFICIENT -> CONTRADICTED'],6)
        self.assertEqual(m4['agreement']['denominator'],100)
        self.assertFalse(d.agreement(self.mapping,self.simulate(5,5))['possible_drift'])

    def test_partial_and_failed(self):
        rows=self.simulate(5,0)
        del rows[d.transport_id('99','M3')]
        rows[d.transport_id('7','M4')]=dict(failure='parse',decision=None)
        report=d.agreement(self.mapping,rows)
        self.assertTrue(report['possible_drift'])
        self.assertFalse(report['complete'])
        for m in report['methods'].values():
            self.assertEqual(m['status'],'INCOMPLETE')
            self.assertEqual(m['agreement']['denominator'],99)
        self.assertEqual(report['methods']['M3']['technical_failures'],{'missing':1})
        self.assertEqual(report['methods']['M4']['technical_failures'],{'parse':1})
        self.assertEqual(report['methods']['M4']['agreement']['numerator'],99)

    def test_none_returned(self):
        report=d.agreement(self.mapping,{})
        self.assertFalse(report['complete'] or report['possible_drift'])
        for r in report['methods'].values():
            self.assertEqual(r['status'],'INCOMPLETE')
            self.assertIsNone(r['agreement']['estimate'])
            self.assertEqual(r['technical_failures'],dict(missing=100))

    def test_contamination_and_bad_states(self):
        for key,value in [('method','M4-R'),('company','other'),('namespace','test'),('include_in_benchmark',True)]:
            group=deepcopy(self.mapping);group[0][key]=value
            with self.assertRaises(ValueError):d.agreement(group,{})
        with self.assertRaises(ValueError):d.agreement(self.mapping,{'other':dict(decision='SUPPORTED')})
        with self.assertRaises(ValueError):d.agreement(self.mapping,{self.mapping[0]['custom_id']:dict(decision='true')})
        with self.assertRaises(ValueError):d.agreement(self.mapping,self.simulate()|{self.mapping[0]['custom_id']:dict(
            decision='INSUFFICIENT',failure='missing')})
