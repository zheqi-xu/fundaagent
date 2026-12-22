"""H2, three independent FinQA seeds. Private training and full validation only."""
import os, sys, time, hashlib, gc, math, random, json, statistics, platform, datetime
from pathlib import Path
import importlib.metadata as meta

if __name__ != "__main__" or not __debug__ or not Path("/kaggle/working").is_dir():
    raise RuntimeError("This entry point requires the private Kaggle job and enabled checks.")
sys.path.insert(0, str(Path(__file__).parent / "deps"))
slot=sys.argv[1]
assert slot in ("0","1","fetch")
os.environ.update(CUDA_VISIBLE_DEVICES=slot if slot!="fetch" else "", HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                  TRANSFORMERS_OFFLINE="1",TOKENIZERS_PARALLELISM="false",USE_TF="0",USE_FLAX="0")
import requests
OUT=Path("/kaggle/working")/("h2_"+slot+".json")
QUEUE=[("s2417","s2419"),("s2418",)]
BASE=Path(__file__).parent / "model"
BASE.mkdir(exist_ok=True)
def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
PIN={"transformers":"4.57.3","tokenizers":"0.22.2","sentencepiece":"0.2.1","huggingface-hub":"0.36.2"}
REV="8ccc9b6f36199bec6961081d44eb72fb3f7353f3"
HASHES={
    "config.json":"649f6a1ec33c6bdd9a6486d5c66019d461139e54957073eafe9bbc2d34c75b0b",
    "spm.model":"c679fbf93643d19aab7ee10c0b99e460bdbc02fedf34b92b05af343b4af586fd",
    "pytorch_model.bin":"691d48a2800b926a19e3051def466fc2cca4f59a15e42ce4a0cf7f1b380b5e33"}
info=dict(purpose="H2_TRAIN_VALIDATION",slot=slot,plan="73d7604",seeds=[2417,2418,2419],start=now(),python=platform.python_version(),
          model="microsoft/deberta-v3-base",revision=REV,hashes={},settings=dict(length=512,weight_decay=.01,clip=1,warmup=0,effective_batch=16,optimizer="AdamW",
          params_dtype="float32",initial_loss_scale=256),runs=[],source_hash=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
def write(stage):
    info["stage"]=stage
    info["utc"]=now()
    tmp=OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(info,indent=2,allow_nan=False),encoding="utf8")
    tmp.replace(OUT)
    print(stage,now(),flush=True)
def fetch(name):
    dest=BASE/name
    for tries in range(3):
        try:
            with requests.get("https://huggingface.co/microsoft/deberta-v3-base/resolve/"+REV+"/"+name,
                              stream=True,timeout=(12,75)) as r:
                r.raise_for_status()
                with dest.open("wb") as file:
                    for block in r.iter_content(1024**2):
                        file.write(block)
            with dest.open("rb") as f:
                digest=hashlib.file_digest(f,"sha256").hexdigest()
            if digest!=HASHES[name]:
                raise ValueError("wrong hash "+name)
            info["hashes"][name]=digest
            return
        except Exception as exc:
            info.setdefault("fetch_errors",[]).append([name,type(exc).__name__,getattr(getattr(exc,'response',None),'status_code',None)])
            if tries==2: raise
            time.sleep(2*(tries+1))
PAYLOAD=os.environ['FINQA_PAYLOAD_SHA256']
OUTPUT=OUT.parent
VIEWS=("full",)
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,'sha256').hexdigest()
def inputs(long_ids):
    x=long_ids.to("cuda:0",non_blocking=True)
    return dict(input_ids=x,attention_mask=x.ne(0).long())

