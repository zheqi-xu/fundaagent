"""Historical arm settings and accounting. No network implementation."""
import datetime as dt
from decimal import Decimal as D
MODEL='gpt-6.1-terra'
ARMS=('M3','M4','M4-R')

def medium(original,limit):
    b=dict(original)
    assert b.pop('temperature')==0 and b['reasoning']=={'effort':'none'}
    b.update(reasoning={'effort':'medium'},max_output_tokens=limit)
    assert not {'temperature','top_p','seed'} & set(b)
    return b


def utc(timestamp):
    return dt.datetime.fromtimestamp(timestamp,tz=dt.timezone.utc).isoformat()


def cost(row,batch):
    u=row['usage']
    x=u['input_tokens_details']
    y=x['cache_write_tokens_details']
    assert x['cache_write_tokens']==y['ttl_30m_tokens']+y['ttl_12h_tokens']
    t=dict(input=u['input_tokens'],cached=x['cached_tokens'],write30=y['ttl_30m_tokens'],
           write12=y['ttl_12h_tokens'],output=u['output_tokens'],reasoning=u['output_tokens_details']['reasoning_tokens'])
    t['ordinary']=t['input']-t['cached']-t['write30']-t['write12']
    t['total']=t['input']+t['output']
    assert min(t.values())>=0 and t['reasoning']<=t['output'] and t['input']<=272000 and t['total']==u['total_tokens']
    t['usd']=str((t['ordinary']+D('.05')*t['cached']+D('1.25')*t['write30']+D('2.5')*t['write12']+5*t['output'])/(2000000 if batch else 1000000))
    return t
