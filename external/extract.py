"""Acquire the pinned public files and create a content-minimized audit dataset.
Python 3.11+. Only --download uses the network. No model calls are made.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import gzip
import json
from pathlib import Path
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
FILES = json.loads((ROOT / "sources.json").read_bytes())["files"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def encode(data):
    return json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def filename(f):
    return "v1" + f["submission"] + "_" + f["domain"] + ".json"


def download(pair):
    f, folder = pair
    path = folder / filename(f)
    if path.exists() and digest(path.read_bytes()) == f["sha256"]:
        return
    require(f["source"].startswith("https://sierra-tau-bench-public.s3.amazonaws.com/submissions/"),
            "Unexpected archive host")
    for attempt in range(3):
        try:
            with urlopen(f["source"], timeout=180) as r:
                raw = r.read(f["bytes"]+1)
            require(digest(raw) == f["sha256"], f"Content changed: {path.name}")
            path.write_bytes(raw)
            return
        except OSError:
            if attempt == 2:
                raise
            time.sleep(3 * (attempt+1))


def project(messages, domain):
    """Preserve turn boundaries. Link responses by call ID in the next tool block."""
    blocks, requests, records = [], [], []
    order_codes = {}
    i = 0
    while i < len(messages):
        msg = messages[i]
        require(msg["role"] != "tool", ("Unmatched reply", i))
        i += 1
        calls = msg.get("tool_calls") or []
        if not calls:
            continue
        require(msg["role"] == "assistant", "Non-agent call")
        replies = messages[i:i+len(calls)]
        require(len(replies) == len(calls), "Incomplete reply block")
        block = []
        for call, reply in zip(calls, replies, strict=True):
            require(reply["role"] == "tool" and reply["id"] == call["id"], ("Call linkage", i))
            require(type(reply["error"]) is bool, "Missing tool status")
            name, args, ok = call["name"], call["arguments"], not reply["error"]
            requests.append([name, args])
            records.append([name, args, reply["content"], ok])
            # Local ordinals preserve only within-episode equality of order identifiers.
            oid = args.get("order_id") if domain == "retail" else None
            oid_code = order_codes.setdefault(oid, len(order_codes)+1) if oid is not None else None
            seen_status = False
            if ok and oid is not None:
                result = json.loads(reply["content"])
                require(result["order_id"] == oid, "Order result mismatch")
                seen_status = bool(result.get("status"))
            block.append([name, int(ok), oid_code, int(seen_status)])
        blocks.append(block)
        i += len(calls)
    return blocks, encode(requests), encode(records)


def criterion(task):
    actions = task["evaluation_criteria"]["actions"]
    require(actions is not None and task["initial_state"] is None, "Check evaluation inputs")
    return encode([(a["name"], a["arguments"]) for a in actions])


def make_rows(folder):
    targets = defaultdict(Counter)
    rows = []
    for f in FILES:
        domain, label = f["domain"], f["configuration"]
        raw = (folder / filename(f)).read_bytes()
        require(digest(raw) == f["sha256"] and len(raw) == f["bytes"], filename(f))
        src = json.loads(raw)
        meta = src["info"]
        policy = meta["environment_info"]["policy"].strip()
        require(digest(policy.encode()) == f["policy_sha256"] and "one tool call at a time" in policy,
                "Policy not recognized")
        require(meta["user_info"]["llm"] == f["user"] and meta["agent_info"]["llm"] == f["agent"],
                "Agent configuration")
        tasks = {str(t["id"]): criterion(t) for t in src["tasks"]}
        require(len(tasks) == f["tasks"], "Task count")
        for k, v in tasks.items():
            targets[domain, k][v] += 1
        sims = sorted(src["simulations"], key=lambda s:(int(s["task_id"]),s["trial"]))
        expected = {(k,tr) for k in tasks for tr in range(f["trials"])}
        require(len(sims) == len(expected) == len({s["id"] for s in sims}), "Coverage")
        request_keys, record_keys = defaultdict(dict), defaultdict(dict)
        for s in sims:
            task, trial = str(s["task_id"]), s["trial"]
            expected.remove((task,trial))
            require(not s.get("policy") or s["policy"].strip()==policy, "Episode policy")
            row = dict(domain=domain, config=label, task=task, trial=trial,
                       end=s["termination_reason"], target=tasks[task])
            rows.append(row)
            r = s.get("reward_info")
            if r is None:
                require(s["termination_reason"]=="infrastructure_error", "Unexplained missing score")
                continue
            require("DB" in r["reward_basis"] and type(r["db_check"]["db_match"]) is bool,
                    "Unknown database criterion")
            db = int(r["db_check"]["db_match"])
            require(r["reward"] in (0,1) and r["reward"] <= db, "Reward inconsistency")
            try:
                blocks, request_key, record_key = project(s["messages"], domain)
            except Exception as err:
                raise RuntimeError((label,domain,task,trial)) from err
            # Only within-(configuration, task) equality is used. No argument values,
            # user text, generated prose, call IDs or model internals are released.
            row.update(reward=int(r["reward"]), db=db, turns=blocks,
                       request_class=request_keys[task].setdefault(request_key,len(request_keys[task])),
                       record_class=record_keys[task].setdefault(record_key,len(record_keys[task])))
        require(not expected, "Missing trial")
        print(label,domain,len(sims),"slots checked",flush=True)
    for row in rows:
        votes = targets[row["domain"],row["task"]]
        best, n = votes.most_common(1)[0]
        require(n > sum(votes.values())/2, "No majority target")
        row["common_target"] = int(row.pop("target") == best)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True, help="Directory for the public source JSON files")
    parser.add_argument("--download", action="store_true", help="Fetch files listed in sources.json")
    parser.add_argument("--write", type=Path, help="Write a new .jsonl.gz instead of checking the supplied file")
    args = parser.parse_args()
    if args.download:
        args.raw.mkdir(exist_ok=True,parents=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(download, [(f,args.raw) for f in FILES]))
    data = "".join(encode(r)+"\n" for r in make_rows(args.raw)).encode()
    if args.write:
        args.write.write_bytes(gzip.compress(data,mtime=0))
    else:
        require(data == gzip.decompress((ROOT/"episodes.jsonl.gz").read_bytes()),"Derived data mismatch")
    print("Derived records:", data.count(b"\n"), "uncompressed SHA256:", digest(data))


if __name__ == "__main__":
    main()