def run_variant(key,amp,bs,record):
    lr,epochs=1e-5,3
    SEED=int(key[1:])
    assert SEED in info['seeds']
    random.seed(SEED);np.random.seed(SEED);torch.manual_seed(SEED);torch.cuda.manual_seed(SEED)
    gc.collect();torch.cuda.empty_cache();torch.cuda.reset_peak_memory_stats()
    x,y=F,FY
    assert len(x)==len(y)==int(os.environ['FINQA_TRAIN_N']) and y.sum().item()==int(os.environ['FINQA_POS_N'])
    record.update(lr=lr,epochs=epochs,source='fin')
    weights=len(y)/(2*torch.bincount(y,minlength=2).float())
    record.update(n=len(x),weights=weights.tolist(),n_pos=int(y.sum()),start=now())
    net,details=DebertaV2ForSequenceClassification.from_pretrained(
        str(BASE),local_files_only=True,weights_only=True,num_labels=2,output_loading_info=True,
        id2label={0:'Not Supported',1:'Supported'},label2id={'Not Supported':0,'Supported':1})
    assert not any(k.startswith('deberta.') and not k.endswith('position_ids') for k in details['missing_keys'])
    record['new_keys']=details['missing_keys']
    record['init_head']=hashlib.sha256(b''.join(p.detach().cpu().numpy().tobytes()
        for n,p in net.named_parameters() if not n.startswith('deberta.'))).hexdigest()
    net=net.to('cuda:0')
    net.train()
    active=[p for p in net.parameters() if p.requires_grad]
    nparam=sum(p.numel() for p in active)
    assert nparam==184423682
    record['trainable']=nparam
    opt=torch.optim.AdamW(active,lr=lr,weight_decay=.01,foreach=False)
    scaler=torch.amp.GradScaler("cuda",enabled=amp,init_scale=256.)
    weights=weights.to('cuda:0')
    losses=[];skips=0
    start=time.perf_counter()
    steps=math.ceil(len(x)/16)
    count=steps*epochs
    for idx in range(count):
        epoch,step=divmod(idx,steps)
        if step==0:
            order=list(range(len(x)))
            random.Random(SEED+epoch).shuffle(order)
        ids=order[step*16:step*16+16]
        while True:
            opt.zero_grad(set_to_none=True)
            total=0.
            for k in range(0,len(ids),bs):
                choice=ids[k:k+bs]
                # Dynamic right padding to a multiple of 8. Same real tokens and masks as the preflight.
                xb=x[choice];width=min(512,8*math.ceil(int(xb.ne(0).sum(1).max())/8))
                data=inputs(xb[:,:width])
                target=y[choice].to('cuda:0')
                with torch.autocast("cuda",dtype=torch.float16,enabled=amp):
                    logits=net(**data).logits.float()
                    loss=torch.nn.functional.cross_entropy(logits,target,weight=weights,reduction='sum')/len(ids)
                if not torch.isfinite(loss).item():raise FloatingPointError('loss')
                total+=loss.detach().item()
                scaler.scale(loss).backward()
            scaler.unscale_(opt)
            norm=torch.nn.utils.clip_grad_norm_(active,1.,foreach=False)
            if not amp and not torch.isfinite(norm).item():raise FloatingPointError('gradient')
            scale=scaler.get_scale()
            scaler.step(opt);scaler.update()
            if scaler.get_scale()>=scale:
                if not torch.isfinite(norm).item():raise FloatingPointError('gradient')
                break
            skips+=1
            if skips>25:raise FloatingPointError("overflow")
        losses.append(total)
        if idx==0 or (idx+1)%250==0 or (idx+1)%steps==0 or idx+1==count:
            print("UPDATE",key,idx+1,count,round(time.perf_counter()-start,2),flush=True)
    torch.cuda.synchronize()
    record.update(seconds_train=time.perf_counter()-start,updates=count,skipped_attempts=skips,
                  peak_allocated=torch.cuda.max_memory_allocated(),losses=losses,
                  first8=statistics.mean(losses[:8]),last8=statistics.mean(losses[-8:]))
    if record['last8']>2*record['first8']:raise FloatingPointError('divergence check')
    del opt
    net.eval()
    dest=OUTPUT/key
    dest.mkdir(exist_ok=True)
    net.save_pretrained(dest,safe_serialization=True)
    record['artifacts']={name:digest(dest/name) for name in ('model.safetensors','config.json')}
    with torch.inference_mode():
        for v in VIEWS:
            values=[]
            data=VAL[v]
            for k in range(0,len(data),16):
                xb=data[k:k+16]
                width=min(512,8*math.ceil(int(xb.ne(0).sum(1).max())/8))
                with torch.autocast('cuda',dtype=torch.float16,enabled=False):
                    p=net(**inputs(xb[:,:width])).logits.float().softmax(-1)[:,1].cpu()
                assert torch.isfinite(p).all().item()
                values.extend(p.tolist())
            assert len(values)==len(data)
            savefile=OUTPUT/(key+'_'+v+'.npy')
            np.save(savefile,np.asarray(values,dtype=np.float32),allow_pickle=False)
            record['artifacts'][savefile.name]=digest(savefile)
            print("VALIDATED",key,v,flush=True)
    record['status']='ok';record['end']=now()
