"""H2 预登记统计工具。只含纯函数和虚构自检，不访问任何项目数据路径。"""
from fractions import Fraction
import numpy as np
from h2_threshold_verify import validate

SEEDS=(2417,2418,2419)
def threshold(y,p):
    """只用同一训练种子的 full 验证集，输入概率保留原精度。"""
    a=np.asarray(y);b=np.asarray(p,dtype=np.float64)
    if a.ndim!=1 or b.shape!=a.shape or not np.isfinite(b).all() or (b<0).any() or (b>1).any() or set(a)!={0,1}:
        raise ValueError('只接受包含两个标签且长度一致的验证集')
    truth=a.astype(bool)
    def at(i):
        positive=b>=i/100
        tp=int((positive & truth).sum());tn=int((~positive & ~truth).sum())
        errors=len(a)-tp-tn
        return Fraction(tp,2*tp+errors)+Fraction(tn,2*tn+errors)
    grid={key:at(key) for key in range(1,100)}
    key=max(grid,key=lambda k:(grid[k],-abs(k-50),k))
    result=validate(a.astype(int).tolist(),b.tolist(),key/100)
    if str(grid[key])!=result['exact_macro_f1']:raise RuntimeError('验证阈值复算不一致')
    return {**result,'full_at_half':float(grid[50]),'grid':{str(i):str(x) for i,x in grid.items()}}
def doubled(correct,error):
    """胜、平、负分别计 2、1、0，等到计算比例时再除以 2。"""
    d=np.asarray(correct,dtype=np.float64)-np.asarray(error,dtype=np.float64)
    return np.where(np.abs(d)<1e-6,1,np.where(d>0,2,0))
def paired(align,companies):
    """调用者须先保证同一对及相同供体按相同顺序排列。
    每个种子含 N 行，列顺序为 full 正、负，替换正、负。
    """
    if set(align)!=set(SEEDS):raise ValueError('缺少指定种子')
    if not len(companies) or any(not isinstance(c,str) or not c.strip() for c in companies):
        raise ValueError('缺少公司组')
    p=np.array([align[k] for k in SEEDS],dtype=np.float64)
    if p.shape!=(3,len(companies),4) or not np.isfinite(p).all() or np.any((p<0)|(p>1)):
        raise ValueError('不完整或异常的配对概率')
    f=doubled(p[:,:,0],p[:,:,1]);s=doubled(p[:,:,2],p[:,:,3])
    firms,inv=np.unique(companies,return_inverse=True)
    count=len(firms)
    if count<2:raise ValueError('不足两组，区间不可估')
    draws=np.random.default_rng(2417).integers(0,count,size=(1000,count))
    n=np.bincount(inv)[draws].sum(1)
    def stats(u):
        total=np.zeros((count,3),dtype=np.int64)
        np.add.at(total,inv,u.T)
        units=total[draws].sum(1)
        d=units/(2*n[:,None])
        d_mean=units.sum(1)/(6*n)
        v=u.mean(1)/2
        return dict(per_seed={str(seed):dict(value=float(v[i]),ci95=np.quantile(d[:,i],[.025,.975]).tolist()) for i,seed in enumerate(SEEDS)},
                    mean=float(u.sum()/(6*len(companies))),minimum=float(v.min()),maximum=float(v.max()),
                    ci95=np.quantile(d_mean,[.025,.975],method="linear").tolist())
    diff=stats(f-s)
    return dict(n=len(companies),company_groups=count,draws=1000,seed=2417,full=stats(f),shuffled=stats(s),
                delta=diff,supported=bool(diff['ci95'][0]>0))
if __name__=='__main__':
    assert threshold([1,0],[.49,.50])['threshold']==.51
    assert threshold([0,1],[0.,1.])['threshold']==.5
    assert doubled([1.e-6,0,0,0],[0.,1.e-6,.9e-6,0]).tolist()==[2,0,1,1]
    firms=['a','b','c','b']
    win=[.8,.2,.3,.6]; loss=[.2,.8,.9,.1];tie=[.5,.5,.3,.3]
    z=paired({k:[tie]*4 for k in SEEDS},firms)
    assert z['delta']['ci95']==[0.,0.] and z['supported']==False
    z=paired({2417:[win]*4,2418:[loss]*4,2419:[win]*4},firms)
    assert z['supported'] and z['delta']['minimum']==-1 and z['delta']['mean']==1/3
    z=paired({k:[win,tie,loss,loss] for k in SEEDS},firms)
    assert z['delta']['mean']==-.25
    print('Synthetic-only checks passed')
