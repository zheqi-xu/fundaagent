"""仅修补 B 说明句量纲。按可见表头和对应行定位，不读取题号、金标或模型结果。"""
from collections import defaultdict
import re

from r13_render import validate, held_id, check_pair, project, require
from r13_units import SCALE, MAG, plain

# 有意保留说明句数值以及已有量级，包含 Unit 故障的错误量级。绝不改主答案。
FIGURE = re.compile(
    r' The (?:cited )?(?P<period>\d{4}) figure for (?P<label>(?:(?!\. The )[^\n])+?) is '
    r'(?P<n>[+-]?\d+(?:\.\d+)?)(?: (?P<scale>thousand|million|billion))?\.(?= The |$)')
CURRENCY = re.compile(r'[$¥£€]|\b(?:dollars?|usd|eur|gbp|jpy|rmb|hkd)m?\b', re.I)
COL = re.compile(r', column ([1-9]\d*)(?: \((.+)\))?$')
# 识别实物量、时间分母以及面积；不能用表头第一行简单覆盖其他列的不同单位。
QUANTITY = re.compile(
    r'\b(?P<dim>barrels? of oil equivalent|barrels?|bbls?|cans and packs|cans|packs|'
    r'acres?|square\s*(?:feet|foot|footage|met(?:er|re)s?)|sq\.?\s*(?:ft|m)|'
    r'british thermal units?|mmbtu|cubic feet|cubic met(?:er|re)s?|'
    r'(?:metric |short |long )?ton(?:ne)?s?|gallons?|ounces?|pounds?|'
    r'(?:kilomet(?:er|re)s?|miles)|kwh|mwh|gwh|kg|employees?|subscribers?|'
    r'customers?|transactions|shares?|rsus|stock options|restricted stock units|'
    r'securities|packages?|units|tickets|passengers?|cards|berths|cruise guests|mmbbls?|bcf|mmboe)\b'
    r'(?:\s*(?:per\s+|/\s*)(?P<den>calendar day|day|hour|week|month|year|employee|mile|customer|unit)\b)?')
VALUE = re.compile(r'\b(?:cost|costs|expenses?|revenues?|sales price|income|profits?|'
                   r'price|value|fee|margin|tax|proceeds|payments?|per share|per gallon|'
                   r'per barrel|per unit|per employee|per option|per acre|percent(?:age)?|ratio)\b|%')
DIM_ALIASES={'bbl':'barrels','bbls':'barrels','square footage':'square feet',
             'square foot':'square feet','sq ft':'square feet','sqft':'square feet',
             'sq m':'square meters','sqm':'square meters','rsus':'restricted stock units',
             'kwh':'kWh','mwh':'MWh','gwh':'GWh','mmbtu':'MMBtu','mmbbls':'MMbbls',
             'mmbbl':'MMbbl','bcf':'Bcf','mmboe':'MMboe'}


def dimensions(text):
    """仅识别明确的数量表述。含金额、比率或不明确分母时保留原状。"""
    text=re.sub(r'(?:number|total)\s*of\s*shares?|ofshares?(?=purchased|\b)', ' number of shares ',plain(text))
    text=re.sub(r'(?:securities)(?=to\b|remaining\b)','securities ',text)
    text=re.sub(r'(?<=[a-z])subscribers\b',' subscribers',text)
    text=text.replace('cruiseguests',' cruise guests').replace('berthsmarketed',' berths marketed')
    text=re.sub(r'square(?=feet|foot|metres|meters)','square ',text)
    if CURRENCY.search(text) or VALUE.search(text):
        return set()
    result=set()
    for m in QUANTITY.finditer(text):
        if re.match(r'\s*(?:per\b|/)',text[m.end():]):
            # 部分识别会误删真实分母。
            return set()
        dim=m['dim'].replace('.','')
        if dim=='securities' and not re.search(r'\bnumber of securities\b',text):continue
        if dim in {'shares','share','customers','customer','units','employees','employee',
                   'securities','transactions','stock options','restricted stock units','rsus'}:
            if not (re.search(r'\b(?:number of|quantity of|thousands?|millions?|billions?|'
                              r'outstanding|authorized|issued|total number)\b',text)
                    or text.strip(' :()')==dim):
                continue
        dim=DIM_ALIASES.get(dim,dim)
        if m['den']:dim+=' per '+m['den']
        result.add(dim)
    return result


def split(line):
    return [plain(v) for v in line.split('|')]


def tables(packet):
    """每个单元格只继承其所在表的表头、当前章节及实际列位置。"""
    if 'rows' not in packet:
        for row in packet['evidence']:
            header,sep,values=row['text'].partition('\n')
            if sep and '|' in values:
                yield [split(header)],split(values),'',False
        return
    blocks=defaultdict(list)
    for row in packet['rows']:
        if row['kind'] in ('header','unit','row'):
            blocks[row['doc'],row['block_id']].append((row['kind'],split(row['text'])))
    for block in blocks.values():
        shares=any(cells[0] in ('shares authorized','shares outstanding') for k,cells in block if k=='row')
        headers=[]
        section=''
        for kind,cells in block:
            if kind in ('header','unit'):
                headers.append(cells)
            if cells[0].endswith(':') and not any(cells[1:]):
                section=cells[0].rstrip(':')
            elif kind=='row':
                yield tuple(headers),cells,section,shares


