"""R7 FinQA claim construction. Citations originate in submitted question annotations only."""
from decimal import Decimal as D, DecimalException, localcontext, ROUND_HALF_UP
import re
import r6_fin as f
from s_faults import UNITS
from single_docs import code,scales
from fin_program import numeric_token,program_check
from r6_propagate import POW
from collections import Counter

def source_refs(x,off,item):
    # Same normalized-index to source-index conversion as the annotation check.
    refs=[f._ref(x,k,off) for k in x['qa']['gold_inds']]
    assert refs and len(set(refs))==len(refs)
    assert set(refs)<=set(row['ref'] for row in item['rows'])
    assert set(z['ref'] for z in item['positions'])<=set(refs)
    return refs

def wrong_row(x,off,refs,positions):
    table=x['table_ori']
    used={f._original_value(pos['raw_value']) for pos in positions.values()}
    labels={code(table[r[2]][0]) for r in refs if r[1]=='table' and table[r[2]]}
    sources=[z['ref'] for z in positions.values() if z['ref'][1]=='table']
    # A numeric table body row can replace the cited source of a required input.
    # Paragraph-only support is not converted to a table citation.
    if not sources:return
    target=sources[0]
    for i,cells in enumerate(table):
        if i<=off or len(cells)!=len(table[off]) or len(cells)<2:continue
        alt=(x['filename'],'table',i)
        label=code(cells[0])
        if alt in refs or not label or any(label in n or n in label for n in labels if n):continue
        if not re.search('[a-z]',label) or not any(c.isalpha() for c in cells[0]):continue
        vals={f._original_value(v) for v in cells[1:]}-{None}
        if not vals or vals&used:continue
        if re.search(r'\b(total|subtotal)\b',cells[0],re.I):continue
        return target,alt

def descriptions(x,off,positions):
    h=x['table_ori'][off]
    out={}
    for key,pos in positions.items():
        if 'column_index' not in pos:continue
        line=x['table_ori'][pos['ref'][2]]
        j=pos['column_index']
        if len(line)!=len(h):continue
        axis=f._axis(h,line,j)
        if not axis:continue
        text=' '.join((h[0],h[j],line[0]))
        if re.search(r'\b(matur\w*|expir\w*|due|payable in|thereafter|principal payments|scheduled)\b',text,re.I):continue
        val,pct=f._original_value(pos['raw_value'])
        unit='%' if pct else scales(text)
        if not pct and f._MIXED.search(text):continue
        if not unit and '$' in line[j]:unit='$'
        if not unit:continue
        label=f._plain(line[0] if axis[0]=='c' else h[j]).strip()
        if not label:continue
        out[key]=dict(metric=label,period=axis[1],unit=unit,value=val)
    # A year alone can conflate e.g. two balance-sheet dates or two column groups.
    # Keep the same field for every sibling (including wrong-row), never inject a row ID.
    key_of=lambda d:(d['period'],code(d['metric']),d['unit'])
    freq=Counter(map(key_of,out.values()))
    for key,d in out.items():
        if freq[key_of(d)]>1:
            pos=positions[key]
            row=x['table_ori'][pos['ref'][2]]
            j=pos['column_index']
            label=' '.join(row[0].split())
            head=' '.join(h[j].split())
            d['field']=f'column {j+1} ({head}), {label}'
    assert len(set((key_of(d),d.get('field')) for d in out.values()))==len(out)
    return out

def statement(desc,replace=None):
    s=[]
    for key,d in desc.items():
        v,u=(replace[1],replace[2]) if replace and key==replace[0] else (d['value'],d['unit'])
        val=format(v,'f')
        shown=('$'+val if u=='$' else val+'%' if u=='%' else val+' '+u)
        if 'field' in d:
            s.append(f"The figure in {d['field']} is {shown}.")
        else:s.append(f"The {d['period']} figure for {d['metric']} is {shown}.")
    return (' '+' '.join(s)) if s else ''

