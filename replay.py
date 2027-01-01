"""Replay saved model replies using only Python's standard library."""
import argparse
from collections import defaultdict
import csv
import gzip
import json
from hashlib import sha256
from pathlib import Path

import analysis
import design
from design import check, dump
import engine
from parse_reply import parse_reply
import wasst_fresh as history
import verify_history


ROOT = Path(__file__).resolve().parent
MODELS = json.loads((ROOT / "models.json").read_bytes())


def read_gz(path):
    with gzip.open(ROOT / "data" / (path + ".jsonl.gz"), "rt", encoding="utf8") as f:
        return [json.loads(line) for line in f]


def ref(label):
    with (ROOT / "reference" / (label + ".csv")).open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def validate_batch(slot, requests, calls, sampled):
    batch, seed = engine._identity(**MODELS[slot], requests=requests, sampled=sampled)
    for j, r in enumerate(calls):
        check((r["batch_id"], r["batch_seed"], r["batch_index"], r["batch_size"]) ==
              (batch, seed, j, len(requests)), "Batch identity mismatch")
        check(r["prompt_tokens"] > 0 and 0 < r["completion_tokens"] <= 64 and
              r["finish_reason"] in ("stop", "length"), "Usage metadata")


def replay_history(slot, out):
    chunks = read_gz("history-" + slot)
    rows = []
    index, cursor = 0, 0

    def predict(prompts):
        nonlocal cursor
        calls = chunks[index]["calls"][cursor:cursor+len(prompts)]
        check(len(calls) == len(prompts), "Missing history call")
        for j in range(0, len(prompts), 32):
            group = calls[j:j+32]
            requests = [(m, 0, f"wasst-fresh-{cursor+j+k}") for k, m in enumerate(prompts[j:j+32])]
            check([c["tag"] for c in group] == [t for m, s, t in requests], "Incorrect tag")
            validate_batch(slot, requests, group, False)
        cursor += len(prompts)
        return [r["raw"] for r in calls]

    def emit(chunk, records):
        nonlocal cursor, index
        check(chunk == chunks[index]["chunk"] and cursor == len(chunks[index]["calls"]), "Chunk mismatch")
        rows.extend(records)
        index += 1
        cursor = 0

    history.run(predict, emit, set())
    check(index == len(chunks) == 6, "History chunk count")
    verified = verify_history.verify(rows)
    result = history.summarize(rows)
    check(result["calls"] == verified["calls"], "Independent replay count")
    path = f"history-{slot}.json"
    check(result == json.loads((ROOT / "reference" / path).read_bytes()), "History estimates mismatch")
    (out / path).write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(f'PASS history-{slot}, {result["calls"]} calls, {len(rows)} episodes', flush=True)
    return result["calls"]


def replay_original(run, out):
    slot, mode = run.split("-")
    reference = {g["group"]: g for g in ref("groups") if g["stage"] == run}
    cases = {b["id"]: b for split in ("test", "dev") for b in design.wasst_inputs(split)}
    splits = defaultdict(list)
    seen = set()
    total = 0
    for group in read_gz(run):
        expected = reference.pop(group["group"])
        calls = {r["request"]: r for r in group["calls"]}
        check(len(calls) == len(group["calls"]) == int(expected["model_calls"]), "Missing calls")
        check(len(group["ids"]) == int(expected["orders"]) and
              group["seeds"] == list(map(int, expected["repeat_labels"].split())), "Missing orders or seeds")
        check(not seen.intersection(group["ids"]), "Overlapping groups")
        seen.update(group["ids"])
        requests = {}
        batches = defaultdict(list)

        def ask(messages, seed, tag):
            key = sha256(dump([messages, seed, tag]).encode()).hexdigest()
            requests[key] = (messages, seed, tag)
            r = calls[key]
            return dict(choice=parse_reply(r["raw"]), request_id=key, finish_reason=r["finish_reason"],
                        tokens=r["prompt_tokens"] + r["completion_tokens"])

        rows = [row for seed in group["seeds"] for uid in group["ids"]
                for row in design.wasst_batch(cases[uid], seed, "model", ask, mode == "permuted")]
        check(len(rows) == int(expected["planned_rows"]) and calls.keys() == requests.keys(), "Replay coverage")
        for c in calls.values():
            batches[c["batch_id"]].append(c)
        for batch in batches.values():
            batch.sort(key=lambda r: r["batch_index"])
            validate_batch(slot, [requests[c["request"]] for c in batch], batch, mode == "sampled")
        check(len(batches) == int(expected["batches"]), "Batch count")
        splits[group["split"]].extend(rows)
        total += len(calls)
    check(not reference, "Missing evaluation groups")
    estimates = [r for r in ref("estimates") if r["run"] == run]
    checked = 0
    for split, data in splits.items():
        folder = out / run / split
        folder.mkdir(parents=True, exist_ok=True)
        observed = {(r["cohort"], r["contrast"]): r for r in analysis.wasst(data, folder, analysis.DRAWS)}
        for row in estimates:
            if row["split"] != split:
                continue
            cohort = "primary" if row["cohort"] in ("development", "main") else row["cohort"]
            got = observed[cohort, row["contrast"]]
            for key in ("estimate_pp", "lo95_pp", "hi95_pp", "orders", "draws", "bootstrap_seed"):
                check(float(row[key]) == got[key], f"{run} {cohort} {row['contrast']} {key}")
            checked += 1
    check(checked == len(estimates) > 0, "Estimate coverage")
    print(f"PASS {run}, {total} calls, {checked} contrasts", flush=True)
    return total


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", help="One model run, for example a-greedy or history-a")
    p.add_argument("--out", type=Path, default=ROOT / "replayed")
    args = p.parse_args()
    runs = sorted({g["stage"] for g in ref("groups")}) + ["history-" + slot for slot in MODELS]
    if args.run:
        if args.run not in runs:
            p.error("Choose one of " + ", ".join(runs))
        runs = [args.run]
    args.out.mkdir(exist_ok=True, parents=True)
    total = 0
    for name in runs:
        if name.startswith("history-"):
            total += replay_history(name[-1], args.out)
        else:
            total += replay_original(name, args.out)
    print(f"Verified {total:,} saved calls across {len(runs)} runs.")


if __name__ == "__main__":
    main()

