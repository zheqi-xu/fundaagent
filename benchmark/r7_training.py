"""Training presentation helpers. Model loading and handoff records omitted."""
from collections import Counter

def short(packet):
    out={**packet,'rows':[]}
    docs={};blocks={};shortmap={};counter=Counter()
    for r in packet['rows']:
        d=docs.setdefault(r['doc'],'d'+str(len(docs)+1))
        block=blocks.setdefault((d,r['block_id']),'b'+str(len(blocks)+1))
        prefix={'paragraph':'p','row':'t','unit':'u','header':'h'}[r['kind']]
        counter[prefix]+=1
        rid=prefix+str(counter[prefix])
        shortmap[r['row_id']]=rid
        out['rows'].append(dict(r,doc=d,block_id=block,row_id=rid))
    out['claim_cited_row_ids']=[shortmap[k] for k in packet['claim_cited_row_ids']]
    return out,shortmap


def model_input(packet,legacy=False,full=False):
    # Keep row text untouched. The pinned packer adds [t3] etc. exactly once.
    ids=packet['claim_cited_row_ids']
    claim=('['+', '.join(ids)+'] ' if ids and not legacy else '')+packet['claim']
    if not (legacy or full):return dict(packet,claim=claim)
    # Bypass auto-shortening only for diagnostic comparisons. Same document priorities.
    rows=[]
    for row in packet['rows']:
        r=dict(row)
        rid=r.pop('row_id')
        r['cited']=rid in ids
        if full:r['display']=rid
        rows.append(r)
    return dict(claim=claim,question=packet['question'],rows=rows)
