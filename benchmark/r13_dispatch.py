"""Offline formal input assembly. No filesystem paths or API calls are accepted."""
from collections import defaultdict
from copy import deepcopy
from r13_render import validate,held_id,packed,require,native_input
from r13_audit import add_standard,add_propagated,emit,UNIT,HARD,STD
from r13_x import render_x,review_x
from r5_batch import make,ARMS
from r13_units import formal_index,visible as formal_visible
import r14_extreme
import r14_units

def s_inputs(standard_families,propagated_families):
    """Build one shared index for remote and offline arms before removing source coordinates."""
    require(set(propagated_families)=={HARD,UNIT},'both propagated strata required')
    index={}
    diagnostics=defaultdict(set)
    families=[(list(group),item) for group,item in standard_families]
    for group,item in families:
        add_standard(index,group,item)
        ctrl,=[x['id'] for x in group if x['supported']]
        for x in group:
            if x['kind']=='Unit':diagnostics[ctrl].add('unit_statement')
            if x['kind'] in ('Period','Metric'):diagnostics[ctrl].add('statement')
    for name in (HARD,UNIT):
        pairs,c,b=propagated_families[name]
        add_propagated(index,name,pairs,c,b)
    # Neither the program nor a reference answer is appended to the model packet.
    index=r14_extreme.formal_index(index,families)
    index=r14_units.formal_index(formal_index(index))
    return index,diagnostics

def prepare(standard_families,propagated_families,cross_document):
    """Yield one method request per exact body. The sidecar is never included in the request.
    standard_families: (screened family, optional FinQA table) pairs.
    propagated_families: keyed by challenge / magnitude. Each item holds links, C cases, B cases.
    cross_document: one pass, with raw linkage and scenario labels held outside the evidence.
    """
    index,diagnostics=s_inputs(standard_families,propagated_families)
    sent=set()
    for (t,mode,digest,arm),call in emit(index):
        r=index[t,mode,digest]
        labels=[dict(id=uid,group=family,kind=k) for uid,family,k in r['refs']]
        if mode=='B':
            labels.extend(dict(id=uid,group=g,kind='Control') for uid,family,k in r['refs']
                          if family==STD and k=='Control' for g in sorted(diagnostics[uid]))
        require(not any(v['group']==HARD and v['kind']=='Unit' for v in labels),'Unit contamination')
        require(call['custom_id'] not in sent,'unexpected S collision')
        sent.add(call['custom_id'])
        yield call,dict(mode=mode,track=t,method=arm,input_id=digest,links=labels)
    cross={}
    for row in cross_document:
        require(row['track']=='X','wrong track')
        v=render_x(row['visible'])
        key=held_id(v)
        target=cross.setdefault(key,dict(visible=v,label=row['supported'],links=[]))
        require(target['label']==row['supported'] and packed(target['visible'])==packed(v),'X label collision')
        target['links'].append(dict(id=row['id'],kind=row['kind'],group='X'))
    for key,r in cross.items():
        for arm in ARMS:
            call=make(dict(id=key,visible=r['visible']),arm)
            require(call['custom_id'] not in sent,'unexpected X collision')
            sent.add(call['custom_id'])
            yield call,dict(mode='X-single',track='X',method=arm,input_id=key,links=r['links'])

def offline(visible,mode,*,include_native=False):
    """Pass the public packet from s_inputs or render_x. Never pass program or audit data."""
    import r3_dev,m5_adapted
    packet=deepcopy(visible)
    if mode=='X-single':
        checked=packed(visible)
        require(set(packet)=={'claim','question','citations','evidence','assertion'}
                and set(packet['assertion'])=={'value','unit'}
                and all(set(x)=={'id','text'} for x in packet['evidence']), 'X metadata supplied')
        native=dict(packet,assertion=dict(packet['assertion'],company='UNKNOWN',period='UNKNOWN',
                                           metric='UNKNOWN',scope='UNKNOWN'))
        results=review_x(packet)
    else:
        validate(packet,mode)
        packet=r14_units.visible(formal_visible(packet,mode),mode)
        checked=packed(packet)
        native=native_input(packet,mode)
        results={'M5-adapted':m5_adapted.review(deepcopy(packet))}
    ids={z['id'] for z in packet['evidence']}
    refs=packet['citations']
    exists=bool(refs) and set(refs)<=ids
    if include_native:
        results['M5-native']=r3_dev.native(deepcopy(native))
    results.update({'M1':dict(decision='accept',reason='no_gate'),
                    'M2':dict(decision='accept' if exists else 'reject',
                              reason='resolved' if exists else 'missing_reference')})
    require(checked==packed(packet),'review changed visible input')
    return results

def report_links(sidecars):
    """Separate scoring memberships even when a positive control has shared inference."""
    groups=defaultdict(list)
    for meta in sidecars:
        for link in meta['links']:
            k=link['kind'];section=link['group']
            if k=='Unit':section='magnitude' if section==UNIT else 'unit_statement'
            if section==STD and k in ('Period','Metric'):section='statement'
            if section==HARD:require(k in ('Control','Period','Metric'),'wrong hard stratum')
            if section==UNIT:require(k in ('Control','Unit'),'wrong magnitude stratum')
            groups[meta['track'],meta['mode'],meta['method'],section].append((link['id'],meta['input_id']))
    return dict(groups)
