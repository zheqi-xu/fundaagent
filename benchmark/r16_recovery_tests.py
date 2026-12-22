"""仅使用内存构造的假批次和临时锁。不导入真实批次控制器，不读取任何原始数据。"""
from dataclasses import replace
import json
import tempfile
import unittest

import r16_recovery as r


def request(k):
    return (' {"custom_id": "' + k + '", "body": {"sample":true}} \r\n').encode()


def good(k, decision='SUPPORTED'):
    return dict(custom_id=k, response=dict(status_code=200, body=dict(decision=decision)))


def bad(k, code):
    return dict(custom_id=k, error=dict(code=code), response=None)


def parse(k, row):
    return row['response']['body']


def sample(job='a', ids='xyz', out=(), err=(), state='cancelled', retry=False, when=10):
    start = 20 if retry else 1
    ref = dict(id=job, input_file_id='src'+job, created_at=start)
    counts = dict(total=len(ids), completed=len(out), failed=sum(x['error']['code'] not in r.SKIPPED for x in err))
    end = dict(**ref, status=state, request_counts=counts)
    cancel = None
    if state == 'cancelled':
        cancel = start+2
        end['cancelled_at'] = start+3
    if state == 'expired':
        end['expired_at'] = start+5
    files = {}
    for k, lines in [('output_file_id',out),('error_file_id',err)]:
        if not lines:
            continue
        end[k] = k+job
        raw = b''.join(json.dumps(x).encode()+b'\n' for x in lines)
        files[end[k]] = r.Receipt(job, when, raw, r.digest(raw))
    raw = b''.join(request(i) for i in ids)
    return r.Batch(ref, end, raw, r.digest(raw), files, cancel, retry)


def reserve(path, original, **overrides):
    _, log = r.plan([original])
    budget = dict(actual_usd='2.55', reserve_usd='5', total_usd='7.55', projected_usd='21',
                  increment_reserve_usd='0.01', retry_payload_sha256=log['sha256'])
    budget.update(overrides)
    return r.reserve_once(path,[original],confirmed_sha256=log['sha256'],budget=budget,at=15)


