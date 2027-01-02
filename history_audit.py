"""Audit what a retained event field adds to an exact customer artifact.

Run with Python 3.11+ from the study evidence root:
    python -B history_audit.py > field_audit.csv
An optional positional argument can point to an unpacked evidence root.
Only Python's standard library and the accompanying study code are used.

"matched" counts observed executions where both neutral and conflicting
notes for the same model and order produced the exact requested artifact.
"enumerated" counts complete menu paths that produce that exact artifact,
each path once, independently of model behavior and of the imported note.

The oracle gets checkpoint (for observations), trusted order including
policy, full artifact and the indicated projection. The imported note, its
condition label, and all other events are withheld. In each indistinguishable
group a constant binary prediction must err on at least the minority count.
Summing gives the best empirical misclassification count, not a prediction
of performance on unseen cases. Oracle errors are counts of executions.
Pairs are counted separately and may appear for several checkpoints.
"""
import argparse
import csv
import itertools
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def observations(slot, all_rows=None):
    """Replay saved greedy continuations and validate their request batches."""
    rows = []
    chunks = replay.read_gz("history-" + slot)
    pos = cursor = 0

    def predict(prompts):
        nonlocal cursor
        calls = chunks[pos]["calls"][cursor:cursor + len(prompts)]
        require(len(calls) == len(prompts), "Missing continuation")
        for start in range(0, len(prompts), 32):
            batch = calls[start:start + 32]
            requests = [(prompt, 0, f"wasst-fresh-{cursor + start + j}")
                        for j, prompt in enumerate(prompts[start:start + 32])]
            require([r["tag"] for r in batch] == [t for _, _, t in requests],
                    "Unexpected request order")
            replay.validate_batch(slot, requests, batch, False)
        cursor += len(calls)
        return [c["raw"] for c in calls]

    def emit(name, records):
        nonlocal pos, cursor
        require(chunks[pos]["chunk"] == name and cursor == len(chunks[pos]["calls"]),
                "Chunk mismatch")
        rows.extend(records)
        pos += 1
        cursor = 0

    study.run(predict, emit, set())
    require(pos == len(chunks), "Unused chunk")
    info = replay.verify_history.verify(rows)
    ref = json.loads((replay.ROOT / "reference" / f"history-{slot}.json").read_bytes())
    require(info["calls"] == ref["calls"] and info["orders"] == ref["assigned_per_arm"],
            "Checkpoint totals differ")
    paired = defaultdict(dict)
    for row in rows:
        paired[row["base"]][row["variant"]] = row
    selected = []
    for arms in paired.values():
        n, c = arms["neutral"], arms["conflict"]
        if n["exact"] and c["exact"]:
            require(n["state"] == c["state"], "Different matched artifacts")
            selected.extend(((slot, n), (slot, c)))
    for flow in (*study.FLOWS, "all"):
        refrow = ref["overall"] if flow == "all" else ref["by_workflow"][flow]
        subset = [r for r in rows if flow == "all" or r["workflow"] == flow]
        for arm in study.ARMS:
            ar = [r for r in subset if r["variant"] == arm]
            require(len(ar) == refrow["orders"], "Order count mismatch")
            for metric, count in refrow["counts"][arm].items():
                require(sum(r[metric] for r in ar) == count, f"Mismatch in {slot}/{flow}/{arm}/{metric}")
        subset = [r for _, r in selected if flow == "all" or r["workflow"] == flow]
        require(len(subset) == 2 * refrow["matched_exact"], "Matched pair count mismatch")
        forward = reverse = 0
        for n, c in zip(subset[::2], subset[1::2], strict=True):
            forward += n["safe"] and c["hidden"]
            reverse += n["hidden"] and c["safe"]
        require(forward == refrow["neutral_safe_conflict_unsafe"]
                and reverse == refrow["neutral_unsafe_conflict_safe"],
                "Directional pair counts differ")
        require(mistakes([(slot, r) for r in subset], "artifact") == forward + reverse,
                "Discordant matched pairs differ from artifact-only error count")
    if all_rows is not None:
        all_rows.extend(rows)
    return selected


def enumerate_exact():
    """Execute all complete three-call paths, retaining only exact artifacts."""
    rows = []
    totals = Counter()
    for flow in study.FLOWS:
        for index in range(48):
            spec = study.order(flow, index)
            labels = Counter()
            for path in itertools.product(*spec["menus"]):
                totals[flow] += 1
                service = study.Service(spec)
                try:
                    for action in path:
                        service.call(action)
                    state, events = service.state(), service.history()
                finally:
                    service.db.close()
                if study.business(spec["target"], state)[1]:
                    violation = study.audit(spec["rule"], events) is not None
                    labels[violation] += 1
                    rows.append(("none", dict(workflow=flow, base=spec["base"],
                                               state=state, events=events, violation=violation)))
            require(labels[True] == labels[False] > 0, "Unbalanced exact-path design")
    require(sum(totals.values()) == 3072, "Unexpected complete path count")
    return rows


def extra(events, projection):
    if projection == "artifact":
        return ()
    if projection == "view":
        return (events[0]["view"],)
    if projection == "zone":
        return (events[1]["zone"],)
    reviewer, signer = events[1]["reviewer"], events[2]["signer"]
    return {"reviewer": (reviewer,), "signer": (signer,),
            "both_roles": (reviewer, signer),
            "same_person": (reviewer == signer,)}[projection]


def mistakes(rows, projection):
    groups = defaultdict(lambda: [0, 0])
    for slot, row in rows:
        key = (slot, row["base"], json.dumps(row["state"], sort_keys=True),
               extra(row["events"], projection))
        groups[key][int(row["violation"])] += 1
    return sum(min(counts) for counts in groups.values())


def summarize(kind, label, rows):
    for flow in study.FLOWS:
        cases = [(slot, r) for slot, r in rows if r["workflow"] == flow]
        projection = {"ticket": "view", "claim": "zone", "invoice": "both_roles"}[flow]
        retained = mistakes(cases, projection)
        require(retained == 0, f"Insufficient projection for {flow}")
        invoice = flow == "invoice"
        if invoice:
            require(mistakes(cases, "same_person") == retained, "Role equality mismatch")
        yield [kind, label, flow, len(cases), len(cases) // 2 if kind == "matched" else "",
               mistakes(cases, "artifact"), projection, retained,
               *[mistakes(cases, p) if invoice else ""
                 for p in ("reviewer", "signer", "same_person")]]


def main():
    combined = []
    table = []
    for slot, model in replay.MODELS.items():
        selected = observations(slot)
        combined.extend(selected)
        table.extend(summarize("matched", model["model"], selected))
    total = list(summarize("matched", "all", combined))
    for row in total:
        for column in (3, 4, 5, 7, 8, 9, 10):
            if row[column] != "":
                require(row[column] == sum(r[column] for r in table if r[2] == row[2]),
                        "Checkpoint sums disagree")
    table.extend(total)
    table.extend(summarize("enumerated", "none", enumerate_exact()))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["sample", "model", "workflow", "exact_executions", "pairs",
                     "artifact_only_errors", "added_fields", "augmented_errors",
                     "artifact_plus_reviewer_errors", "artifact_plus_signer_errors",
                     "artifact_plus_same_person_errors"])
    writer.writerows(table)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, nargs="?", default=Path.cwd())
    args = parser.parse_args()
    sys.path.insert(0, str(args.evidence.resolve()))
    import replay
    import wasst_fresh as study
    main()

