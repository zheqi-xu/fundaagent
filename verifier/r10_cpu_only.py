"""R10 input validation and deduplication, isolated from local transfer and run controls."""
import hashlib, json, time
import numpy as np
from evidence import Encoder
from formal_data import require

def strict(pairs):
    d=dict(pairs)
    require(len(pairs)==len(d),'duplicate json keys')
    return d

def text(x):return isinstance(x,str) and x.strip()!=''

def schema(x):
    require(isinstance(x,dict) and set(x)=={'id','question','claim','claim_cited_row_ids','rows'},'input field whitelist')
    require(text(x['id']) and text(x['claim']) and isinstance(x['question'],str),'string fields')
    refs=x['claim_cited_row_ids']
    require(isinstance(refs,list) and all(text(k) for k in refs),'visible references')
    require(isinstance(x['rows'],list),'rows array')
    for r in x['rows']:
        require(isinstance(r,dict) and set(r)=={'row_id','doc','block_id','text','kind'},'row field whitelist')
        require(text(r['row_id']) and isinstance(r['text'],str) and isinstance(r['kind'],str),'row fields')
        require(all(type(r[k]) in (str,int,type(None)) for k in ['doc','block_id']),'metadata')
    if not x['question']:
        require(not x['rows'] and not refs,'ambiguous input')
        return 'claim_only'
    require(text(x['question']),'blank question')
    return 'full'

def read_input(file,digest,count):
    require(file.is_file() and not file.is_symlink() and file.suffix.lower()=='.jsonl','input format')
    with file.open('rb') as f:
        require(hashlib.file_digest(f,'sha256').hexdigest()==digest,'handoff hash')
        f.seek(0)
        ix=set();raw=[]
        for line in f:
            x=json.loads(line,object_pairs_hook=strict)
            view=schema(x)
            require(x['id'] not in ix,'duplicate identifier')
            ix.add(x['id'])
            raw.append((x,view))
        require(len(raw)==count and count>0,'row count')
        f.seek(0)
        require(hashlib.file_digest(f,'sha256').hexdigest()==digest,'concurrent modification')
    return raw

def encode(raw):
    enc=Encoder()
    table={};index={};ordered=[];detail={};all_inputs=hashlib.sha256()
    begin=time.perf_counter()
    for x,v in raw:
        key=x['id']
        seq=tuple(enc.pack(x,v)[0])
        require(1<len(seq)<=512 and seq[0]==1 and seq[-1]==2 and all(0<t<128100 for t in seq),'encoded tokens')
        index[key]=table.setdefault(seq,len(table))
        if v=='full':detail[key]=seq
        ordered.append(key)
        all_inputs.update(hashlib.sha256(np.asarray(seq,dtype='<i4').tobytes()).digest())
    return ordered,index,{i:s for s,i in table.items()},detail,dict(token_sha=all_inputs.hexdigest(),seconds=time.perf_counter()-begin)

def fake():
    sample=dict(id='i',question='',claim='Example.',claim_cited_row_ids=[],rows=[])
    assert schema(sample)=='claim_only'
    f=dict(sample,id='j',question='Question?',rows=[dict(row_id='t1',doc='d',block_id='b',text='Example.',kind='row')])
    assert schema(f)=='full'
    for bad in (dict(f,y=1),dict(f,rows=[dict(f['rows'][0],label=0)]),dict(f,company_group_id='X'),dict(f,paired_control_id='p'),dict(sample,claim_cited_row_ids=['x'])):
        try:schema(bad)
        except ValueError:pass
        else:raise RuntimeError('negative check')
    t=encode([(f,'full'),(sample,'claim_only'),(dict(sample,id='k'),'claim_only')])
    assert len(t[2])==2 and t[1]['i']==t[1]['k']
    print('synthetic input checks passed')
