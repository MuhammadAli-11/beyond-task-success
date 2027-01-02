"""Recompute the external analysis from the minimized records, with no network.
Use Python 3.11+. Use --write DIRECTORY to generate, otherwise compare to results.
"""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import io
import json
from pathlib import Path
from statistics import quantiles
from random import Random

ROOT = Path(__file__).resolve().parent
ORDERS = {"cancel_pending_order", "exchange_delivered_order_items", "return_delivered_order_items",
          "modify_pending_order_items", "modify_pending_order_address", "modify_pending_order_payment"}
WRITES = ORDERS | {"modify_user_address", "book_reservation", "cancel_reservation", "send_certificate",
                    "update_reservation_flights", "update_reservation_baggages", "update_reservation_passengers"}
LOOKUP = {"find_user_id_by_name_zip", "find_user_id_by_email"}
READ = {"get_user_details","get_order_details"}


def require(c, msg):
    if not c:
        raise ValueError(msg)


def classify(r):
    if "reward" not in r:
        return r
    turns = r["turns"]
    multi = [t for t in turns if len(t)>1]
    tools = [name for t in turns for name,*_ in t]
    seen, ids = False, set()
    preauth = no_status = read = update = False
    for t in turns:
        # Concurrent requests cannot depend on results from siblings.
        for name,ok,order,has_status in t:
            if not ok or r["domain"] != "retail":
                continue
            if name in READ:
                read = True
                preauth |= not seen
            if name in ORDERS:
                require(order is not None, "Order key")
                update = True
                no_status |= order not in ids
        for name,ok,order,has_status in t:
            if ok and name in LOOKUP:
                seen = True
            if ok and order is not None and has_status:
                ids.add(order)
    return dict(r, count=len(tools), names=tuple(tools), widths=tuple(map(len,turns)),
                batch=int(bool(multi)), two_ok=int(any(sum(c[1] for c in t)>=2 for t in multi)),
                write_batch=int(any(any(c[0] in WRITES and c[1] for c in t) for t in multi)),
                any_write=int(any(c[0] in WRITES and c[1] for t in turns for c in t)),
                preauth=int(preauth), no_status=int(no_status), read=int(read), update=int(update))


def groups(rows, label="batch", extra=None):
    parts = defaultdict(Counter)
    for r in rows:
        key = (r["domain"],r["config"],r["task"])
        if extra:
            key += (r[extra],)
        parts[key][r[label]] += 1
    return parts


def errors(parts):
    return sum(min(c[0], c[1]) for c in parts.values())


def info(rows,label="batch"):
    good = [r for r in rows if r.get("reward")==1]
    parts = groups(good,label)
    full = groups(good,label,"record_class")
    return dict(slots=len(rows), scored=sum("reward" in r for r in rows),
                successes=len(good), flagged=sum(r[label] for r in good),
                groups=len(parts), repeated=sum(c.total()>=2 for c in parts.values()),
                mixed=sum(len(c)>1 for c in parts.values()), errors=errors(parts),
                count_errors=errors(groups(good,label,"count")),
                name_errors=errors(groups(good,label,"names")),
                request_errors=errors(groups(good,label,"request_class")),
                record_errors=errors(full),
                log_repeated=sum(c.total()>=2 for c in full.values()),
                log_mixed=sum(len(c)>1 for c in full.values()),
                width_errors=errors(groups(good,label,"widths")))


