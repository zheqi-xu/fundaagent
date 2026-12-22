"""Deterministic token budget and input ablations. No labels are used in packing."""
import re, random, hashlib
from collections import Counter
from common import MODEL, model_ok
import sentencepiece as sp
from functools import lru_cache

VARIANTS=('full','claim_only','shuffled','no_header','no_unit_period')
UNITS=re.compile(r'(?i)(?:[$€£¥%]|\b(?:usd|eur|gbp|cny|jpy|dollars?|euros?|yuan|thousands?|millions?|billions?|trillions?|percent(?:age)?|basis points?|bps|mn|bn)\b)')
PERIOD=re.compile(r'(?i)\b(?:(?:FY|CY|Q[1-4]|H[12])\s*[-/]?\s*(?:19|20)?\d{2}|(?:19|20)\d{2}(?:[-/]\d{1,2}){0,2}|(?:FY|Q[1-4]|H[12]|YTD|annual|year|months?|quarters?|fiscal|ended|interim|(?:first|second|third|fourth) quarter|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)|(?:three|six|nine|twelve) months?)\b')
def redact(s):
    return ' '.join(PERIOD.sub(' ',UNITS.sub(' ',s)).split())
def reordered(rows):
    cites={i for i,r in enumerate(rows) if r['cited']}
    high=[i for i in range(len(rows)) if i in cites]
    meta=[i for i,r in enumerate(rows) if r['kind'] in ('header','unit') and i not in cites]
    near=[i for i in range(len(rows)) if i not in cites and i not in meta and any(j in cites and rows[j]['doc']==rows[i]['doc'] and rows[j].get('block_id')==rows[i].get('block_id') for j in [i-1,i+1])]
    # Retain complete columns, source identity and adjacent rows. Stable round-robin by document.
    def fair(idx):
        docs={}
        for i in idx:docs.setdefault(rows[i]['doc'],[]).append(i)
        return [v[k] for k in range(max(map(len,docs.values()),default=0)) for v in docs.values() if len(v)>k]
    used=set(high+meta+near)
    return fair(high)+fair(meta)+fair(near)+fair([i for i in range(len(rows)) if i not in used]),used
# 只从结论可见的引文获得优先行。无行 ID 的旧版手写样例仍可复核。
PROBE_VARIANTS=VARIANTS+('claim_question',)
CANDIDATE_VARIANTS=('full','claim_only','claim_question','shuffled')
def visible_rows(x):
    rows=x['rows']
    if 'claim_cited_row_ids' not in x and all('row_id' not in row for row in rows):
        return rows
    refs=x.get('claim_cited_row_ids',[])
    if not isinstance(refs,list) or any(not isinstance(r,str) for r in refs):
        raise ValueError('invalid visible references')
    refs=set(refs)
    result=[];seen=set()
    for i,r in enumerate(rows):
        key=r.get('row_id')
        if not isinstance(key,str) or not key or key in seen:
            raise ValueError('missing or duplicate row_id')
        seen.add(key)
        short=r.get('short_id') or r.get('visible_id') or key
        # 长内部主键不进模型。没有显式短标识时，按原始行序稳定编号。
        if not re.fullmatch(r'(?:[DdTtPp]\d+:)*[Rr]\d+|[A-Za-z]{1,3}\d{1,5}',short):
            short='R'+str(i+1)
        result.append(dict(r,cited=key in refs or short in refs,display=short))
    if len({r['display'] for r in result})!=len(result):
        raise ValueError('short row IDs must be unique within one sample')
    return result

def display_row(r):
    return ('['+r['display']+']' if 'display' in r else r['doc'])+' | '+r['text']

def group_id(x):
    # company 是适配后的匿名组号。显式缺失的组号不能由名称等字段补齐。
    raw=x.get('company_group_id',x.get('company'))
    return raw.strip() if isinstance(raw,str) else ''

