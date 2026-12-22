"""Eligibility is about locating evidence, not evaluating a model. CP1 only."""
import re, unicodedata as ud
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from base import sha
from collections import Counter

def fix(s):
    s=str(s or '')
    if 'â' in s or 'Â' in s:
        try:s=s.encode('latin1').decode('utf8')
        except (UnicodeEncodeError, UnicodeDecodeError):pass
    return ud.normalize('NFKC',s).replace('−','-').replace('–','-').replace('—','-')
def flat(s):return re.sub(r'[^a-z0-9]','',fix(s).casefold())
def compact(s):return ''.join(fix(s).split()).casefold()
NUM=r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+'
N=re.compile(r'(?<![\w.])(?:[-+−]\s*)?(?:\(\s*)?(?:\$\s*)?(?:'+NUM+r')(?:\s*%|\s*\))?(?![\w]|\.\d)')
ANS=re.compile(r'(?i)\s*(?:roughly|approximately|about|approx\.?|~|≈)?\s*[-+(]?\s*(?:us\$|usd|\$|€|£)?\s*[-+(]?\s*(?:'+NUM+r')\s*\)?\s*(?:%|x|times|percent(?:age points?)?|bps|basis points?|days?|years?|months?|(?:(?:us)?dollars?|usd|shares)|(?:k|m|mm|bn|b|thousands?|millions?|billions?|trillions?)(?:\s*(?:usd|dollars?|shares))?)?\s*\)?[.]?\s*')
YEAR=re.compile(r'(?<!\d)(?:19|20)[0-9]{2}(?!\d)')
def number(s):
    s=fix(s)
    x=re.search(NUM,s)
    if not x:return None
    return Decimal(x[0].replace(',',''))*(-1 if '-' in s[:x.start()] or '(' in s[:x.start()] else 1)
def scalar(a):
    s=fix(str(a)).strip()
    if not ANS.fullmatch(s) or s.count('(')!=s.count(')') or sum(s.count(c) for c in '(-+')>1:return None
    return number(s)
def bounds(page,text):
    # Exact run in the stated original page, discount whitespace only.
    raw=text.strip()
    if not raw:return None
    i=page.find(raw)
    if i>=0 and page.count(raw)==1:return i,i+len(raw)
    offsets=[k for k,c in enumerate(page) if not c.isspace()]
    a=''.join(page[i] for i in offsets)
    b=''.join(text.split())
    if not b or a.count(b)!=1:return None
    i=a.index(b)
    return offsets[i],offsets[i+len(b)-1]+1
def named_lines(j):
    # Use the benchmark's human annotation as a source locator, not model input.
    rows=[]
    for line in fix(j).splitlines():
        m=re.search(r'(?:line item name.{0,90}?\bwas\s*:|line item named\s*:|line item (?:of|called)\s*:?)\s*(.+)$',line,re.I)
        if m:
            name=m[1].strip(" .\"'“”")
            if len(flat(name))>=3:rows.append(name)
    return list(dict.fromkeys(rows))
def year_header(page,offset):
    dates=[]
    for m in YEAR.finditer(page[:offset]):
        if m[0] not in dates:dates.append(m[0])
    return dates
def power_allowed(q,pg,power):
    if power==0:return True
    target=(q['question']+' '+q['answer']).lower()
    def factor(s):
        raw=flat(s)
        return {n for n,u in [(3,'thousand'),(6,'million'),(9,'billion'),(12,'trillion')] if u in raw}
    if abs(power)==2:return bool(re.search(r'percent|%',target,re.I))
    return any(a-b==power for a in factor(pg) or {0} for b in factor(target) or {0})
def cells(page,lo,hi,name):
    items=[]
    for m in re.finditer(r'[^\n\r]+',page[lo:hi]):
        if m[0].strip():items.append((lo+m.start(),lo+m.end()))
    found=[]
    key=flat(name)
    for i,(a,b) in enumerate(items):
        # A label may wrap but must start a row and end at the first value.
        for k in range(i,min(i+3,len(items))):
            z=items[k][1];s=page[a:z]
            if not flat(s).startswith(key):continue
            cut=None
            for n in range(1,len(s)+1):
                h=flat(s[:n])
                if h==key:cut=a+n;break
                if len(h)>len(key):break
            if cut is None:continue
            # Do not count note references as data.
            if re.match(r'\s*\(\s*(?:note\s*)?\d{1,2}\s*\)\s*[A-Za-z]',page[cut:z],re.I):continue
            first=z
            for x,y in items[k+1:k+21]:
                if re.search('[a-zA-Z]',page[x:y]):break
                first=y
            run=page[cut:first]
            if re.search('[A-Za-z]',run):continue
            if len(run)>500:continue
            loc=[]
            for hit in N.finditer(run):
                part=hit[0];start=cut+hit.start();end=cut+hit.end()
                if re.fullmatch(r'\s*\(\d{1,2}\)\s*',part) and not loc and run[hit.end():].lstrip().startswith('$'):continue
                loc.append([start,end])
            if not loc:continue
            years=year_header(page,a)
            if not years:continue
            found.append(dict(kind='named_row_cells',label=[a,cut],cells=loc,header_years=years,raw_label=page[a:cut]))
            break
    return found
