"""Select a verified FinQA extreme for an existing B suffix only. No file or model access."""
from decimal import Decimal as D
import re
from fin_program import table_op, numeric_token
from r6_fin import _table_position
from r9_axis import _label
from r13_render import require, check_pair, project, held_id, validate, answer
from single_docs import s2
from s_faults import show, UNITS

EXTREME = re.compile(r'table_(min|max)\(([^()]+), none\)')


def locate(item,expr):
    """Return the coordinates selected by an individual min/max, never by gold text."""
    m=EXTREME.fullmatch(expr)
    require(m is not None,'not a standalone extremum')
    tab,refs=item['table'],item['qa']['gold_inds']
    result,_,tokens=table_op(expr,tab,refs)
    i,=[i for i,row in enumerate(tab) if row and row[0]==m[2] and f'table_{i}' in refs]
    offset=len(item['table_ori'])-len(tab)
    require(offset in (0,1) and i and len(tab[i])==len(tab[0]),'incompatible source shape')
    # Check all participating original cells, including losing values and signs.
    winners=[]
    for j,token in enumerate(tokens,1):
        _table_position(item,offset,i,j)
        if numeric_token(token)==result:
            winners.append(j)
    require(winners,'no extremum')
    return dict(op='table_'+m[1],row=i,original_row=i+offset,columns=winners,
                value=str(result),operands=len(tokens))


def _cell(item,parsed,ident,packet):
    cells=[x for x in parsed['cells'] if x['id']==ident]
    require(len(cells)==1,'unresolved extremum or mutation cell')
    a=cells[0]
    i,j=(a['col'],a['row']) if a['group'].startswith('r') else (a['row'],a['col'])
    _table_position(item,len(item['table_ori'])-len(item['table']),i,j)
    require(a['raw']==item['table'][i][j] and a['unit'] and a['period'],'unverified unit or period')
    ev={e['id']:e['text'] for e in packet['evidence']}
    require(ev.get(a['ref'])==parsed['evidence'][a['ref']],'row not supplied')
    return a


def _label_for(item,cell):
    if not cell['group'].startswith('r'):
        return cell['metric']
    i,j=cell['col'],cell['row']
    return _label(item['table'][i][0],j,item['table'][0][j],cell['period'])[0]


def _statement(item,anchor,operand,kind):
    unit=UNITS[anchor['unit']] if kind=='Unit' else anchor['unit']
    desc=show(operand['value'],unit)
    return f" The cited {anchor['period']} figure for {_label_for(item,anchor)} is {desc}."


def repair(packet,finqa,row,propagated=False):
    """One standard packet and its original row. Propagated errors keep their actual formula inputs."""
    expr=finqa['qa']['program']
    claim=packet['claim']
    if not EXTREME.fullmatch(expr) or ' The cited ' not in claim:
        return claim,None
    kind=row['kind']
    if propagated and kind!='Control':
        return claim,None
    require(finqa['id']==row['base_id'] and row['source']['program']==expr and
            packet['question']==finqa['qa']['question'],'different question')
    validate(packet,'B')
    loc=locate(finqa,expr)
    parsed=s2(finqa)
    old=row['source']['anchor']
    require(old and old==_cell(finqa,parsed,old['id'],packet),'stale table anchor')
    # Stable tie-break by physical source order, without model-dependent choices.
    col=loc['columns'][0]
    ref=f"{finqa['filename']}#table_{loc['row']}"
    new=_cell(finqa,parsed,ref+':c'+str(col),packet)
    require(old['ref']==ref and old['unit']==new['unit'],'unresolved extreme dimension')
    old_value=row['source']['mutation'] if kind in ('Period','Metric') else old
    require(old_value==_cell(finqa,parsed,old_value['id'],packet),'stale substitution')
    prefix=answer(packet['assertion'])
    previous=prefix+_statement(finqa,old,old_value,kind)
    replacement=new
    if kind=='Period':
        replacement=old_value if (old_value['period']!=new['period'] and
                                  D(old_value['value'])!=D(new['value'])) else old
        require(replacement['period']!=new['period'] and replacement['ref']==new['ref'] and
                replacement['metric']==new['metric'] and replacement['group']==new['group'],
                'no compatible period on the same row')
    if kind=='Metric':
        replacement=_cell(finqa,parsed,old_value['ref']+':c'+str(col),packet)
        require(replacement['ref']!=new['ref'] and replacement['metric']!=new['metric'] and
                replacement['period']==new['period'] and replacement['group']==new['group'] and
                abs(replacement['row']-new['row'])==1,'no compatible same-period metric on original row')
    if kind in ('Period','Metric'):
        require(D(replacement['value'])!=D(new['value']) and replacement['unit']==new['unit'],
                'degenerate extremum fault')
    if kind=='Unit':
        require(new['unit'] in UNITS and D(new['value'])!=0,'degenerate magnitude fault')
    fixed=prefix+_statement(finqa,new,replacement,kind)
    require(claim in (previous,fixed),'statement not bound to source')
    check_pair(project(packet,'C'),dict(packet,claim=fixed))
    return fixed,dict(base_id=finqa['id'],kind=kind,location=loc,old_anchor=old['id'],
                      new_anchor=new['id'],old_operand=old_value['id'],new_operand=replacement['id'],
                      old_claim=claim,new_claim=fixed)


