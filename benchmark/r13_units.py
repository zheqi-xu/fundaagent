"""B-only display repair. No labels, decisions, question IDs or private sources are used."""
import re
from r13_render import validate, held_id, check_pair, project, require

SCALE = {'thousand':3, 'million':6, 'billion':9}
MONEY = re.compile(r'\$|\b(?:dollars?|usd)\b', re.I)
MAG = re.compile(r'\b(thousand|million|billion)s?\b', re.I)
# Match an entire explanation and its scale, never the answer or evidence.
FIGURE = re.compile(
    r' The (?:cited )?(?P<period>\d{4}) figure for (?P<label>(?:(?!\. The )[^\n])+?) is '
    r'(?P<n>[+-]?\d+(?:\.\d+)?) (?P<scale>thousand|million|billion)\.(?= The |$)')

def plain(text):
    return ' '.join(re.sub(r'<[^>]+>', '', text).lower().split())

def money_scale(header):
    """Only an unambiguous monetary heading can be misapplied here."""
    text = plain(header)
    scales = set(MAG.findall(text))
    return next(iter(scales)) if MONEY.search(text) and len(scales)==1 else None

def dimension(label):
    """Recognize counts and measures, never infer a scale from a question or number."""
    text = re.sub(r'\s*(?:\(\d+\)|(?<=[a-z])\d+)$', '', plain(label))
    if MONEY.search(text) or re.search(r'\b(?:notes due|basis point|charges?|awards?|impact|'
                  r'increase in|decrease in|change in)\b',text):return None
    if re.search(r'\d\s*%',text):return None  # e.g. a note paying a 5% coupon
    if '%' in text or re.search(r'^(?:percent(?:age)? of )|\bpercent(?:age)?$',text):return '%'
    # The word "ratio" alone does not imply percentage points.
    if re.search(r'\b(?:ratio|rate|yield)$',text):return ''
    if re.search(r'\b(?:costs?|expenses?|payroll|benefits?|compensation|'
            r'wages?|salaries|revenues?|income|payments?|fair value|proceeds|capital|amount|'
            r'impact|price|fee|dividends?|rent|liabilit\w*|taxes)\b',text):
        return None
    if re.search(r'\b(?:employees?|staff|head\s*count|workforce|personnel)\b',text):
        return 'employees'
    if re.search(r'\b(?:per|in)\s+(?:common\s+)?share\b|\bshare[- ]based\b', text):
        return None
    if re.search(r'\b(?:number of (?:common |preferred )?shares|shares (?:outstanding|issued|used)|'
                 r'outstanding (?:common |preferred )?shares|average (?:common |preferred )?shares|'
                 r'weighted[- ]average (?:number of )?(?:common |diluted |basic )?shares|'
                 r'(?:common |preferred )?stock issued and outstanding)\b',text) or text=='shares':
        return 'shares'
    if re.search(r'\b(?:square feet|square foot|sq\.?\s*ft|square footage)\b', text):return 'square feet'
    if re.search(r'\b(?:square met(?:er|re)s?|sq\.?\s*m)\b',text):return 'square meters'
    if re.search(r'\bacres?\b',text):return 'acres'
    if re.search(r'\b(?:life|term|duration|maturity)\b.*\byears?\b',text):return 'years'
    return None

def evidence_tables(packet):
    if 'rows' in packet:
        headers={}
        for row in packet['rows']:
            if row['kind'] in ('header','unit'):
                headers.setdefault((row['doc'],row['block_id']),[]).append(row['text'])
        for row in packet['rows']:
            if row['kind']=='row':
                yield ' '.join(headers.get((row['doc'],row['block_id']),[])),row['text']
    else:
        for row in packet['evidence']:
            header,sep,values=row['text'].partition('\n')
            if sep:yield header,values

def repair(packet):
    """Return a new claim and audit. Keep the original Unit multiplier, including 1/1000."""
    claim=packet['claim']
    edits=[]
    def replace(m):
        label=plain(m['label'])
        unit=dimension(label)
        if unit is None or MAG.search(label):return m[0]
        originals=set()
        for header,line in evidence_tables(packet):
            if plain(line.split('|',1)[0])!=label:continue
            scale=money_scale(header)
            if not scale or m['period'] not in header:continue
            # Preserve explicit local scales (e.g. "shares in thousands").
            if re.search(r'(?:shares|employees|staff|feet|meters|acres)(?: and dollars)?\s+(?:in\s+)?'
                         r'(?:thousands|millions|billions)',plain(header)):
                continue
            originals.add(scale)
        if not originals:return m[0]
        require(len(originals)==1,'ambiguous nonmonetary heading')
        inherited=originals.pop()
        delta=SCALE[m['scale']]-SCALE[inherited]
        require(delta in (-3,0,3),'unknown magnitude multiplier')
        if unit=='%':
            suffix='%' + {-3:' × 0.001',0:'',3:' × 1000'}[delta]
        else:
            suffix={-3:' × 0.001',0:'',3:' thousand' if unit else ' × 1000'}[delta]
            if unit:suffix+=' '+unit
        edits.append(dict(label=label,period=m['period'],old=m['scale'],new=suffix.strip(),
                          dimension=unit or 'dimensionless',power10=delta))
        return m[0][:m.end('n')-m.start()]+suffix+'.'
    return FIGURE.sub(replace,claim),edits

def visible(packet,mode):
    validate(packet,mode)
    if mode=='C':return packet
    claim,edits=repair(packet)
    if not edits:return packet
    corrected=dict(packet,claim=claim)
    check_pair(project(packet,'C'),corrected)
    require(not repair(corrected)[1],'unstable explanation')
    return corrected

def formal_index(index):
    """Preserve every case and its links. Re-hash corrected B before any method sees it."""
    out={}
    for (track,mode,key),entry in index.items():
        packet=entry['visible']
        require(held_id(packet)==key,'input index mismatch')
        fixed=visible(packet,mode)
        updated=track,mode,held_id(fixed)
        require(updated not in out,'B unit correction caused a collision')
        out[updated]=dict(entry,visible=fixed)
    return out