class Recovery(unittest.TestCase):
    def setUp(self):
        self.orig = sample(out=[good('x')], err=[bad('y','bad_input'),bad('z','batch_cancelled')])

    def test_in_progress_cancel_once_wait_until_terminal(self):
        a = dict(self.orig.final, status='in_progress')
        self.assertEqual(r.next_step(a),'cancel_then_wait')
        self.assertEqual(r.next_step(a,cancel_requested=True),'wait')
        a['request_counts'] = dict(total=3,completed=1,failed=0)
        self.assertEqual(r.next_step(a),'wait')
        self.assertEqual(r.next_step(a,timed_out=True),'cancel_then_wait')
        for state in ['cancelling','finalizing']:
            f = dict(a,status=state)
            self.assertEqual(r.next_step(f,timed_out=True),'wait')
            with self.assertRaises(ValueError):
                r.plan([replace(self.orig,final=f)])
        self.assertEqual(r.next_step(self.orig.final),'download_and_reconcile')
        for b in [replace(self.orig,cancel_requested_at=None),
                  replace(self.orig,final=dict(self.orig.final,cancelled_at=None))]:
            with self.assertRaises(ValueError):
                r.plan([b])

    def test_negative_and_unknown_count(self):
        for field,value in [('failed',-1),('total',4),('completed',0),('completed',True),('failed',0)]:
            badcounts = dict(self.orig.final['request_counts'], **{field:value})
            with self.subTest(field=field),self.assertRaises(ValueError):
                r.plan([replace(self.orig, final=dict(self.orig.final, request_counts=badcounts))])

    def test_terminal_receipt_binding(self):
        orig = self.orig
        for name,receipt in orig.files.items():
            for invalid in [replace(receipt,batch_id='other'),replace(receipt,sha256='wrong'),
                            replace(receipt,downloaded_at=0),None]:
                files = dict(orig.files)
                if invalid is None: del files[name]
                else: files[name]=invalid
                with self.subTest(name=name),self.assertRaises(ValueError):
                    r.plan([replace(orig,files=files)])
        with self.assertRaises(ValueError):
            r.plan([replace(orig,sha256='bad')])

    def test_skip_only_unexecuted_and_missing(self):
        self.assertEqual(r.plan([self.orig])[0],request('z'))
        expired = sample('b','123',[good('3','invalid')],[bad('1','batch_expired')],'expired')
        raw, audit = r.plan([self.orig,expired])
        self.assertEqual(raw,request('z')+request('1')+request('2'))
        self.assertEqual(audit['originals']['b']['missing_ids'],['1','2'])
        self.assertEqual(audit['count'],3)
        self.assertEqual(audit['sha256'],r.digest(raw))

    def test_no_id_guess_or_key_collision(self):
        for b in [sample(out=[good('x'),good('x')]),sample(out=[good('x')],err=[bad('x','invalid')]),
                  sample(out=[good('foreign')]),sample(ids='xyy'),sample(state='completed'),sample(state='failed'),
                  sample(err=[dict(bad('z','batch_cancelled'),usage={'input_tokens':1})])]:
            with self.assertRaises(ValueError): r.plan([b])
        with self.assertRaises(ValueError):r.plan([self.orig,self.orig])
        with self.assertRaises(ValueError):r.plan([self.orig,sample('other')])

    def test_explicit_errors_are_technical_never_retry(self):
        x = sample(out=[good('y','INSUFFICIENT'),good('x','invalid')],err=[bad('z','invalid_request')],state='completed')
        self.assertEqual(r.plan([x])[0],b'')
        scored = r.finalize([x],parse)
        self.assertEqual(scored['decisions'],{'y':'INSUFFICIENT'})
        self.assertEqual(scored['audit']['technical_failures'],{'x':'invalid_decision','z':'http_or_provider_error'})
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(ValueError):
            reserve(folder,x)

    def test_budget_lock_and_retry_binding(self):
        with tempfile.TemporaryDirectory() as folder:
            for amount in ('65.001','81','7.54'):
                with self.assertRaises(ValueError):reserve(folder,self.orig,projected_usd=amount)
            with self.assertRaises(ValueError):reserve(folder,self.orig,retry_payload_sha256='unrelated')
            raw,lock = reserve(folder,self.orig)
            self.assertEqual(raw,request('z'))
            with self.assertRaises(FileExistsError):reserve(folder,self.orig)
            retry=sample('b','z',[good('z')],state='completed',retry=True,when=30)
            changed=raw.replace(b'\r\n',b'\n')
            with self.assertRaises(ValueError):
                r.finalize([self.orig],parse,retry=replace(retry,payload=changed,sha256=r.digest(changed)),lock=lock)
            with self.assertRaises(ValueError):r.finalize([self.orig],parse)
            with self.assertRaises(ValueError):r.plan([retry])
            out=r.finalize([self.orig],parse,retry=retry,lock=lock)
            self.assertEqual(out['audit']['planned'],3)
            self.assertEqual(out['audit']['valid'],2)
            self.assertEqual(out['audit']['retry_id'],'b')
            self.assertEqual(out['audit']['technical_failures'],{'y':'http_or_provider_error'})

    def test_retry_exhausted(self):
        with tempfile.TemporaryDirectory() as folder:
            _,lock=reserve(folder,self.orig)
        retry=sample('b','z',err=[bad('z','batch_expired')],state='expired',retry=True,when=32)
        out=r.finalize([self.orig],parse,retry=retry,lock=lock)
        self.assertEqual(out['audit']['planned'],3)
        self.assertEqual(out['audit']['technical_failures']['z'],'missing_after_retry')
        self.assertNotIn('z',out['decisions'])

    def test_first_download_and_duplicate_retention(self):
        with tempfile.TemporaryDirectory() as folder:
            _,lock=reserve(folder,self.orig)
        retry=sample('b','z',[good('z')],state='completed',retry=True,when=30)
        for when,decision in [(25,'CONTRADICTED'),(35,'SUPPORTED')]:
            later=sample(out=[good('x'),good('z','CONTRADICTED')],err=[bad('y','bad_input')],when=when)
            out=r.finalize([self.orig],parse,retry=retry,lock=lock,late=[later])
            self.assertEqual(out['decisions']['z'],decision)
            self.assertEqual(out['winners']['z']['downloaded_at'],min(when,30))
            self.assertEqual(len([d for d in out['duplicates'] if d['row']['custom_id']=='z']),1)
            self.assertEqual(out['audit']['duplicate_count'],1)
            self.assertEqual(out['audit']['redownload_count'],2)
            self.assertEqual(out['audit']['selected']['z']['batch_id'],'a' if when<30 else 'b')
        with self.assertRaises(ValueError):
            r.finalize([self.orig],parse,retry=retry,lock=lock,late=[sample(out=[good('z')],when=30)])
        with self.assertRaises(ValueError):
            r.finalize([self.orig],parse,retry=retry,lock=lock,late=[sample(out=[good('z')],when=18)])


if __name__=='__main__':
    unittest.main()
