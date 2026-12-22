"""Only normalize the supplied question. Never read a split or use a test-specific lookup."""
import re
from decimal import Decimal as D
from base import blob,sha
from eligibility import number,scalar,YEAR
from fin_program import program_check
from s1_arithmetic import mutate

def tidy(s):return ' '.join(str(s).split())
def code(s):return re.sub('[^a-z0-9]','',s.lower())
def scales(text):
    s=set(re.findall(r'\b(thousand|million|billion)s?\b',text.lower()))
    return next(iter(s)) if len(s)==1 else ''
def year(text):
    years=YEAR.findall(text)
    return years[0] if len(years)==1 else ''
def cut(text):
    # The FinQA release sometimes repeats negative and percentage values in parentheses.
    t=tidy(text)
    m=re.fullmatch(r'\$?\s*([-+]?(?:\d+(?:\.\d+)?|\.\d+))\s*(%)?\s*(?:\(\s*([\d.]+)\s*(%)?\s*\))?',t)
    if not m:return
    if m[3] and (m[1].lstrip('-+')!=m[3] or m[4]!=m[2] or (not m[2] and not m[1].startswith('-'))):return
    return m[1],m[2] or ''
def cell(ident,ref,metric,period,val,unit,table,row,col,raw,group):
    return dict(id=ident,ref=ref,metric=metric,period=period,value=str(val),unit=unit,table=table,
                row=row,col=col,raw=raw,group=group)
def assemble(item):
    if 'record' in item:return s1(item)
    return s2(item)

def s2(item):
    qa=item['qa'];q=qa['question'];doc=item['filename']
    gold=qa['gold_inds'];t=item['table'];h=t[0]
    p=program_check(qa,t)
    evidence={};cells=[];notes=[];refs=[]
    if 'table_0' in gold:
        refs.append(f'{doc}#table_0')
        evidence[refs[-1]]=' | '.join(h)
    for j,row in enumerate(t[1:],1):
        loc=f'{doc}#table_{j}'
        evidence[loc]=' | '.join(h)+'\n'+' | '.join(row)
        if f'table_{j}' in gold:refs.append(loc)
        if not row or len(row)!=len(h):continue
        for k,raw in enumerate(row[1:],1):
            parsed=cut(raw)
            if not parsed:continue
            rh,ch=tidy(row[0]),tidy(h[k])
            ry,cy=year(rh),year(ch)
            if bool(ry)==bool(cy):continue
            metric=ch if ry else rh
            axis=rh if ry else ch
            if not metric or not re.search('[a-zA-Z]',metric):continue
            v,pct=parsed
            unit=pct or scales(' '.join((h[0],ch,rh)))
            # A row reporting percentages, shares or another measure cannot inherit a monetary scale.
            if not pct and re.search(r'per share|percent|\%|ratio|margin|rate\b|except',metric+' '+h[0],re.I):unit=''
            rowid,colid=(k,j) if ry else (j,k)
            group=('r' if ry else 'c')+code(YEAR.sub('',axis))
            cells.append(cell(f'{loc}:c{k}',loc,metric,ry or cy,v,unit,doc,rowid,colid,raw,group))
    for key,original in gold.items():
        if key.startswith('text_'):
            loc=f'{doc}#{key}';evidence[loc]=original;refs.append(loc)
    if not refs:raise ValueError('missing_source')
    issue=p['issue']
    anchors=[]
    for c in cells:
        if c['ref'] not in refs:continue
        value=D(c['value'])
        if not any(D(token.rstrip('%'))==value and (not token.endswith('%') or c['unit']=='%') for token in p['arguments']):continue
        if sum(x['ref'] in refs and D(x['value'])==value for x in cells)!=1:continue
        anchors.append(c)
    unit=p['suffix']
    if not unit and not issue:
        unit=scales(str(qa['answer'])) or (scales(q) if not re.search(r'ratio|percent|growth|per share|%',q,re.I) else '')
    if issue:
        notes.append(issue)
    change=p['arithmetic']
    arguments=p['arguments']
    if change:
        # Require every literal (including its sign) to occur in cited data; do not use display-only constants.
        evidence_text='\n'.join(evidence[k] if '#text_' in k else evidence[k].split('\n')[-1] for k in refs)
        evidence_text=re.sub(r'(-[\d.]+)\s*\(\s*[\d.]+\s*\)',r'\1',evidence_text)
        def bound(tok):
            literal=tok.rstrip('%')
            return bool(re.search(r'(?<![\d.\-])'+re.escape(literal)+r'(?!\d|\.\d)',evidence_text))
        if not arguments or not all(bound(t) for t in arguments):
            change=None
            notes.append('unresolved_literal_binding')
        else:change['inputs']=refs
    if notes:
        anchors=[]
    return dict(track='S2',doc=doc,base_id=item['id'],company=doc.split('/')[0],question=q,
          evidence=evidence,refs=refs,cells=cells,anchors=anchors,calculation='derived',
          value=p['value'],unit=unit,change=change,notes=notes,arguments=arguments,
          source=dict(document=doc,answer=qa['answer'],exe_ans=qa['exe_ans'],program=qa['program'],
                      gold_source_ids=list(gold),sha256=sha(blob(item))))