STOP=set('the and for what from which per fiscal year millions thousands billions amount company give based statement answer income financial using please report page information your have first last this with their detail shown only state units dollars what was were during how assets balance sheet here according figures assume are that primarily rely response following'.split())
def direct(page,lo,hi,q,target):
    # Only numbers explicitly printed with unique contextual support.
    terms={w for w in re.findall('[a-z]{3,}',q.lower()) if w not in STOP}
    if not terms or target==0:return []
    cand=[]
    for m in N.finditer(page,lo,hi):
        if number(m[0])!=target or YEAR.fullmatch(m[0]):continue
        start=m.start();end=m.end()
        a=max(lo,page.rfind('\n',lo,start)+1)
        b=page.find('\n',end,hi)
        b=b if b>=0 else hi
        txt=page[a:b]
        # Compact narrative: require an entire bounded sentence or a labelled numeric row.
        clause=txt
        if len(txt)>440:
            nearby=[z for z in re.finditer(r'[^.!?]+(?:[.]\d+[^.!?]*)*[.!?](?=\s|$)',txt) if a+z.start()<=start and a+z.end()>=end]
            if len(nearby)!=1:continue
            x=nearby[0];b=a+x.end();a+=x.start();clause=page[a:b]
        if not re.search('[a-zA-Z]',clause):
            prev=list(re.finditer(r'[^\r\n]+',page[lo:a]))
            prev=[p for p in prev if re.search('[A-Za-z]',p[0])]
            if not prev:continue
            a=lo+prev[-1].start();clause=page[a:b]
        if len(clause)>440 or len(re.findall('[A-Za-z]',clause))<5:continue
        if not any(t in flat(clause) for t in terms):continue
        is_sentence=bool(re.search(r'[.!?]\s*$',clause))
        if not is_sentence and not year_header(page,start):continue
        cand.append(dict(kind='explicit_sentence' if is_sentence else 'explicit_row_cell',span=[a,b],cells=[[start,end]]))
    return cand
def locate(q,meta,pdfs):
    amount=scalar(q.get('answer'))
    if amount is None:return 'not_scalar',None
    ev=q.get('evidence') or []
    doc=q.get('doc_name')
    if not ev or not doc or any(e.get('doc_name',e.get('evidence_doc_name'))!=doc for e in ev):return 'not_single_document',None
    if doc not in meta or doc.casefold() not in pdfs or any(i['company']!=q['company'] for i in meta[doc]):return 'missing_document_metadata',None
    if amount==0 and re.search(r'\bif\b.{0,180}\b(?:zero|0)\b',q['question'],re.I):return 'zero_by_absence',None
    pages=[]; refs=[]
    for e in ev:
        pn=e.get('evidence_page_num');p=e.get('evidence_text_full_page');txt=e.get('evidence_text')
        if type(pn)!=int or pn<0 or not p or not txt:return 'page_or_excerpt_missing',None
        span=bounds(p,txt)
        if not span:return 'excerpt_not_unique_on_page',None
        pages.append((p,*span))
        refs.append(dict(page_zero=pn,page_one=pn+1,excerpt=list(span),page_sha256=sha(p.encode()),locations=[]))
    labels=named_lines(q.get('justification'))
    n_tag=len(re.findall(r'(?im)^\s*metric\s*\d+\s*:',fix(q.get('justification'))))
    derived='numerical' in str(q.get('question_reasoning')).lower() or n_tag>0 or 'calculated' in fix(q.get('justification')).lower()
    if n_tag and (n_tag!=len(labels)):return 'incomplete_operand_annotation',None
    if labels:
        for name in labels:
            matches=[(i,x) for i,p in enumerate(pages) for x in cells(*p,name)]
            if not matches:return 'row_not_located',None
            if len({tuple(compact(pages[i][0][s:e]) for s,e in x['cells']) for i,x in matches})!=1:return 'ambiguous_row',None
            i,hit=matches[0]
            refs[i]['locations'].append(hit)
        if derived and not n_tag:return 'operand_list_unverified',None
        if not derived:
            # Direct answers require an anchored value; allow only unit factors and declared precision.
            chosen=[]
            for ref,pg in zip(refs,pages):
                for hit in ref['locations']:
                    for s,e in hit['cells']:
                        v=number(pg[0][s:e])
                        if v is None:continue
                        for power in (-9,-6,-3,-2,0,2,3,6,9):
                            if not power_allowed(q,pg[0],power):continue
                            val=v*(Decimal(10)**power)
                            if 'capital expenditure' in q['question'].lower() and amount>=0:val=abs(val)
                            if val.quantize(Decimal(1).scaleb(amount.as_tuple().exponent),rounding=ROUND_HALF_UP)==amount:
                                chosen.append((hit,s,e));break
            if len(chosen)!=1:return 'direct_value_not_unique',None
            hit,s,e=chosen[0];hit['answer_cell']=[s,e]
    elif not derived:
        matches=[(i,v) for i,p in enumerate(pages) for v in direct(*p,q['question'],amount)]
        if len(matches)!=1:return 'no_unique_explicit_value',None
        i,hit=matches[0];refs[i]['locations'].append(hit)
    else:return 'operand_list_unverified',None
    if any(not x['locations'] for x in refs):return 'orphan_evidence_page',None
    return 'eligible',dict(document=doc,source_fy=sorted({v['doc_period'] for v in meta[doc]}),method=('derived' if derived else 'direct'),refs=refs)
