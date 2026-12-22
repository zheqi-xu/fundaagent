"""Offline-only execution log, fingerprints and fixed model checks."""
from pathlib import Path
from importlib import metadata
import subprocess, os, time, platform, json, hashlib, sys, datetime, uuid

BASE = Path(__file__).resolve().parent
os.environ.update(TRANSFORMERS_OFFLINE="1",HF_HUB_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",
                  MPLCONFIGDIR=str(BASE/'local/mpl'), TOKENIZERS_PARALLELISM="false")
MODEL = BASE/'local/model'
EXPECTED = {
'config.json':'649f6a1ec33c6bdd9a6486d5c66019d461139e54957073eafe9bbc2d34c75b0b',
'spm.model':'c679fbf93643d19aab7ee10c0b99e460bdbc02fedf34b92b05af343b4af586fd',
'tokenizer_config.json':'3f3978e0c036f2c2588cac34a6047cbb0af0b0dc1814254e291028529805496d',
'pytorch_model.bin':'691d48a2800b926a19e3051def466fc2cca4f59a15e42ce4a0cf7f1b380b5e33'}
def sha(p):
    with Path(p).open('rb') as h: return hashlib.file_digest(h,'sha256').hexdigest()
def hashb(b): return hashlib.sha256(b).hexdigest()
def dump(path,data):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_bytes((json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode())
    temp.replace(path)
def model_ok(weights=True):
    for k,h in EXPECTED.items():
        if weights or k!='pytorch_model.bin':
            if sha(MODEL/k)!=h: raise ValueError('Bad model file '+k)
def git(*args):return subprocess.check_output(['git','-C',str(BASE),*args],text=True).strip()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def start(kind,seed,settings):
    rev=git('rev-parse','HEAD')
    if git('status','--porcelain','--','*.py'): raise RuntimeError('Commit code before running')
    env={p.name:p.version for p in metadata.distributions()}
    run=dict(phase=kind,seed=seed,commit=rev,started=now(),parameters=settings,python=sys.version,os=platform.platform(),
             dependencies=env,model="microsoft/deberta-v3-base",model_lock=EXPECTED,prompt=None,exit_status="started")
    log=BASE/'local/logs'/(kind+'-'+str(time.time_ns())+'-'+str(uuid.uuid4())[:6]+'.json')
    dump(log,run)
    return log,run
def done(log,run,**fields):
    run.update(fields,ended=now(),exit_status='ok')
    dump(log,run)