def fit(key):
    for amp,bs in [(True,16),(True,8),(False,8)]:
        if amp and bs==8 and info['runs'][-1]['status']!='oom':continue
        r=dict(key=key,fp16=amp,microbatch=bs,seed=int(key[1:]),status='running')
        info['runs'].append(r)
        write('training_'+key)
        try:
            run_variant(key,amp,bs,r)
        except torch.cuda.OutOfMemoryError:
            r['status']='oom'
        except FloatingPointError as e:
            r.update(status='nonfinite_or_divergence',failure=str(e))
        write('outcome_'+key+'_'+r['status'])
        if r['status']=='ok':return
    raise RuntimeError('training failed after numerical fallbacks')
if slot=='fetch':
    for nm in HASHES:
        fetch(nm)
        write('verified_'+nm)
    sys.exit(0)
try:
    info["versions"]={k:meta.version(k) for k in PIN}
    assert info["versions"]==PIN,info["versions"]
    import torch, sentencepiece, tokenizers, transformers
    info["loaded"]={m.__name__:m.__version__ for m in (transformers,tokenizers,sentencepiece)}
    assert all(PIN[k]==v for k,v in info["loaded"].items())
    assert torch.cuda.is_available() and torch.cuda.device_count()==1
    prop=torch.cuda.get_device_properties(0)
    info.update(torch=str(torch.__version__),cuda=torch.version.cuda,gpu=prop.name,visible_devices=1,memory_bytes=prop.total_memory)
    assert 'T4' in prop.name
    # Suppress optional image/audio packages in this text-only isolated process.
    from transformers.utils import import_utils
    import_utils._torchvision_available=False
    import_utils._librosa_available=False
    import_utils._sklearn_available=False
    from transformers import DebertaV2ForSequenceClassification
    write('packages_ok')
    for nm in HASHES:
        assert digest(BASE/nm)==HASHES[nm]
        info['hashes'][nm]=HASHES[nm]
    import numpy as np
    info['numpy']=np.__version__
    paths=list(Path('/kaggle/input').rglob('h2_fit.npz'))
    assert len(paths)==1 and digest(paths[0])==PAYLOAD
    assert PAYLOAD!='73237fcc95c7753837e0980eeaec1f8270e314872aff66443162cf5f611a0fb1'
    info['payload_sha256']=PAYLOAD
    with np.load(paths[0],allow_pickle=False) as src:
        assert set(src.files)=={'train','target','validation'}
        F,FY=[torch.from_numpy(src[k]).long() for k in ('train','target')]
        VAL={'full':torch.from_numpy(src['validation']).long()}
        info['array_digests']={k:hashlib.sha256(src[k].tobytes()).hexdigest() for k in src.files}
    assert VAL['full'].shape==(int(os.environ['FINQA_VAL_N']),512)
    assert F.shape==(int(os.environ['FINQA_TRAIN_N']),512) and FY.shape==(len(F),)
    for key in QUEUE[int(slot)]:
        fit(key)
        gc.collect();torch.cuda.empty_cache()
    write('complete')
except BaseException as e:
    import traceback
    info.update(failure=type(e).__name__,locations=[(Path(t.filename).name,t.lineno) for t in traceback.extract_tb(e.__traceback__)[-6:]])
    if not isinstance(e,requests.RequestException):
        info['message']=str(e).splitlines()[0][:200] if str(e) else ""
    write("failed")
