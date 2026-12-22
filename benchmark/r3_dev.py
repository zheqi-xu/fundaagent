"""Optional status mapping only. The external reviewer is not distributed."""
import m5_adapter as original

def native(v):
    original_claim,n=original._run_original(original._load(),v)
    action={'VERIFIED':'accept','CONFIRMED_CONFLICT':'reject','INSUFFICIENT_EVIDENCE':'unverified',
            'NOT_APPLICABLE':'unverified'}[n['status']]
    assert (action=='accept')==n['accepted']
    return dict(decision=action,reason=n['status'],released=n['accepted'],
                checks={k:f['status'] for k,f in n['field_checks'].items()})
