"""Local checks on training streams and conversion to arrays. No credentials or remote submission."""
import json, hashlib, zipfile
from collections import Counter
import numpy as np
from common import BASE, sha, hashb, model_ok
from evidence import Encoder
from candidate_audit import visibility

ARCHIVE='93265edf50761efb0632d23acb5f9124fa095221519ad8c66fbf7dc0deb56d32'
SPLIT='09ca7628b411219bbbe9fb2bc4c2b6b3facbbb067e8698015ebb7ea74ff92f23'
MANIFEST='manifest.json'
DATA=('input.jsonl','audit.jsonl')

def require(ok,msg):
    if not ok:raise ValueError(msg)

def strict(pairs):
    d=dict(pairs)
    require(len(d)==len(pairs),'duplicate JSON key')
    return d

def digest_json(x):
    return hashb(json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True,allow_nan=False).encode())

def docs(z,filename):
    with z.open(filename) as f:
        for line in f:
            yield json.loads(line,object_pairs_hook=strict)

def check_archive(path,digest):
    require(sha(path)==digest,'whole archive digest mismatch')
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        require(len(names)==len(set(names)) and set(names)=={MANIFEST,'README.md',*DATA},'unexpected or missing member')
        m=json.loads(z.read(MANIFEST),object_pairs_hook=strict)
        require(m['source']['split_sha256']==SPLIT and m['seed']==2417,'different B1 split or seed')
        require(m['tokenizer_sha256']==sha(BASE/'local/model/spm.model'),'different tokenizer')
        require(set(m['files_sha256'])==set(DATA),'wrong input member list')
        for k in DATA:
            with z.open(k) as f:
                require(hashlib.file_digest(f,'sha256').hexdigest()==m['files_sha256'][k],'file checksum mismatch')
        require(z.testzip() is None,'archive checksum')
    return m

def scan(path,m):
    sig={};audit={};group={};questions={};partition=Counter()
    with zipfile.ZipFile(path) as z:
        for x in docs(z,DATA[0]):
            require(set(x)=={'claim','question','question_id','id','claim_cited_row_ids','rows'},'unexpected model inputs')
            sid=x['id']
            require(sid and sid not in sig,'duplicate input ID')
            require(all(set(r)=={'row_id','block_id','kind','doc','text'} and r['kind'] in ('header','unit','paragraph','row') for r in x['rows']),'row schema')
            sig[sid]={k:digest_json(v) for k,v in x.items()}
        for a in docs(z,DATA[1]):
            sid=a['id'];q=a['question_id'];g=a['company_group_id']
            side=a['split'];src=a['source']
            require(sid not in audit and sid in sig and sig[sid]['question_id']==digest_json(q),'join mismatch')
            require(src in ('fin','tat') and side in ('train','validation') and a['y'] in (0,1),'only FinQA and TAT-QA B1 train/validation allowed')
            require(g and group.setdefault(g,side)==side and questions.setdefault(q,(src,g,side))==(src,g,side),'partition conflict')
            require(a['rendering'] in ('answer_only','existing') and a['scenario'] in ('control','arithmetic','wrong_row','statement_only','propagated'),'unexpected strata')
            require((a['scenario']=='control')==bool(a['y']),'label mismatch')
            audit[sid]=a;partition[src+'/'+side]+=1
    require(len(sig)==len(audit)==m['samples'] and len(questions)==m['questions'],'member count mismatch')
    require(dict(Counter(group.values()))==m['companies'],'company groups')
    for sid,a in audit.items():
        t=a.get('paired_control_id')
        if t:
            require(t in audit and audit[t]['y'] and all(a[k]==audit[t][k] for k in
             ['question_id','source','split','rendering','company_group_id']),'paired control not present')
    return sig,audit,questions,partition

def differences(first,second):
    old,oa,oq,oc=first
    new,na,nq,nc=second
    fields=Counter();changed=[];sources=Counter();operations=Counter()
    for sid in sorted(old.keys()|new.keys()):
        if sid not in new or sid not in old:
            cmp=['added' if sid in new else 'removed'];op=cmp[0]
        else:
            cmp=['input.'+k for k in old[sid] if old[sid][k]!=new[sid][k]]
            cmp+=['audit.'+k for k in sorted(oa[sid].keys()|na[sid].keys()) if k not in oa[sid] or k not in na[sid] or
                digest_json(oa[sid][k])!=digest_json(na[sid][k])]
            op='modified'
        if not cmp:continue
        fields.update(cmp);operations[op]+=1
        a=na.get(sid) or oa[sid];sources[a['source']+'/'+a['split']]+=1
        changed.append(dict(record=hashb(sid.encode()),fields=cmp))
    invalid=sum(oq.get(k)!=v for k,v in nq.items())
    return dict(changed_records=len(changed),by_field=dict(fields),by_operation=dict(operations),by_partition=dict(sources),
        changes_hash=digest_json(changed),threshold=87,changed_or_new_question_assignments=invalid,
        r9=dict(oc),corrected=dict(nc),passed=len(changed)<=87 and invalid==0),changed

def self_check():
    blank={'k':{'id':'k','y':0,'split':'train','source':'fin'}}
    def make(n,change=False):
        return ({str(k):{'a':int(change)} for k in range(n)},
           {str(k):dict(blank['k'],y=int(change)) for k in range(n)}, {}, {})
    require(differences(make(87),make(87,True))[0]['passed'],'87 boundary')
    require(not differences(make(88),make(88,True))[0]['passed'],'88 boundary')
    require(differences(make(4),make(3))[0]['changed_records']==1,'deletions')
    require(differences(make(3),make(4))[0]['changed_records']==1,'additions')
    print('diff self-check passed')

def encode_training(pack, audit):
    """Pass in a validated archive and the matching audit mapping returned by scan()."""
    enc=Encoder();model_ok(False);before=Counter();after=Counter();state=Counter()
    out=dict(train=[],validation=[]);idx=dict(train=[],validation=[]);nsource=0;dropped=[]
    with zipfile.ZipFile(pack) as z:
        for x in docs(z,DATA[0]):
            a=audit[x['id']]
            if a['split']=='train' and a['source']!='fin':
                nsource+=1;continue
            side=a['split']
            # 模型输入只访问原始可见字段。审计位置只参与事后可见性统计与既定过滤。
            seq,trace=enc.pack(x,'full')
            require(0<len(seq)<=512 and 0 not in seq,'invalid sequence')
            flag=visibility(x,a,{x['rows'][i]['row_id'] for i in trace['kept']})
            y=a['y'];s='/'.join([side,a['source'],str(y)])
            before[s]+=1;state[s+'/'+flag]+=1
            if y==1 and flag in ('lost_to_crop','source_missing'):
                dropped.append(x['id']);continue
            after[s]+=1
            idx[side].append({k:a[k] for k in ('id','question_id','company_group_id','source','y')})
            out[side].append(seq)
    mat={}
    for side,records in idx.items():
        require(len(records)>0 and {a['y'] for a in records}=={0,1},'two labels required')
        mat[side]=np.zeros((len(records),512),dtype='<i4')
        for i,seq in enumerate(out[side]):mat[side][i,:len(seq)]=seq
    mat['target']=np.array([r['y'] for r in idx['train']],dtype='uint8')
    require({a['source'] for a in idx['train']}=={'fin'} and len(idx['validation'])>=200,'fin-only training required')
    require(not {r['company_group_id'] for r in idx['train']}&{r['company_group_id'] for r in idx['validation']},'company overlap')
    return mat, idx, dict(before=before, after=after, visibility=state,
                          omitted_tat_train=nsource, excluded_count=len(dropped))
