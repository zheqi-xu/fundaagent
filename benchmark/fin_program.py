"""Parse the dataset program as data. No eval, no model. Only the final operation changes."""
from decimal import Decimal as D, DecimalException, localcontext, ROUND_HALF_UP
import re
from eligibility import scalar
OP={'add':lambda x,y:x+y, 'subtract':lambda x,y:x-y,'multiply':lambda x,y:x*y,'divide':lambda x,y:x/y}
ALT={'add':'subtract','subtract':'add','multiply':'divide','divide':'multiply'}

def numeric_token(s):
    s=s.strip()
    if s=='const_m1':return D(-1)
    s=s.removeprefix('const_')
    if not re.fullmatch(r'-?(?:\d+(?:\.\d*)?|\.\d+)%?',s):raise ValueError('number')
    return D(s.rstrip('%'))/(100 if s.endswith('%') else 1)

def calculate(program):
    steps=program.split('), ')
    results=[];references=[];steps_seen=[]
    for i,expr in enumerate(steps):
        m=re.fullmatch(r'(add|subtract|multiply|divide)\(([^,]+), ([^()]+)',expr.removesuffix(')'))
        if not m:raise ValueError('expression')
        def val(t):
            if re.fullmatch(r'#\d+',t):return results[int(t[1:])]
            x=numeric_token(t)
            if not t.startswith('const_'):references.append(t)
            return x
        op=m[1];x,y=val(m[2]),val(m[3])
        results.append(OP[op](x,y))
        steps_seen.append((op,x,y))
    return results[-1],steps_seen,references

def table_op(expr,table,refs):
    m=re.fullmatch(r'table_(average|sum|max|min)\(([^()]+), none\)',expr)
    if not m:raise ValueError('unhandled expression')
    candidates=[v[1:] for i,v in enumerate(table) if v and f'table_{i}' in refs and v[0]==m[2]]
    if len(candidates)!=1 or len(candidates[0])<2:raise ValueError('row')
    tokens=[]
    for s in candidates[0]:
        match=re.fullmatch(r'\$?\s*(-?[\d.]+%?)(?:\s*\(\s*([\d.]+)\s*(%?)\s*\))?',s)
        if not match or (match[2] and match[2]+match[3]!=match[1].lstrip('-')):raise ValueError('cell')
        tokens.append(match[1])
    vals=[numeric_token(t) for t in tokens]
    if m[1]=='sum' and any(re.search(r'\btotal\b',s) for s in table[0][1:]):
        raise ValueError('possible double count')
    ag={'average':sum(vals)/len(vals),'max':max(vals),'min':min(vals),'sum':sum(vals)}
    alt={'sum':'average','average':'sum','min':'max','max':'min'}[m[1]]
    return ag[m[1]],[(alt,ag[alt],None)],tokens

def program_check(qa,table):
    with localcontext() as ctx:
        ctx.prec=50;ctx.rounding=ROUND_HALF_UP
        exe=D(str(qa['exe_ans']))
        gold=scalar(qa['answer'])
        fallback=dict(value=format(exe,'f'),suffix='',scale='execution',arithmetic=None,arguments=[])
        try:
            if qa['program'].startswith('table_'):
                result,steps,refs=table_op(qa['program'],table,qa['gold_inds'])
            else:result,steps,refs=calculate(qa['program'])
        except (ValueError,IndexError,DecimalException):
            return dict(fallback,issue='operation_not_replayed')
        if abs(result-exe)>D('0.00000500001'):
            return dict(fallback,issue='execution_conflict')
        if gold is None:
            return dict(fallback,issue='missing_or_unparsed_display_answer')
        pct='%' in qa['answer']
        scales=[s for s in ([1,100] if pct else [1]) if (result*s).quantize(gold)==gold]
        if not scales:return dict(fallback,issue='display_execution_conflict')
        scale=scales[0]
        op,x,y=steps[-1]
        change=None
        if len(scales)==1:
            try:
                if y is None:
                    bad=x;wrong_formula=re.sub(r'^table_[a-z]+',f'table_{op}',qa['program'])
                elif op=='divide':
                    bad=y/x; wrong_formula=f'divide({y}, {x})'
                elif op=='multiply':
                    bad=x/y; wrong_formula=f'divide({x}, {y})'
                else:
                    bad=OP[ALT[op]](x,y);wrong_formula=f'{ALT[op]}({x}, {y})'
                number=(bad*scale).quantize(gold)
                if gold!=number:
                    change=dict(wrong=format(number,'f'),formula=qa['program'],wrong_formula=wrong_formula,
                         display_multiplier=scale)
            except DecimalException:pass
        return dict(value=format(gold,'f'),suffix='%' if pct else '',scale=scale,issue=None,
                    arithmetic=change,arguments=refs)