def adjacent(pg,k,end,h):
    """Only the immediately following, intact numeric row of equal width."""
    region=pg[k:min(end,k+520)]
    title=re.match(r'\s*([A-Za-z][^\n\r]{2,145})[\r\n]',region)
    if not title:return
    label=title[1].strip()
    if re.search(r'[\d$%]|per\s*share|average\s*shares|EPS|:|weighted|margin|rates?',label,re.I):return
    fields=[];pos=title.end()
    for _ in h:
        m=re.compile(r'\s*((?:\$\s*)?(?:\([\d,]+\)|-?[\d,]+))(?=\s|$)').match(region,pos)
        if not m:return
        fields.append((k+m.start(1),k+m.end(1)));pos=m.end()
    if re.match(r'\s*[$\d(]',region[pos:]):return
    return k+title.start(1),label,fields

def s1(item):
    rec=item['record'];q=rec['question'];loc=item['locator'];doc=loc['document']
    refs=[];cells=[];evidence={}
    for ref,e in zip(loc['refs'],rec['evidence'],strict=True):
        pg=e['evidence_text_full_page']
        assert sha(pg.encode())==ref['page_sha256']
        page=f"{doc}#p{ref['page_one']}"
        start,end=ref['excerpt']
        for j,row in enumerate(ref['locations']):
            if row['kind']!='named_row_cells':
                i,k=row['span'];ident=f'{page}:{i}-{k}'
                evidence[ident]=tidy(pg[i:k]);refs.append(ident)
                continue
            i=row['label'][0];k=row['cells'][-1][1]
            ident=f'{page}:{i}-{k}'
            h=row['header_years'];metric=tidy(row['raw_label'])
            if pg[row['label'][1]:row['label'][1]+1]==')' and metric.count('(')>metric.count(')'):metric+=')'
            unit=scales(pg[start:min(i,start+400)])
            if not unit and 'millions' in pg[start:min(i,start+400)].lower():unit='million'
            evidence[ident]=f"{' | '.join(h)} | {unit}\n{tidy(pg[i:k])}"
            refs.append(ident)
            if len(h)!=len(row['cells']):continue
            for c,(yr,(a,b)) in enumerate(zip(h,row['cells'])):
                raw=pg[a:b];v=number(raw)
                if v is None:continue
                u='%' if '%' in raw else unit
                cells.append(cell(f'{page}:{a}-{b}',ident,metric,yr,v,u,page,2*j,c,raw,'fy'))
            extra=adjacent(pg,k,end,h)
            if not extra or not unit:continue
            i2,label,positions=extra;k2=positions[-1][1]
            if any(z.get('label',[None])[0]==i2 for z in ref['locations']):continue
            ident2=f'{page}:{i2}-{k2}'
            evidence[ident2]=f"{' | '.join(h)} | {unit}\n{tidy(pg[i2:k2])}"
            for c,(yr,(a,b)) in enumerate(zip(h,positions)):
                raw=pg[a:b];v=number(raw)
                if v is not None:cells.append(cell(f'{page}:{a}-{b}',ident2,label,yr,v,unit,page,2*j+1,c,raw,'fy'))
    ma=scalar(rec['answer'])
    assert ma is not None
    cited=[c for c in cells if c['ref'] in refs]
    change=mutate(q,cited,rec['answer']) if loc['method']=='derived' else None
    if change:
        anchors=[c for c in cells if c['id'] in change['inputs']]
    else:
        anchors=[c for c in cited if loc['method']=='direct' and abs(D(c['value']))==abs(ma) and c['period'] in q]
    unit='%' if '%' in rec['answer'] else scales(rec['answer']) or (scales(q) if '$' in rec['answer'] else '')
    if '$' in rec['answer']:unit=('USD '+unit).strip()
    notes=[]
    if re.search('change',q,re.I) and 'margin' in q.lower() and '%' in rec['answer'] and 'percentage point' not in q.lower():
        notes.append('relative_or_percentage_points')
    if 'return on assets' in q.lower() and any('attributable' in c['metric'].lower() for c in cells) and 'attributable' not in q.lower():
        notes.append('income_scope')
    return dict(track='S1',doc=doc,base_id=rec['financebench_id'],company=rec['company'],question=q,
          evidence=evidence,refs=refs,cells=cells,anchors=anchors,calculation=loc['method'],
          value=format(ma,'f'),unit=unit,change=change,notes=notes,
          source=dict(document=doc,answer=rec['answer'],locator=loc,sha256=sha(blob(item))))