def calc(x,spec,coords,steps,key,replacement):
    if steps:
        prog=f._replace(steps,coords,key,replacement)
        return f._compute(x,prog),prog
    vals=[numeric_token(t) for t in spec['arguments']]
    assert coords.count(key)==1
    vals[coords.index(key)]=numeric_token(replacement)
    op=x['qa']['program'].split('(',1)[0]
    fn={'table_average':lambda v:sum(v)/len(v),'table_min':min,'table_max':max,'table_sum':sum}[op]
    return fn(vals),op+'('+','.join(map(str,vals))+')'

def variants(x,item):
    with localcontext() as ctx:
        ctx.prec=50;ctx.rounding=ROUND_HALF_UP
        qa=x['qa']
        off=len(x['table_ori'])-len(x['table'])
        refs=source_refs(x,off,item)
        spec=program_check(qa,x['table'])
        positions,coords=f._bindings(x,spec,off)
        steps=f._steps(qa['program'])
        desc=descriptions(x,off,positions)
        suffix=statement(desc)
        original=item['claim']+suffix
        good=D(spec['value'])
        cases=[];skipped={}
        def add(kind,mode,claim,trace,links=refs):
            assert links
            cases.append(dict(kind=kind,mode=mode,claim=claim,refs=list(links),trace=trace))
        add('Control','control',original,dict(display=str(good)))
        if item['arithmetic_claim']:
            add('Arithmetic','arithmetic',item['arithmetic_claim']+suffix,item['arithmetic_trace'])
        else:skipped['Arithmetic']='no_distinct_formula_result'
        pair=wrong_row(x,off,refs,positions)
        if pair:
            before,after=pair
            changed=[after if s==before else s for s in refs]
            assert after not in refs and before not in changed
            add('wrong-row citation','wrong_row',original,dict(replaced=before,substitute=after),changed)
        else:skipped['wrong-row citation']='no_independent_table_row'
        pool={'Period':[],'Metric':[],'Unit':[]}
        for key,kind,old,new,tok in f._alternative_cells(x,off,positions):
            assert (new['ref'],new['column_index']) not in {(v['ref'],v.get('column_index')) for v in positions.values()}
            if key not in desc or old['unit']!=desc[key]['unit']:continue
            if re.search(r'\b(matur\w*|due|expire\w*|thereafter)\b',new['metric'],re.I):continue
            pool[kind].append((key,D(tok.rstrip('%')),new['unit'],tok,new))
        for key,d in desc.items():
            if d['unit'] not in UNITS or d['value']==0:continue
            unit=UNITS[d['unit']]
            bad=d['value']*D(10)**(POW[unit]-POW[d['unit']])
            pool['Unit'].append((key,d['value'],unit,format(bad,'f'),None))
        for kind,options in pool.items():
            if not options:
                skipped[kind]='no_compatible_disjoint_alternative' if kind!='Unit' else 'no_explicit_nonzero_scale'
                continue
            fallback=None
            for key,value,u,tok,alt in options:
                changed=statement(desc,(key,value,u))
                assert changed!=suffix
                audit=dict(replaced=positions[key],substitute=alt,formula=qa['program'],input_after=tok,
                           from_unit=desc[key]['unit'],to_unit=u,display=str(good),multiplier=spec['scale'])
                if fallback is None:fallback=(changed,audit)
                try:
                    changed_val,prog=calc(x,spec,coords,steps,key,tok)
                    bad=(changed_val*spec['scale']).quantize(good)
                except (DecimalException,IndexError,ValueError):continue
                if not bad.is_finite() or bad==good:continue
                trace=dict(audit,wrong_formula=prog,wrong_display=str(bad))
                add(kind,'statement_only',item['claim']+changed,dict(audit,asserted_display=str(good)))
                add(kind,'propagated',f._claim(qa['answer'],bad)+changed,trace)
                break
            else:
                suffix_bad,trace=fallback
                add(kind,'statement_only',item['claim']+suffix_bad,trace)
                skipped[kind]='no_changed_finite_display'
        assert len({(v['claim'],tuple(v['refs'])) for v in cases})==len(cases)
        return cases,skipped
