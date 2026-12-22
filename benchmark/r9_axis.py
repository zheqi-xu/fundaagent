"""R9 年份在行上的 FinQA 定位修正。只处理传入对象，不访问数据目录。"""
from copy import deepcopy
import re

from eligibility import YEAR
from r6_fin import _plain, _MIXED, _original_value
from single_docs import code, tidy, scales


_GENERIC = re.compile(
    r"(?:total)?(?:amount)?(?:in)?(?:thousands?|millions?|billions?)?(?:of)?(?:dollars?)?|total|year"
)
_DATE = re.compile(
    r"(?:asof|at|fiscal|year|yearended|quarterended)?"
    r"(?:(?:january|february|march|april|may|june|july|august|september|october|november|december)\d*)?"
)


def _label(row, col, head, year):
    """列序包含第一列行名称，按人类习惯自 1 起计。禁止由问题推测缺失的指标。"""
    row,head = tidy(_plain(row)),tidy(_plain(head))
    if YEAR.findall(row) != [year]:
        raise ValueError('row_year_mismatch')
    # 陈述中已含年份，保留行上的其余会计描述。仅年份/日期不足以推断经济指标。
    axis=tidy(YEAR.sub('',row)).strip(' ,;:-')
    bare=bool(_DATE.fullmatch(code(axis)))
    generic=bool(_GENERIC.fullmatch(code(head)))
    label=axis if not bare else ('the year row' if not axis else 'the '+axis+' row')
    if bare or not generic:
        label+=f', column {col+1}'
        if not generic:
            label+=f' ({head})'
    return label,bare


def _meta():
    return dict(changed=False,unresolved=False,row_axis=False,metric_from_row=False,edits=[])


def _record(meta, old, new, row, j, bare):
    meta['row_axis']=True
    meta['unresolved']|=bare
    meta['metric_from_row']|=not bare
    if new!=old:
        meta['changed']=True
        meta['edits'].append(dict(before=old,after=new,row_label=row,column_index=j,
                                  basis='row_locator' if bare else 'row_label'))


def fix_dev(row,finqa_item):
    """返回独立副本和变动摘要。说明句、锚点、替换格、断言保持一致。"""
    out=deepcopy(row)
    meta=_meta()
    if out['track']!='S2':
        return out,meta
    cell=out['source']['anchor']
    if not cell['group'].startswith('r'):
        return out,meta
    if finqa_item['id']!=out['base_id']:
        raise ValueError('wrong_fin_item')
    table=finqa_item['table']
    def resolve(a):
        # single_docs.s2 的逻辑行列与原始表的物理行列相反，按源 ID 反验。
        i,j=a['col'],a['row']
        ref=f"{finqa_item['filename']}#table_{i}"
        if (not a['group'].startswith('r') or a['ref']!=ref or a['id']!=f'{ref}:c{j}'
                or a['raw']!=table[i][j] or a['metric']!=tidy(table[0][j])):
            raise ValueError('transposed_cell_mismatch')
        return _label(table[i][0],j,table[0][j],a['period'])
    before=cell['metric']
    after,bare=resolve(cell)
    _record(meta,before,after,table[cell['col']][0],cell['row'],bare)
    other=out['source']['mutation']
    new_other,_=resolve(other)
    if (out['kind']=='Metric')==(after==new_other):
        raise ValueError('metric_identity_mismatch')
    vis=out['visible']
    op=vis['assertion']['operand']
    if op['metric']!=before or op['period']!=cell['period']:
        raise ValueError('operand_mismatch')
    old=f"The cited {cell['period']} figure for {before} is "
    new=f"The cited {cell['period']} figure for {after} is "
    for obj,k in ((vis,'claim'),(out['propagation'],'statement'),(out['propagation'],'paired_control_claim')):
        if obj[k].count(old)!=1:
            raise ValueError('source_statement_mismatch')
        obj[k]=obj[k].replace(old,new,1)
    op['metric']=cell['metric']=after
    other['metric']=new_other
    return out,meta


def fix_train(packet,audit):
    """从现有训练表的物理行列恢复仅被 R7 写入说明句的指标，不回填引文。"""
    claim=packet['claim']
    meta=_meta()
    if audit['source']!='fin' or ' figure for ' not in claim:
        return claim,meta
    rows={r['row_id']:r for r in packet['rows']}
    heads={}
    for r in packet['rows']:
        if r['kind'] in ('header','unit'):
            heads[(r['doc'],r['block_id'])]=r['text'].split('|')
    edits={}
    for op in audit['operands']:
        if 'column_index' not in op:
            continue
        r=rows[op['row_id']]
        vals=r['text'].split('|')
        header=heads.get((r['doc'],r['block_id']))
        j=op['column_index']
        years=YEAR.findall(_plain(vals[0]))
        if len(years)!=1 or not header or len(header)!=len(vals) or YEAR.search(_plain(header[j])):
            continue
        year=years[0]
        old=_plain(header[j])
        prefix=f"The {year} figure for {old} is "
        if prefix not in claim:
            continue
        if vals[j]!=op['raw_value']:
            raise ValueError('operand_position_mismatch')
        # 与 R7 的 descriptions 一致，未写入结论的输入不应用同名的另一句。
        context=' '.join((header[0],header[j],vals[0]))
        if re.search(r'\b(matur\w*|expir\w*|due|payable in|thereafter|principal payments|scheduled)\b',context,re.I):
            continue
        _,pct=_original_value(op['raw_value'])
        if not pct and (_MIXED.search(context) or not (scales(context) or '$' in vals[j])):
            continue
        after,bare=_label(vals[0],j,old,year)
        replacement=f"The {year} figure for {after} is "
        if prefix in edits and edits[prefix]!=replacement:
            raise ValueError('ambiguous_source_label')
        edits[prefix]=replacement
        _record(meta,old,after,vals[0],j,bare)
    for old,new in edits.items():
        if claim.count(old)!=1:
            raise ValueError('duplicate_training_statement')
        claim=claim.replace(old,new,1)
    return claim,meta
