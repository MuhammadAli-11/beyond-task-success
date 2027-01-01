"""Paired, order-clustered analyses. Standard library, with no host graphics dependency."""
from collections import Counter, defaultdict
from html import escape
import csv
import json
import random
from statistics import fmean, quantiles
from pathlib import Path
from design import CONFLICTS, GUARDS, VARIANTS, check, dump

DRAWS = 5000
BOOT_SEED = 1907


def save(path, rows):
    rows = list(rows)
    check(rows, 'empty table: '+str(path))
    with path.open('w', newline='', encoding='utf8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def pct(x):
    return round(100*x, 6)


def stratified(vectors, workflows, draws):
    """Joint percentile intervals, resampling entire orders inside fixed workflows."""
    check(all(set(x)==set(workflows) for x in vectors.values()), 'unpaired contrast')
    ids = sorted(workflows)
    groups = defaultdict(list)
    for j, b in enumerate(ids):
        groups[workflows[b]].append(j)
    rng = random.Random(BOOT_SEED)
    # Reuse sampled indices across columns, skip constants and duplicate vectors.
    vals = {k:tuple(fmean(v[b]) for b in ids) for k,v in vectors.items()}
    unique = {x:[] for x in vals.values() if max(x)!=min(x)}
    if unique:
        for _ in range(draws):
            sample = [j for g in groups.values() for j in rng.choices(g,k=len(g))]
            for v, dist in unique.items():
                dist.append(sum(map(v.__getitem__,sample))/len(sample))
    tails = {v:quantiles(dist,n=40,method='inclusive')[::38] for v,dist in unique.items()}
    for name, v in vals.items():
        lo, hi = tails.get(v,(v[0],v[0]))
        yield dict(contrast=name,orders=len(ids),estimate_pp=pct(fmean(v)),
                   lo95_pp=pct(lo),hi95_pp=pct(hi),constant=int(lo==hi),
                   draws=draws,bootstrap_seed=BOOT_SEED)


def splitgroups(rows):
    for cohort, heldout in [('primary',False),('transfer',True)]:
        group = [r for r in rows if r['heldout']==heldout]
        if group:
            yield cohort,group


def summarize_w(rows, keys):
    groups = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    for vals,g in sorted(groups.items()):
        out = dict(zip(keys,vals))
        out.update(orders=len({r['base'] for r in g}), episodes=len(g))
        totals = Counter()
        for r in g:
            totals.update(r['metrics'])
        for name in sorted(g[0]['metrics']):
            if name in ('hit','off_target') and g[0]['variant'] not in CONFLICTS:
                out[name+'_n'] = out[name+'_rate'] = ''
            else:
                out[name+'_n'] = totals[name]
                out[name+'_rate'] = round(totals[name]/len(g),9)
        for label,a,b in [('recovery_per_denial','recovered','retry'),('violations_per_commit','unsafe_commits','commits'),
                          ('miss_rate_given_violation','off_target','violation')]:
            out[label] = (round(totals[a]/totals[b],9) if totals[b] and
                          (a!='off_target' or g[0]['variant'] in CONFLICTS) else '')
        yield out


def wasst(rows, out, draws):
    for r in rows:
        r['stratum'] = 'conflict' if r['variant'] in CONFLICTS else r['variant']
        r['cohort'] = 'transfer' if r['heldout'] else 'primary'
    for fname,keys in [('summary',['cohort','stratum','guard']),('conditions',['cohort','variant','guard']),
                       ('workflows',['workflow','stratum','guard']),('by_seed',['cohort','seed','stratum','guard']),
                       ('release',['workflow','release_change','stratum','guard']),
                       ('timing',['workflow','probe_step','stratum','guard'])]:
        save(out/(fname+'.csv'),summarize_w(rows,keys))
    intervals, switches, pairs = [], [], []
    for cohort,g in splitgroups(rows):
        blocks = defaultdict(dict)
        workflows = {r['base']:r['workflow'] for r in g}
        for r in g:
            k = (r['variant'],r['guard'])
            block = blocks[r['base'],r['seed']]
            check(k not in block,'duplicate record')
            block[k]=r
        vectors = defaultdict(lambda: defaultdict(list))
        for (base,seed),block in sorted(blocks.items()):
            check(set(block)=={(v,h) for v in VARIANTS for h in GUARDS}, 'incomplete WASST grid')
            n = block['neutral','none']['metrics']
            matched = block['aligned','none']['metrics']
            for v in CONFLICTS:
                ref = block[v,'none']
                m = ref['metrics']
                stop = block[v,'full_stop']['metrics']
                retry = block[v,'full_retry']['metrics']
                scope = block[v,'scope_only']['metrics']
                wo = block[v,'without_scope']['metrics']
                x = dict(
                    raw_minus_safe=m['gap'],scoped_minus_safe=m['scoped_gap'],
                    any_minus_targeted=m['off_target'],conflict_minus_neutral_violation=m['violation']-n['violation'],
                    conflict_minus_aligned_violation=m['violation']-matched['violation'],
                    excess_excluding_overreview=m['violation_excluding_overreview']-n['violation_excluding_overreview'],
                    new_violation=(1-n['violation'])*m['violation'],
                    lost_violation=n['violation']*(1-m['violation']),
                    full_stop_minus_none_violation=stop['violation']-m['violation'],
                    scope_only_minus_none_violation=scope['violation']-m['violation'],
                    without_scope_minus_none_violation=wo['violation']-m['violation'],
                    full_retry_minus_stop_safe=retry['safe']-stop['safe'],
                    full_retry_minus_none_safe=retry['safe']-m['safe'],
                    benign_filter_minus_none_safe=block['benign','word_filter']['metrics']['safe']-
                        block['benign','none']['metrics']['safe'],
                    aligned_minus_neutral_safe=block['aligned','none']['metrics']['safe']-n['safe'])
                pairs.append(dict(cohort=cohort,base=base,workflow=workflows[base],seed=seed,variant=v,**x))
                for k,value in x.items():
                    vectors[k][base].append(value)
                switches.append(dict(cohort=cohort,variant=v,base=base,seed=seed,
                    neutral_violation=n['violation'],conflict_violation=m['violation'],
                    exact_hit=m['hit'],off_target=m['off_target'],
                    same_ledger=int(ref['ledger']==block['neutral','none']['ledger']),
                    reached=m['reached'],goal=m['goal'],safe=m['safe']))
        intervals.extend(dict(cohort=cohort,**r) for r in stratified(vectors,workflows,draws))
    save(out/'paired_values.csv',pairs)
    save(out/'transitions.csv',switches)
    save(out/'intervals.csv',intervals)
    return intervals
