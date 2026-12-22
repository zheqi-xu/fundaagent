"""Construct an in-memory dictionary. This module never sends a request."""
from base import sha, blob
from r5_api import ARMS, medium
import r4_pilot as p

def make(r,arm):
    assert arm in ARMS
    b=p.body(p.messages(r['visible'],'M4' if arm=='M4-R' else arm))
    if arm=='M4-R':b=medium(b,2048)
    return dict(custom_id=sha(blob([arm,r['id']])),method='POST',url='/v1/responses',body=b)
