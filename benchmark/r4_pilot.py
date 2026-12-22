"""Build and parse data structures only. No network implementation."""
from r4_prompts import FORMAT, messages, parse
MODEL='gpt-6.1-terra'

def body(inputs,probe=False):
    obj=dict(model=MODEL,input=inputs,temperature=0,reasoning={'effort':'none'},max_output_tokens=32 if probe else 256,store=False)
    if not probe:obj['text']={'format':FORMAT}
    return obj


def output(r):
    return ''.join(p['text'] for m in r.get('output',[]) for p in m.get('content',[]) if p.get('type')=='output_text')
