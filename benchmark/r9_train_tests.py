"""覆盖 R9 训练变体的显示规则，不依赖真实样本或模型。"""
import unittest
from decimal import Decimal
from r9_train import parse, variants

def fixture(kind=None, raw='0%', scenario='propagated'):
    y=int(kind is None)
    role='control' if y else scenario
    uid=str(kind)+role
    claim='[t1] The answer is '+raw+'. The cited amount is $'+str({None:4,'Unit':5,'Period':6,'Metric':7}[kind])+'.'
    val=raw[:-1]
    return (dict(id=uid,question_id='q',claim=claim,question='What percentage?',rows=[],claim_cited_row_ids=['t1']),
            dict(id=uid,y=y,source='tat',split='train',question_id='q',company_group_id='g',
                 scenario=role,error_type=kind,trace=dict(display=val if y else '0',wrong_display=val)))
class RenderTests(unittest.TestCase):
    def test_numeric_precision(self):
        out=parse('[t1, h2] The answer is -$0.03 million. The cited value is $6.')
        self.assertEqual(out,('The answer is -$0.03 million.',Decimal('-0.03'),(True,' million',2)))
    def test_zero_does_not_apply_to_statement_or_control(self):
        group=[fixture(None,'6%'),fixture('Unit','6%','statement_only'),fixture('Unit','-100%'),fixture('Period','-0%')]
        rows,exc,_=variants(group,None)
        self.assertEqual([x['reason'] for x in exc],['display_minus_100','display_zero'])
        self.assertEqual([q[0]['id'] for q in rows],[group[0][0]['id'],group[1][0]['id']])
    def test_multiple_reasons_single_input(self):
        group=[fixture(),fixture('Period','1%'),fixture('Metric','1%'),fixture('Unit','200%')]
        outputs,_,_=variants(group,None)
        fresh=[v for v in outputs if v[2]=='answer_only']
        self.assertEqual(len(fresh),3)
        self.assertEqual([v[0]['claim'] for v in fresh],['The answer is 0%.','The answer is 1%.','The answer is 200%.'])
        self.assertEqual(fresh[1][3],['Metric','Period'])
        self.assertTrue(all(v[4]==fresh[0][0]['id'] for v in fresh[1:]))
        self.assertTrue(all(v[0]['claim_cited_row_ids']==['t1'] for v in outputs))
    def test_no_partially_paired_templates(self):
        with self.assertRaises(AssertionError):variants([fixture(),fixture('Period','1.24%')],None)
    def test_decimal_variants(self):
        for a in ('0.0','0.00','-0.0','-100.0','-100.00'):
            self.assertEqual(parse('The answer is '+a+'%.')[1],Decimal(a))
if __name__=='__main__':unittest.main()