def shuffled_inputs(samples,seed):
    """在同一评测集内确定性分配异公司、异题供体。没有合法供体时仅跳过该对照。"""
    groups={}
    for obj in samples:
        gid=group_id(obj)
        if gid:groups.setdefault(gid,[]).append(obj)
    keys=sorted(groups)
    if len(keys)<2:return
    for bucket in groups.values():bucket.sort(key=lambda z:z['id'])
    positions={key:i for i,key in enumerate(keys)}
    for x in samples:
        gid=group_id(x)
        if not gid:continue
        h=int(hashlib.sha256((str(seed)+'|'+x['id']).encode()).hexdigest(),16)
        begin=h%(len(keys)-1)
        for offset in range(len(keys)-1):
            k=(begin+offset)%(len(keys)-1)
            chosen=keys[k+(k>=positions[gid])]
            choices=groups[chosen]
            other=next((choices[(h//len(keys)+j)%len(choices)] for j in range(len(choices))
                        if choices[(h//len(keys)+j)%len(choices)]['question_id']!=x['question_id']),None)
            if other is not None:
                mixed=dict(x,rows=other['rows'],evidence_company_group_id=chosen,
                           evidence_question_id=other['question_id'])
                if 'claim_cited_row_ids' in other:
                    mixed['claim_cited_row_ids']=other['claim_cited_row_ids']
                else:
                    mixed.pop('claim_cited_row_ids',None)
                yield mixed
                break

class Encoder:
    def __init__(self):
        model_ok(False)
        self.sp=sp.SentencePieceProcessor(model_proto=(MODEL/'spm.model').read_bytes())
        assert [self.sp.id_to_piece(i) for i in range(3)]==['[PAD]','[CLS]','[SEP]']
    @lru_cache(maxsize=20000)
    def tok(self,s):
        return self.sp.encode(' '.join(s.split()),out_type=int)
    def pack(self,x,variant='full',reserve=0):
        if variant not in PROBE_VARIANTS:raise ValueError(variant)
        if variant=='shuffled' and (not group_id(x) or not x.get('evidence_company_group_id') or
            x['evidence_company_group_id']==group_id(x) or x['evidence_question_id']==x['question_id']):
            raise ValueError('shuffled evidence must use a different company and question')
        c=self.tok(x['claim'])
        q=self.tok(x['question']) if variant!='claim_only' else []
        if variant in ('claim_only','claim_question'):
            ci=min(len(c),510 if variant=='claim_only' else 509)
            qi=min(len(q),509-ci) if variant=='claim_question' else 0
            ids=[1]+c[:ci]+[2]+(q[:qi]+[2] if variant=='claim_question' else [])
            cut=ci<len(c) or qi<len(q)
            return ids,dict(kept=[],over=cut,cropped=cut,text_cut=cut,claim_count=ci,
                            question_count=qi,visible=[],cited_text=[])
        # First reserve up to 96 tokens per text. Fill with complete evidence before extras.
        ci,qi=min(96,len(c)),min(96,len(q))
        avail=508-ci-qi-reserve
        rows=visible_rows(x)
        order,required=reordered(rows)
        row_ids=[self.tok(display_row(r)) for r in rows]
        keep=set()
        for i in order:
            if len(row_ids[i])<=avail:
                keep.add(i);avail-=len(row_ids[i])
        more=min(avail,len(c)-ci);ci+=more;avail-=more
        qi+=min(avail,len(q)-qi)
        ids=[1]+c[:ci]+[2]+q[:qi]+[2]
        remaining=[];visible=[];cited_text=[]
        for i in sorted(keep):
            r=rows[i]
            if variant=='no_header' and r['kind']=='header':continue
            if variant=='no_unit_period':
                if r['kind']=='unit':continue
                text=redact(display_row(r))
                tokens=self.tok(text)
                piece=tokens[:len(row_ids[i])]
                if len(tokens)>len(piece):text=self.sp.decode(piece)
            else:
                piece=row_ids[i]
                text=display_row(r)
            ids+=piece
            visible.append(text)
            if r['cited']:cited_text.append(text.split('|',1)[-1].strip())
            remaining.append(i)
        ids.append(2)
        assert len(ids)+reserve<=512
        return ids,dict(kept=remaining,claim_count=ci,question_count=qi,visible=visible,cited_text=cited_text,
            over=not required.issubset(keep),
            cropped=len(keep)!=len(rows) or ci<len(c) or qi<len(q),text_cut=ci<len(c) or qi<len(q))
