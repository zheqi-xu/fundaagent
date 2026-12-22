"""修订 16。沿用统一 X 派发路径，仅在内存中核对输入，不作预测或筛题。"""
import json
import re
from collections import defaultdict
from base import blob, sha
from r13_dispatch import prepare
from r13_render import held_id, packed, require
from r5_batch import make
from x_development import _digest, _excerpt

ARMS = ('M3', 'M4', 'M4-R')
PINS = {
    'r13_x.py': 'ac8c9abfed7e5508b57be829d0b47c843a5e4accddc8707d9c3c9f5adc5fc8ac',
    'r13_dispatch.py': 'd132cef080759411861e2c8109cade0752ed2f33772f58427776169b2bf69db5',
    'r13_render.py': '7bbd3b9ba929accbcfabc12d88ac4aa0dc50d73f197ac709cb5bd5f58049d81b',
    'x_development.py': '1402d4d18d91272cda4aed54d0479d474bd787eac08532eec16eae4d5688f005',
    'r5_batch.py': '7dd80c8856860d538d4c9580b22cc8a3434d065f2930b7451e94a1aaf725dae9',
    'r5_api.py': '7ae0ea42d058039b7166278efc4a7da6deb6f809038425ae351bc53ef49de5b2',
    'r4_pilot.py': 'a33b668ef616ee825d8f92600670ecf33e542076a84184e8e7a2325bcd7e77b0',
    'r4_prompts.py': '46ea5ba63018826ea26d9efa94231bcf74b7bb64c4a5c642257fde87c14181a0',
}


def expected_x(source):
    """从原可见片段独立构造预期字节。不得加入故障标签、算式或全文。"""
    refs = source['citations']
    facts = source['facts']
    require(refs and refs == sorted(facts) == [e['id'] for e in source['evidence']],
            'X source or citation coverage mismatch')
    evidence = []
    for item in source['evidence']:
        ref = item['id']
        fact = facts[ref]
        require(_digest(fact)[:16] == ref and item['text'] == _excerpt(fact),
                'X original excerpt mismatch')
        require(re.fullmatch('[a-f0-9]{64}', fact['source_sha256']), 'X source digest absent')
        parts = [item['text']]
        if fact['market'] == 'US':
            parts += ["SEC filing, CIK {cik}, filed {filed}: {filing_url}".format(**fact),
                      'Company Facts: '+fact['url']]
        else:
            require(fact['market'] == 'CN', 'X unexpected evidence market')
        parts.append('Source SHA-256: '+fact['source_sha256'])
        evidence.append(dict(id=ref, text='\n'.join(parts)))
    return dict(claim=source['claim'], question=source['question'], evidence=evidence,
                assertion={k:source['assertion'][k] for k in ('value','unit')},
                citations=list(refs))


def verify_x(projections, calls):
    """无标签端只接收预期公开投影和各方法请求，不接收审计侧表或答案。"""
    expected = {}
    for v in projections:
        digest = held_id(v)
        require(digest not in expected, 'X duplicate visible packet')
        expected[digest] = v
    require(expected, 'X empty scope')
    seen = set()
    bodies = set()
    ids = set()
    for arm, call in calls:
        require(arm in ARMS, 'X unexpected arm')
        data = json.loads(call['body']['input'][1]['content'].split('\n\n',1)[1])
        digest = held_id(data)
        require(digest in expected and packed(data) == packed(expected[digest]),
                'X altered public evidence or extra fields')
        require((digest,arm) not in seen and call['custom_id'] not in ids, 'X repeated request')
        require(packed(call) == packed(make(dict(id=digest,visible=data),arm)),
                'X body, prompt, model settings or transport ID drift')
        seen.add((digest,arm))
        ids.add(call['custom_id'])
        bodies.add(sha(packed(call['body'])))
    require(len(seen) == len(bodies) == len(expected)*len(ARMS), 'X incomplete request set')
    return dict(unique_inputs=len(expected), serializations=len(seen),
                evidence_rows=sum(len(v['evidence']) for v in expected.values()),
                input_sha256=sha(blob(sorted(('X','X-single',h) for h in expected))),
                bodies_sha256=sha(blob(sorted(bodies))), code_sha256=sha(blob(PINS)))
