"""R17 handling of a collision at the exact original s_faults.py line."""
from types import FunctionType
import s_faults
from base import sha,blob
from r13_render import packed

def observed(item):
    # 只捕获已完成生成、恰在冻结的 107 行失败的对象。其余断言仍有效。
    try:
        result,why=s_faults.generate(item)
        failed=False
    except AssertionError as e:
        tb=e.__traceback__
        while tb.tb_next:tb=tb.tb_next
        if tb.tb_frame.f_code is not s_faults.generate.__code__ or tb.tb_lineno!=107:raise
        scope=tb.tb_frame.f_locals
        result,why=scope['result'],scope['why']
        assert len({sha(blob(z['visible'])) for z in result})<len(result)
        assert len({sha(blob(z['visible']['evidence'])) for z in result})==1
        assert len(why)+len(result)==7
        failed=True
    assert failed==(len(set(packed(z['visible']) for z in result))<len(result))
    return result,why,failed


def mirror(fn,**bindings):
    return FunctionType(fn.__code__,dict(fn.__globals__,**bindings),fn.__name__,fn.__defaults__,fn.__closure__)