def formal_index(index,standard_families,*,changes=None):
    """Use the pre-screened family map before discarding program information.
    The standard and propagated control share a packet if already deduplicated.
    No ID, program, or truth field from these maps enters the visible payload.
    """
    targets={}
    ctrl={}
    for rows,item in standard_families:
        if not item or not EXTREME.fullmatch(item.get('qa',{}).get('program','')):
            continue
        for r in rows:
            if r['track']!='S2':continue
            require(r['id'] not in targets and r['base_id']==item['id'],'duplicate or mismatched id')
            targets[r['id']]=(item,r)
            if r['kind']=='Control':
                ctrl[held_id(project(r['visible'],'C'))]=(item,r)
    out={}
    for key,entry in index.items():
        tr,mode,h=key
        packet=entry['visible']
        require(held_id(packet)==h,'stale input index')
        updated=key
        if tr=='S2' and mode=='B':
            links=[targets[i] for i,section,k in entry['refs'] if section=='standard' and i in targets]
            if not links and entry['label']:
                bound=ctrl.get(held_id(project(packet,'C')))
                if bound:links=[bound]
            if links:
                require(len(links)==1,'ambiguous extreme source')
                item,row=links[0]
                require(all(k==row['kind'] for i,section,k in entry['refs']),'mixed fault semantics')
                claim,audit=repair(packet,item,row)
                packet=dict(packet,claim=claim)
                updated=tr,mode,held_id(packet)
                if updated!=key and changes is not None:
                    changes.append(dict(**audit,old_sha256=h,new_sha256=updated[2],refs=entry['refs']))
        require(updated not in out,'extreme presentation collision')
        out[updated]=dict(entry,visible=packet)
    require(len(out)==len(index),'presentation count drift')
    return out


def training_claim(packet,finqa,audit):
    """R9 training lists all inputs, unlike the standard single-anchor explanation.
    Verify inclusion of the extremum instead of hiding injected changes to other columns.
    Returns the original text and a checked summary. Requires the linked local R7 trace.
    """
    expr=finqa['qa']['program']
    if not EXTREME.fullmatch(expr) or ' figure' not in packet['claim']:
        return packet['claim'],None
    import r6_fin
    import r7_fin
    from r9_axis import fix_train
    from fin_program import program_check
    require(audit['original_source_id']==finqa['id'] and packet['id']==audit['id'] and
            packet['question']==finqa['qa']['question'],'unbound training input')
    loc=locate(finqa,expr)
    spec=program_check(finqa['qa'],finqa['table'])
    offset=loc['original_row']-loc['row']
    positions,_=r6_fin._bindings(finqa,spec,offset)
    desc=r7_fin.descriptions(finqa,offset,positions)
    key=(f"table_{loc['row']}",loc['columns'][0])
    require(key in desc,'extreme input not described')
    require(any(o['column_index']==key[1] and o['raw_value']==positions[key]['raw_value']
                for o in audit['operands']),'missing source position')
    replace=None
    trace=audit['trace']
    if audit['scenario'] in ('propagated','statement_only'):
        old=trace['replaced']
        k,=[k for k,z in positions.items() if tuple(old['ref'])==tuple(z['ref']) and
            old['column_index']==z['column_index'] and old['raw_value']==z['raw_value']]
        val=desc[k]['value'] if audit['error_type']=='Unit' else D(trace['input_after'].rstrip('%'))
        replace=(k,val,trace['to_unit'])
    suffix=r7_fin.statement(desc,replace)
    prefix,sep,_=packet['claim'].partition('. The ')
    require(sep,'missing training answer boundary')
    expected,_=fix_train(dict(packet,claim=prefix+'.'+suffix),audit)
    require(expected==packet['claim'],'candidate description mismatch')
    return expected,dict(extreme=loc,listed_columns=len(desc),injected_at_extreme=bool(replace and replace[0]==key))
