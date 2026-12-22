"""H2 待确认的本机 CPU 推理核心。仅处理调用方已允许的内存输入，无读盘数据入口。
权重加载时要求给定已登记摘要。跨种子复用同一批输入。批量 1 计时不含分词。
"""
import time
import numpy as np
from formal_check import cpu_model,cpu_scores
from evidence import Encoder,shuffled_inputs
from h2_citation_secondary import text_only

def pack_views(items):
    """调用者提供获准分区，持有匿名公司组的调用方只在本地指定替换行。
    原问题、结论、行、引用以外的审计字段不交给编码器。按内容去重纯正文。
    """
    visible={'id','question_id','company_group_id','claim','question','rows','claim_cited_row_ids'}
    records=[{k:r[k] for k in visible} for r in items]
    ids=[x['id'] for x in records]
    if len(ids)!=len(set(ids)):raise ValueError('duplicate sample')
    encoder=Encoder()
    views={'full':{},'claim_only':{},'shuffled':{},'text_only':{}}
    donors={}
    for row in records:
        for view in ('full','claim_only'):
            views[view][row['id']]=encoder.pack(row,view)[0]
        body=dict(row,claim=text_only(row['claim']))
        views['text_only'][row['id']]=encoder.pack(body,'claim_only')[0]
    for row in shuffled_inputs(records,2417):
        if row['company_group_id']==row['evidence_company_group_id'] or row['question_id']==row['evidence_question_id']:
            raise ValueError('invalid donor')
        views['shuffled'][row['id']]=encoder.pack(row,'shuffled')[0]
        donors[row['id']]=(row['evidence_company_group_id'],row['evidence_question_id'])
    return views,donors,set(ids)-donors.keys()

def load_cpu(folder,hashes):
    import torch
    torch.set_num_threads(6)
    return cpu_model(folder,hashes)

def infer(net,encoded,batch=4):
    if batch<1:raise ValueError('batch size')
    table={};ix={}
    for key,tokens in encoded.items():
        seq=tuple(tokens)
        if not 0<len(seq)<=512 or seq[0]!=1 or seq[-1]!=2:raise ValueError('sequence format')
        ix[key]=table.setdefault(seq,len(table))
    if not table:return {}
    x=np.zeros((len(table),512),np.int64)
    for seq,slot in table.items():x[slot,:len(seq)]=seq
    p=cpu_scores(net,x,batch=batch)
    if not np.isfinite(p).all():raise ValueError('nonfinite output')
    return {key:float(p[i]) for key,i in ix.items()}

def latency(net,full):
    """按完整输入逐条计时。CPU 6 线程、FP32、512 右补齐、批量 1、前 10 次不计。"""
    import torch
    if not full:raise ValueError('empty data')
    arr=np.zeros((len(full),512),np.int64)
    for i,seq in enumerate(full.values()):arr[i,:len(seq)]=seq
    ids=torch.from_numpy(arr);mask=ids.ne(0).long()
    times=[]
    with torch.inference_mode():
        for j in range(-10,len(ids)):
            i=max(0,j)
            x=ids[i:i+1];m=mask[i:i+1]
            start=time.perf_counter_ns()
            p=net(input_ids=x,attention_mask=m).logits.float().softmax(-1)[0,1].item()
            elapsed=(time.perf_counter_ns()-start)/1e6
            if not np.isfinite(p):raise ValueError('invalid score')
            if j>=0:times.append(elapsed)
    return dict(n=len(times),batch=1,warmup=10,length=512,mean_ms=float(np.mean(times)),
                median_ms=float(np.median(times)),p95_ms=float(np.quantile(times,.95)))
