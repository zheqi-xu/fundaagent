"""Candidate-only, local preflight. Data never leave this process. No calls to training."""
from collections import Counter,defaultdict
from pathlib import Path
import argparse, json, hashlib
from common import BASE, start, done, dump, sha
from evidence import Encoder,visible_rows

TAG="CANDIDATE / UNFROZEN / DIAGNOSTIC ONLY"
def load_records(path):
    with path.open(encoding='utf-8-sig') as h:
        for line in h:
            if line.strip():yield json.loads(line)

def visibility(x,gold,kept):
    # 仅在裁剪完成后运行。unknown 不参与精确定位分母。
    status=gold["operand_status"]
    if status in {"unknown","source_missing","not_applicable"}:return status
    if status!="complete":raise ValueError("unrecognized operand status")
    locations={r["row_id"]:r["text"] for r in x["rows"]}
    operands=gold.get("operands",[])
    if not operands or {o["row_id"] for o in operands}!=set(gold["operand_row_ids"]):
        raise ValueError("incomplete operands or row disagreement")
    for item in operands:
        s=locations.get(item["row_id"])
        if s is None:raise ValueError("complete operand outside source")
        col=item.get("column_index")
        span=item.get("char_span")
        if col is None and span is None:raise ValueError("no column or character location")
        if col is not None and not (isinstance(col,int) and 0<=col<len(s.split('|'))):
            raise ValueError("bad operand column")
        if span is not None and not (len(span)==2 and 0<=span[0]<span[1]<=len(s)):
            raise ValueError("bad operand span")
    required=set(gold['operand_row_ids'])
    alternatives=gold.get('operand_row_groups',[list(required)])
    if not alternatives or not all(alternatives) or set().union(*map(set,alternatives))!=required:
        raise ValueError("inconsistent equivalent support sets")
    return 'retained' if any(set(group)<=kept for group in alternatives) else 'lost_to_crop'

def audit(inputs,metadata,enc):
    # 一次固定输入，先不读取侧表。返回逐条处置与汇总，不生成训练文件。
    index={}
    audit_hash=hashlib.sha256()
    for x in inputs:
        key=x['id']
        if key in index:raise ValueError("duplicate visible id")
        if "claim_cited_row_ids" not in x or any("row_id" not in r for r in x["rows"]):
            raise ValueError("explicit visible references and row ids required")
        ids,info=enc.pack(x,"full")
        kept=[x["rows"][i]["row_id"] for i in info["kept"]]
        state=dict(id=key,kept=kept,n_tokens=len(ids),overflow=info["over"],text_cut=info["text_cut"],
                   ids_digest=hashlib.sha256(json.dumps(ids).encode()).hexdigest())
        audit_hash.update((json.dumps(state,sort_keys=True)+'\n').encode())
        index[key]=(x,state)
    counts=defaultdict(Counter)
    result=[]
    companies={}
    for a in metadata:
        side=a["split"]
        if side not in ('train','validation'):raise ValueError("only candidate train and validation allowed")
        co=a["company_group_id"]
        if not co or companies.setdefault(co,side)!=side:raise ValueError("company split conflict")
        y=a["y"]
        if y not in (0,1):raise ValueError("invalid support label")
        if a["id"] not in index:raise ValueError("duplicate or unexpected audit id")
        x,state=index.pop(a["id"])
        if x["question_id"]!=a["question_id"]:raise ValueError("question mismatch")
        flag=visibility(x,a,set(state["kept"]))
        drop=bool(y==1 and flag in ("source_missing","lost_to_crop"))
        group=counts[(side,a["source"],int(y))]
        group["before"]+=1;group[flag]+=1
        group["dropped"]+=int(drop);group["after"]+=int(not drop)
        group["priority_overflow"]+=int(state["overflow"])
        result.append(dict(**state,status=flag,drop=drop))
    if index or not result:raise ValueError("incomplete or empty handoff")
    summary=[]
    for (side,source,label),c in sorted(counts.items()):
        den=c["retained"]+c["lost_to_crop"]
        summary.append(dict(split=side,source=source,y=label,pre_filter_located=den,
                      pre_filter_all_operands_retained=c["retained"],
                      retention=c["retained"]/den if den else None,unknown=c["unknown"],counts=dict(c)))
    return dict(purpose=TAG,prelabel_crop_sha256=audit_hash.hexdigest(),groups=summary,n=len(result)),result

def main():
    p=argparse.ArgumentParser(description="Local diagnostic for a received training/validation candidate only")
    p.add_argument('--inputs',type=Path,required=True)
    p.add_argument('--audit',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    if not a.out.resolve().is_relative_to((BASE/'local').resolve()):p.error("local output required")
    a.out.mkdir(parents=True,exist_ok=False)
    log,run=start("candidate-preflight",None,dict(purpose=TAG,input_hash=sha(a.inputs),audit_hash=sha(a.audit)))
    summary,records=audit(load_records(a.inputs),load_records(a.audit),Encoder())
    dump(a.out/'preflight.json',summary)
    dump(a.out/'disposition.json',records)
    done(log,run,summary=summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