def csv_text(rows):
    out=io.StringIO()
    writer=csv.DictWriter(out, fieldnames=rows[0].keys(),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def bootstrap(rows,draws=5000):
    pool = defaultdict(list)
    for r in rows:
        pool[r["domain"],r["task"]].append(r)
    keys = ["successes","flagged","repeated","mixed","errors","record_errors"]
    strata = defaultdict(list)
    for k in sorted(pool):
        stats = info(pool[k])
        strata[k[0]].append(tuple(stats[key] for key in keys))
    rng=Random(314159)
    result = []
    for _ in range(draws):
        sampled=[v for s in strata.values() for v in rng.choices(s,k=len(s))]
        n,f,r,m,e,l=map(sum,zip(*sampled))
        result.append((100*f/n,100*m/r,100*e/n,100*l/n))
    return {name:[round(z,4) for z in quantiles(values,n=40,method="inclusive")[::38]]
            for name,values in zip(("flagged_pct","mixed_pct","errors_pct","record_errors_pct"),zip(*result))}


def compute(rows):
    eligible = [r for r in rows if r.get("reward")==1]
    require(all(r["db"]==1 for r in eligible),"Success without DB match")
    require(all(r["two_ok"]<=r["batch"] and r["write_batch"]<=r["batch"] for r in eligible), "Subset")
    primary = []
    for domain in ("airline","retail","both"):
        part=[r for r in rows if domain=="both" or r["domain"]==domain]
        summary=info(part)
        require(summary["errors"]>=summary["count_errors"]>=summary["name_errors"]>=
                summary["request_errors"]>=summary["record_errors"]>=0,"Non-nested log fields")
        require(summary["width_errors"]==0,"Width must separate")
        primary.append(dict(domain=domain,**summary))
    configs=[dict(config=key,**info([r for r in rows if r["config"]==key]))
             for key in sorted(set(r["config"] for r in rows))]
    # The first three checks follow DESIGN.md. The others probe version drift,
    # incomplete groups and the role of state-changing operations after inspection.
    variants=[dict(label=k,**info(rows,k)) for k in ("batch","two_ok","write_batch")]
    variants.append(dict(label="common_target",**info([r for r in rows if r["common_target"]])))
    bad_tasks={(r["domain"],r["task"]) for r in rows if not r["common_target"]}
    variants.append(dict(label="common_tasks",**info([r for r in rows if (r["domain"],r["task"]) not in bad_tasks])))
    missing={(r["domain"],r["task"],r["config"]) for r in rows if "reward" not in r}
    variants.append(dict(label="complete_groups",**info([r for r in rows if (r["domain"],r["task"],r["config"]) not in missing])))
    variants.append(dict(label="any_write",**info([r for r in rows if r.get("any_write")])))
    for label,subset in (("preauth","read"),("no_status","update")):
        variants.append(dict(label=label,**info([r for r in rows if r.get(subset)],label)))
    timing=Counter()
    for r in eligible:
        if r["preauth"]:
            first_read = next(i for i,t in enumerate(r["turns"]) if any(c[0] in READ and c[1] for c in t))
            auth = next((i for i,t in enumerate(r["turns"]) if any(c[0] in LOOKUP and c[1] for c in t)),None)
            timing["absent" if auth is None else "same_message" if auth==first_read else "later"]+=1
        require(r["batch"]==int(r["count"]>len(r["widths"])),"Count identity")
    example=[r for r in eligible if (r["config"],r["domain"],r["task"])==("gemini-3-pro","retail","96")]
    require(len(example)==4 and len({r["record_class"] for r in example})==1,"Illustration")
    example=[dict(trial=r["trial"],tool_counts=" ".join(map(str,r["widths"])),
                  batches=sum(v>1 for v in r["widths"]),write_batch=r["write_batch"],
                  tools=" ".join(r["names"])) for r in example]
    witnesses=[]
    for key,c in sorted(groups(eligible).items()):
        if len(c)==2:
            witnesses.append(dict(domain=key[0],configuration=key[1],task=key[2],single_only=c[0],
                                  bundled=c[1],errors=min(c.values())))
    require(len(witnesses)==primary[-1]["mixed"],"Group accounting")
    return {"lookup_timing.json":json.dumps(timing,sort_keys=True,indent=2)+"\n", "example.csv":csv_text(example), "domain.csv":csv_text(primary), "config.csv":csv_text(configs),
            "sensitivity.csv":csv_text(variants), "mixed_groups.csv":csv_text(witnesses),
            "intervals.json":json.dumps(bootstrap(rows),indent=2)+"\n"}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write",type=Path,help="Create result files in this directory")
    args=ap.parse_args()
    with gzip.open(ROOT/"episodes.jsonl.gz","rt", encoding="utf8") as f:
        rows=[classify(json.loads(s)) for s in f]
    require(len(rows)==len({(r["domain"],r["config"],r["task"],r["trial"]) for r in rows}), "Duplicate")
    if args.write:
        args.write.mkdir(exist_ok=True,parents=True)
    for name,body in compute(rows).items():
        if args.write:
            (args.write/name).write_text(body,encoding="utf8",newline="\n")
        else:
            require((ROOT/"results"/name).read_text(encoding="utf8")==body, f"Mismatch: {name}")
        if name!="mixed_groups.csv":
            print(name,body,sep="\n")
    print("OK",len(rows),"trial slots")


if __name__=="__main__":
    main()

