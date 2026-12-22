"""Parse an existing response in memory. No external I/O."""
from r5_api import MODEL, cost, utc
import r4_pilot as p

def parse_reply(r,arm):
    obj=(r.get('response') or {}).get('body') or {}
    use=cost(obj,True) if obj.get('usage') else None
    fail=decision=reason=None
    if not r:fail='missing'
    elif r.get('error') or (r.get('response') or {}).get('status_code')!=200:fail='http_error'
    elif obj.get('model')!=MODEL:fail='model_mismatch'
    elif (obj.get('reasoning') or {}).get('effort')!=('medium' if arm=='M4-R' else 'none') or (arm!='M4-R' and obj.get('temperature')!=0):fail='settings_mismatch'
    elif obj.get('status')!='completed':fail='incomplete'
    elif any(o.get('type')=='refusal' for m in obj.get('output',[]) for o in m.get('content',[])):fail='refusal'
    else:
        try:
            parsed=p.parse(p.output(obj))
            decision=parsed['decision'];reason=parsed['reason']
        except (KeyError,ValueError,TypeError):fail='parse'
    return dict(failure=fail,decision=decision,reason=reason,usage=use,tokens=use['total'] if use else None,
        model=obj.get('model'),utc=utc(obj['created_at']) if obj.get('created_at') else '',
        effort=(obj.get('reasoning') or {}).get('effort'),temperature=obj.get('temperature'),top_p=obj.get('top_p'))
