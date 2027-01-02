"""Independent cross-check of the main projection on the original public JSON.
Use: python -B verify_raw.py RAW_FOLDER. No imports from the analysis code.
"""
import collections
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

base = Path(__file__).resolve().parent
folder = Path(sys.argv[1])
sources = json.loads((base/"sources.json").read_bytes())["files"]
lookup = {}
for line in gzip.open(base/"episodes.jsonl.gz"):
    entry = json.loads(line)
    key = (entry["domain"],entry["config"],entry["task"],entry["trial"])
    if key in lookup:
        raise ValueError("Duplicate entry")
    lookup[key]=entry
by_domain=collections.defaultdict(list)
for src in sources:
    domain=src["domain"]
    file=folder/("v1"+src["submission"]+"_"+domain+".json")
    raw=file.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=src["sha256"]:
        raise ValueError(file.name)
    data=json.loads(raw)
    for sim in data["simulations"]:
        label=src["configuration"]
        task=str(sim["task_id"])
        trace=lookup.pop((domain,label,task,sim["trial"]))
        reward=sim.get("reward_info")
        if reward is None:
            if "reward" in trace:
                raise ValueError("Missingness mismatch")
            continue
        if trace["reward"]!=reward["reward"] or trace["db"]!=reward["db_check"]["db_match"]:
            raise ValueError("Outcome mismatch")
        if reward["reward"]!=1:
            continue
        messages=sim["messages"]
        # Independently reconstruct batch sizes from runs of tool replies only.
        widths=[]
        block=0
        for m in messages:
            if m["role"]=="tool":
                block+=1
            elif block:
                widths.append(block)
                block=0
        if block:
            widths.append(block)
        if widths!=[len(row) for row in trace["turns"]]:
            raise ValueError("Mismatch between request and reply boundaries")
        # Rebuild exact observational groups directly from raw records.
        calls=[c for m in messages if m["role"]=="assistant" for c in (m.get("tool_calls") or [])]
        results=[m for m in messages if m["role"]=="tool"]
        if [c["id"] for c in calls]!=[m["id"] for m in results]:
            raise ValueError("Unmatched call ID")
        names=tuple(c["name"] for c in calls)
        args=tuple(json.dumps(c["arguments"],sort_keys=True) for c in calls)
        values=tuple((m["content"],m["error"]) for m in results)
        dims=[(domain,label,task),len(calls),names,args,values,len(widths)]
        y=int(len(calls)>len(widths))
        by_domain[domain].append((dims,y))
        if (label,domain,task)==("gemini-3-pro","retail","96"):
            print("Retail 96 trial",sim["trial"],"widths",widths,"tools",names,
                  "failed responses",sum(int(v[1]) for v in values))
if lookup:
    raise ValueError("Extra entries")

with (base/"results"/"domain.csv").open(encoding="utf8") as f:
    for expected in csv.DictReader(f):
        domain=expected["domain"]
        data=by_domain[domain] if domain!="both" else sum(by_domain.values(),[])
        if len(data)!=int(expected["successes"]) or sum(y for _,y in data)!=int(expected["flagged"]):
            raise ValueError("Success or batch count")
        for j,key in enumerate(("errors","count_errors","name_errors","request_errors","record_errors","width_errors"),1):
            sets=collections.defaultdict(list)
            for dims,y in data:
                sets[tuple(dims[:j])].append(y)
            err=sum(min(v.count(0),v.count(1)) for v in sets.values())
            if err!=int(expected[key]):
                raise ValueError((domain,key,err))
            if j==1 or j==5:
                repeated=sum(len(v)>1 for v in sets.values())
                mixed=sum(len(set(v))>1 for v in sets.values())
                if j==1 and (repeated,mixed)!=(int(expected["repeated"]),int(expected["mixed"])):
                    raise ValueError("Group mismatch")
                print(domain,key,"repeated",repeated,"mixed",mixed,"errors",err)
print("PASS: raw tool-response blocks reproduce all primary counts and projection error bounds.")

