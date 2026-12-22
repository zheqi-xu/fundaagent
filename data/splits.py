"""Original in-memory split helpers for FinanceBench and FinQA."""
import hashlib
import re

SEED = 2417


def sha(b):
    return hashlib.sha256(b).hexdigest()


def grouped(by_name,forced):
    names=set(by_name)
    forced=names & set(forced)
    # Exact two-dimensional knapsack. No task labels or overlaps are inputs.
    key=lambda n:sha(f'{SEED}|balance|{n}'.encode())
    group=tuple(sorted(forced,key=key))
    dp={(sum(len(by_name[n]) for n in group),len(group)):group}
    for name in sorted(names-forced,key=key):
        for (n,k),path in list(dp.items()):
            nk=(n+len(by_name[name]),k+1)
            if nk not in dp:dp[nk]=path+(name,)
    total=sum(map(len,by_name.values()))
    n,k=min(dp,key=lambda nk:(abs(10*nk[0]-3*total),abs(10*nk[1]-3*len(names)),nk))
    assert 0<n<total
    return set(dp[(n,k)])


def check_locator(q,r):
    assert len(q['evidence'])==len(r['refs'])>0
    for e,ref in zip(q['evidence'],r['refs']):
        p=e['evidence_text_full_page'];a,b=ref['excerpt']
        assert ref['page_zero']==e['evidence_page_num'] and sha(p.encode())==ref['page_sha256']
        assert ''.join(p[a:b].split())==''.join(e['evidence_text'].split())
        assert ref['locations']
        for hit in ref['locations']:
            assert hit['cells'] and all(a<=s<t<=b and re.search(r'\d',p[s:t]) for s,t in hit['cells'])
            if 'span' in hit:
                s,t=hit['span'];assert a<=s<t<=b
            else:
                s,t=hit['label'];assert a<=s<t<=b and p[s:t]==hit['raw_label']


def fin_key(t):
    assert t['id'].startswith(t['filename'])
    m=re.fullmatch(r'([A-Z]+)/(\d{4})/page_\d+\.pdf',t['filename'])
    if not m:return None
    return m[1],int(m[2])


def key(name):return sha(f'{SEED}|FinQA-S2|{name}'.encode())


def choose(groups,k):
    n=sum(map(len,groups.values())); assert len(groups)<=k<=n
    quota={c:1+(len(ids)-1)*(k-len(groups))//(n-len(groups)) for c,ids in groups.items()}
    order=sorted(groups,key=lambda c:(-((len(groups[c])-1)*(k-len(groups))%(n-len(groups))),key(c)))
    for c in order[:k-sum(quota.values())]:quota[c]+=1
    assert all(1<=quota[c]<=len(groups[c]) for c in quota) and sum(quota.values())==k
    return sorted(i for c,ids in groups.items() for i in sorted(ids,key=key)[:quota[c]])


def pilot_companies(reports):
    names={r['company'] for r in reports}
    return {'3M','Activision Blizzard',*sorted(names-{'3M'},key=lambda n:sha(f'{SEED}|pilot|{n}'.encode()))[:4]}