def inputs(table,label,period):
    heads,row,section,shares=table
    col=COL.search(label)
    if col:
        i=int(col[1])-1
        if period in row[0] and 0<i<len(row):
            yield i
    elif row[0]==label:
        for i in range(1,len(row)):
            if any(i<len(h) and period in h[i] for h in heads):
                yield i


def resolve(table,label,i):
    heads,row,section,shares=table
    column=' '.join(h[i] for h in heads if len(h)==len(row))
    # 原始多层标题中首格为占位符，第二格为横跨各年的单位说明。
    wide=' '.join(h[1] for h in heads if len(h)==2 and not h[0] and len(row)>2)
    first=' '.join(h[0] for h in heads if h and not h[0].endswith(':'))
    combined=' '.join(' '.join(h) for h in heads)
    local=' '.join((column,wide,first))
    scales=set(MAG.findall(local))
    if not scales:
        scales=set(MAG.findall(combined))
    if len(scales)>1:return None
    scale=next(iter(scales),None)
    # 防止把混合表头中股数的量级套给同表的逐股价格。
    if '$' in row[i] and 'except per share' in combined and 'per ' in section and 'share' in section:
        return 'per_share','per share',scale
    if '$' in row[i] and 'shares in ' in combined and 'per option' in combined and 'exercise price' in column:
        return 'per_option','per option',scale
    if CURRENCY.search(column+' '+row[i]) or '%' in row[i] or VALUE.search(column):
        return None
    if not COL.search(label) and (CURRENCY.search(label) or VALUE.search(label)):
        return None
    if section in ('stock options','restricted stock units'):
        return 'section',section,scale
    units=dimensions(column) | dimensions(wide)
    if not CURRENCY.search(first) and not ('shares in ' in first and 'exercise price' in combined):
        units|=dimensions(first)
    if units & {'Bcf','MMboe','MMbbls','MMbbl','MMBtu'} and scale:
        # 带量级的缩写不能与其他列的量级直接叠加。
        return None
    if len(units)==1:return 'header',units.pop(),scale
    if units or CURRENCY.search(combined):return None
    # 仅量级表头不能自行说明股数，要求目标行或同表有明确股数依据。
    if re.search(r'\b(?:common|preferred) stock (?:issued and outstanding|authorized)\b',label) or (
            shares and re.fullmatch(r'class [a-z0-9-]+ (?:common|preferred) stock',label)):
        return 'share_count','shares',scale
    # 表头只提供量级时，只有明确的行名称可以补足数量单位。
    if not COL.search(label) and scale and not MAG.search(label):
        row_units=dimensions(label)
        if len(row_units)==1:
            return 'row',row_units.pop(),scale
    return None


def repair(packet):
    """可同时用于开发证据包和候选训练记录。仅在说明句与可见原表行列一一对应时处理。"""
    claim=packet['claim']
    if ' figure for ' not in claim:return claim,[]
    rows=list(tables(packet))
    edits=[]
    def replace(m):
        label=plain(m['label'])
        opts={resolve(t,label,i) for t in rows for i in inputs(t,label,m['period'])}
        if len(opts)!=1 or None in opts:return m[0]
        source,unit,expected=opts.pop()
        old=m['scale']
        if bool(old)!=bool(expected):return m[0]
        delta=SCALE.get(old,0)-SCALE.get(expected,0)
        if delta not in (-3,0,3):return m[0]
        if source in ('per_share','per_option'):
            if not old:return m[0]
            prefix='$'
            suffix={-3:' × 0.001',0:'',3:' thousand'}[delta]+' '+unit
        else:
            prefix=''
            suffix=(' '+old if old else '')+' '+unit
        edits.append(dict(label=label,period=m['period'],source=source,dimension=unit,
                          old_scale=old,header_scale=expected,power10=delta,new=suffix.strip()))
        return m[0][:m.start('n')-m.start()]+prefix+m['n']+suffix+'.'
    return FIGURE.sub(replace,claim),edits


def visible(packet,mode):
    validate(packet,mode)
    if mode=='C':return packet
    claim,edits=repair(packet)
    if not edits:return packet
    fixed=dict(packet,claim=claim)
    check_pair(project(packet,'C'),fixed)
    require(not repair(fixed)[1],'unstable B nonmonetary correction')
    return fixed


def formal_index(index):
    out={}
    for (track,mode,key),entry in index.items():
        v=entry['visible']
        require(held_id(v)==key,'unit source drift')
        fixed=visible(v,mode)
        new=track,mode,held_id(fixed)
        require(new not in out,'nonmonetary correction caused a collision')
        out[new]=dict(entry,visible=fixed)
    return out
