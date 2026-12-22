"""In-memory consistency check. Archive-specific Git validation is not included."""
from collections import Counter
import json
from base import blob,sha
from r13_render import project,held_id,packed,require,request
from r13_audit import add_standard,add_propagated
from r13_dispatch import prepare
from r14_extreme import EXTREME,repair,formal_index
from r15_blindcheck import verify_visible
ARMS=('M3','M4','M4-R')

def validate_bundle(projections, requests):
    """No labels. Validate coverage *before* releasing any method's requests."""
    expected=set()
    stats=Counter()
    digests=[]
    for track,mode,pre,mid,final,locator in projections:
        require(track in ('S1','S2') and mode in ('B','C'),'invalid rendering')
        key=track,mode,held_id(final)
        require(key not in expected,'duplicate input')
        expected.add(key)
        stats.update(verify_visible(mode,pre,mid,final,locator))
        digests.append(key)
    require(expected and stats['B'] and stats['C'],'missing S inputs')
    methods=set()
    all_bodies=[]
    c_bodies=[]
    for track,mode,arm,call in requests:
        packet=json.loads(call['body']['input'][1]['content'].split('\n\n',1)[1])
        digest=held_id(packet)
        require(arm in ARMS and (track,mode,digest) in expected,'unregistered request body')
        key=track,mode,digest,arm
        require(key not in methods and packed(call)==packed(request(packet,mode,arm)),'request or prompt drift')
        methods.add(key)
        raw=sha(packed(call['body']))
        all_bodies.append(raw)
        if mode=='C':c_bodies.append(raw)
    require(len(methods)==len(expected)*len(ARMS)==len(set(all_bodies)),'missing or repeated serialization')
    return dict(counts=stats,serializations=len(methods),unique_inputs=len(expected),
                input_sha256=sha(blob(sorted(digests))),bodies_sha256=sha(blob(sorted(all_bodies))),
                c_body_sha256=sha(blob(sorted(c_bodies))))


def _coords(trace):
    ref=trace['new_anchor'].rsplit(':c',1)[0]
    other,j=trace['new_operand'].rsplit(':c',1)
    return dict(op=trace['location']['op'].removeprefix('table_'),source_id=ref,value_id=other,value_column=int(j))


def _index(index):
    d={(t,m,tuple(e['refs'])):e['visible'] for (t,m,h),e in index.items()}
    require(len(d)==len(index),'non-unique input linkage')
    return d


def _snapshots(families,propagated):
    # Generator-side projection. Keep all bookkeeping (including fault types) here.
    from r13_dispatch import s_inputs
    prior={}
    targets={};controls={}
    for group,item in families:
        add_standard(prior,group,item)
        if not item or not EXTREME.fullmatch(item.get('qa',{}).get('program','')):continue
        for r in group:
            targets[r['id']]=(item,r)
            if r['kind']=='Control':controls[held_id(project(r['visible'],'C'))]=(item,r)
    for group,(pairs,c,b) in propagated.items():add_propagated(prior,group,pairs,c,b)
    old=_index(prior)
    mid=_index(formal_index(prior,families))
    fin=_index(s_inputs(families,propagated)[0])
    require(old.keys()==mid.keys()==fin.keys(),'lost an S input')
    for key,v in old.items():
        track,mode,refs=key
        loc=None
        if track=='S2' and mode=='B':
            links=[targets[i] for i,group,k in refs if group=='standard' and i in targets]
            if not links and all(k=='Control' for _,_,k in refs):
                src=controls.get(held_id(project(v,'C')))
                if src:links.append(src)
            if links:
                require(len(links)==1,'ambiguous operation')
                item,row=links[0]
                _,trace=repair(v,item,row)
                require(trace is not None,'missing extremum operation')
                loc=_coords(trace)
        yield track,mode,v,mid[key],fin[key],loc
