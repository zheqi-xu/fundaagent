"""R17 linkage and conflict detection, without original archives."""
from collections import Counter,defaultdict
import json
from base import blob,sha
from r13_render import held_id
import r16_propagated

def conflicts(fingerprints):
    labels=defaultdict(set);origins=defaultdict(set)
    for r in fingerprints:
        key=r['mode'],r['h']
        labels[key].add(r['positive']);origins[key].add(r['q'])
    return {q:'场景碰撞' for key,x in labels.items() if len(x)>1 for q in origins[key]}


def assemble(standard):
    # 保留每条原始生成路径。各题内仍执行原有 R7 及 R9 完整性检查。
    groups={k:([],{}, {}) for k in ('challenge','magnitude')}
    raw=[];stats=Counter()
    for rows,item in standard:
        g,d=r16_propagated.assemble([(rows,item)],audit=raw)
        for key in ('examined','generated','omitted','display_excluded','retained'):stats[key]+=d[key]
        for key,(pairs,left,right) in g.items():
            dest,a,b=groups[key]
            assert not (a.keys() & left.keys() or b.keys() & right.keys())
            dest.extend(pairs);a.update(left);b.update(right)
    assert len(raw)==stats['examined'] and stats['retained']==sum(len(v[0]) for v in groups.values())
    return groups,raw,stats


def binding(part,standard,g):
    by_id={};parent={}
    for rows,item in standard:
        ctrl,=[r['id'] for r in rows if r['supported']]
        for r in rows:
            uid=r['id']
            assert uid not in by_id
            by_id[uid]=dict(q=r['base_id'],company=r['company'],positive=r['supported'],k=r['kind'],control=ctrl,part=part)
    for group,(pairs,left,right) in g.items():
        for links in pairs:
            for edge,objects in zip(links,[left,right],strict=True):
                for role in ('control','error'):
                    uid=edge[role];r=objects[uid]
                    rec=dict(q=r['question_id'],company=r['company'],positive=r['supported'],k=r['kind'],control=edge['control'],part=part)
                    assert by_id.setdefault(uid,rec)==rec and by_id[edge['origin']]['q']==r['question_id']
                    if role=='error':parent[uid]=edge['origin']
    return by_id,parent


def packet_fields(c):
    return json.loads(c['body']['input'][1]['content'].split('\n\n',1)[1])


def packet_row(c,side):
    v=packet_fields(c)
    t,m,a,k=[side[x] for x in ('track','mode','method','input_id')]
    assert k==held_id(v) and c['custom_id']==sha(blob([a,k]))
    return (t,m,k,a),v


def resolve(part,packets,by_id,expected):
    controls={};checked=set();refs=set();recorded=defaultdict(set);links=[]
    for c,side in packets:
        t,m,k,a=packet_row(c,side)[0]
        assert (t,m,k,a) not in checked
        checked.add((t,m,k,a))
        for l in side['links']:
            uid=l['id']
            r=by_id[uid]
            assert r['k']==l['kind'] and r['positive']==(l['kind']=='Control')
            assert controls.setdefault((m,uid),k)==k
            assert recorded[(m,k,a)].isdisjoint({(uid,l['group'])})
            recorded[(m,k,a)].add((uid,l['group']))
            refs.add((m,k,uid,r['k'],sha(blob([t,r['q']]))))
            if a=='M3':
                links.append(dict(r,track=t,mode=m,input=k,uid=uid,section=l['group']))
    for m,k,a in recorded:assert recorded[m,k,a]==recorded[m,k,'M3']
    assert refs==expected
    for r in links:r['control_input']=controls[r['mode'],r['control']]
    return links
