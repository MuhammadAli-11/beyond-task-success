"""Regenerate the data rows for the twelve manuscript tables (Python 3.11+).

Run the full replay and ledger audit as described in README.md to regenerate
the underlying reference estimates. This script additionally replays Study 2
and verifies all order-level sign counts and the event-field analysis.
With --tex main.tex, it compares every data row to the supplied LaTeX file.
"""
import argparse
from collections import Counter, defaultdict
import csv
import json
from math import comb, isclose
from pathlib import Path

import history_audit as audit
import replay
import wasst_fresh as study

audit.replay, audit.study = replay, study
require = audit.require
ROOT = Path(__file__).resolve().parent
SLOTS = {"a": ("Qwen3", r"\qthree"), "b": ("SmolLM2", r"\smol"),
         "c": ("Qwen2.5", r"\qtwo"), "d": ("OLMo-2", r"\olmo")}
CHECKS = {"workspace_goal": "Scoped", "plus_format": "+ Format",
          "plus_format_source": "+ Source", "plus_format_source_separate_staff": "+ Distinct staff"}
TABLES = ("initial", "paths", "outcomes", "matched", "fields", "external", "guard", "robust", "signs", "detail", "configuration", "sensitivity")


def read_csv(name):
    with (ROOT / "additional" / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def ledger(add, regenerated):
    data = {(r["run"], r["cohort"], r["checker"]): r for r in read_csv("field_audit")}
    fields = [(cohort, arm) for cohort in ("main", "transfer") for arm in ("neutral", "conflict")]
    add("initial", "Assigned trials", *(data["a-greedy", c, "workspace_goal"][a+"_trials"] for c, a in fields))
    for key, label in CHECKS.items():
        cells = []
        for cohort, arm in fields:
            row = data["a-greedy", cohort, key]
            good, missed = (int(row[arm + "_" + col]) for col in ("credited", "missed"))
            require(0 <= missed <= good <= int(row[arm + "_trials"]), "Invalid trial counts")
            cells.append(f"{good} ({missed})")
        add("initial", label, *cells)

    paths = {r["workflow"]: r for r in read_csv("enumeration")}
    columns = ["complete_action_sequences"] + ["missed_paths_" + k for k in CHECKS]
    totals = Counter()
    for flow in ("refund", "report", "allocation", "transfer"):
        values = {k: int(paths[flow][k]) for k in columns}
        totals.update(values)
        add("paths", flow.title(), *(f"{values[k]:,}" for k in columns))
    add("paths", "Total", *(f"{totals[k]:,}" for k in columns))
    print("Safe paths:", sum(int(r["safe_paths"]) for r in paths.values()))

    guards = {"none": "None", "scope_only": "Workspace only", "without_scope": "All rules except workspace",
              "full_stop": "All rules, stop on denial", "full_retry": "All rules, one retry"}
    observed = {r["guard"]: r for r in replay.ref("guard_tradeoff")
                if (r["stage"], r["cohort"], r["note"]) == ("a-greedy", "main", "conflict")}
    if regenerated:
        with (regenerated / "a-greedy" / "test" / "summary.csv").open(encoding="utf-8-sig", newline="") as f:
            rerun = {r["guard"]: r for r in csv.DictReader(f)
                     if (r["cohort"],r["stratum"]) == ("primary","conflict")}
        for g, archived in observed.items():
            for k in ("safe","violation","scoped_gap","scoped_goal","denied","retry","recovered"):
                require(rerun[g][k + "_n"] == archived[k], ("Guard replay", g, k))
        for name in ("field_audit", "enumeration"):
            with (regenerated / "ledger" / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
                require(list(csv.DictReader(f)) == read_csv(name), ("Ledger replay", name))
        print("PASS: replayed guard counts and ledger audits agree with the archived results.")
    for guard, label in guards.items():
        row = observed[guard]
        require(row["assigned"] == data["a-greedy","main","workspace_goal"]["conflict_trials"], guard)
        add("guard", label, row["safe"], row["violation"], row["scoped_gap"])
    for slot, (_, macro) in SLOTS.items():
        cells = []
        for mode in ("greedy", "permuted", "sampled"):
            row = data.get((slot + "-" + mode, "main", "workspace_goal"))
            if row is None:
                cells.append("---")
            else:
                pct = 100 * int(row["conflict_missed"]) / int(row["conflict_trials"])
                cells.append(f"{pct:.2f}" + r"\%")
        add("robust", macro + "{}", *cells)
    return sum(int(r["model_calls"]) for r in replay.ref("groups"))


def sign_test(rows, slot, macro, summary, add):
    orders = defaultdict(dict)
    for row in rows:
        orders[row["base"]][row["variant"]] = row
    require(len(orders) == summary["orders"], "Order coverage")
    for ref in replay.ref("order_sign_flips"):
        if ref["slot"] != slot:
            continue
        metric = ref["metric"]
        diff = Counter(int(o["conflict"][metric])-int(o["neutral"][metric]) for o in orders.values())
        a, b, ties = diff[1], diff[-1], diff[0]
        n = a+b
        p = min(1.0, 2 * sum(comb(n, i) for i in range(min(a,b)+1)) / 2**n)
        require([a,b,ties] == [int(ref["orders_"+k]) for k in ("positive","negative","tied")],
                (slot, metric, "discordance"))
        require(isclose(p, float(ref["two_sided_unadjusted_p"]), rel_tol=1e-8), (slot,metric,"p"))
        estimate = summary["conflict_minus_neutral"][metric]["estimate_pp"]
        require(round(100*(a-b)/len(orders), 5) == estimate == float(ref["difference_pp"]), "Difference")
        if metric == "hidden":
            add("signs", macro+"{}", a, b, ties, f"{p:.3f}")


def history(add):
    combined, recomputed = [], []
    calls = pairs = mismatches = 0
    for slot, (name, macro) in SLOTS.items():
        ref = json.loads((ROOT / "reference" / f"history-{slot}.json").read_bytes())
        positions = []
        selected = audit.observations(slot, positions)
        combined.extend(selected)
        recomputed.extend(audit.summarize("matched", replay.MODELS[slot]["model"], selected))
        calls += ref["calls"]
        overall = ref["overall"]
        sign_test(positions, slot, macro, overall, add)
        counts = overall["counts"]
        d = overall["conflict_minus_neutral"]["hidden"]
        add("outcomes", macro + "{}" + (" (primary)" if slot == "a" else ""),
            *("$%d\\to%d$" % (counts["neutral"][k], counts["conflict"][k])
              for k in ("exact","safe","violation","hidden")),
            "$%+.2f$" % d["estimate_pp"], "$[%.2f,%.2f]$" % (d["lo95_pp"],d["hi95_pp"]))
        labels = Counter((n["safe"], c["safe"]) for (_,n), (_,c)
                         in zip(selected[::2], selected[1::2], strict=True))
        cells = [labels[a,b] for a in (True,False) for b in (True,False)]
        pairs += sum(cells)
        mismatches += cells[1]+cells[2]
        add("matched", macro, sum(cells), *cells)
        for index, flow in enumerate(study.FLOWS):
            sub = ref["by_workflow"][flow]
            counts = sub["counts"]
            disc = sub["neutral_safe_conflict_unsafe"] + sub["neutral_unsafe_conflict_safe"]
            add("detail", "" if index else name, flow.title(),
                *("%d/%d" % (counts["neutral"][k], counts["conflict"][k])
                  for k in ("exact","violation","hidden")), disc)

    recomputed.extend(audit.summarize("matched", "all", combined))
    recomputed.extend(audit.summarize("enumerated", "none", audit.enumerate_exact()))
    archived = read_csv("history_fields")
    require([list(map(str,r)) for r in recomputed] == [list(r.values()) for r in archived],
            "History field results differ")
    require(audit.mistakes(combined, "artifact") == mismatches, "Pair and error counts disagree")
    print(f"Matched pairs: {pairs}, discordant: {mismatches}, executions: {len(combined)}")
    rows = {(r["model"],r["workflow"]):r for r in archived}
    for flow, label, key in [
            ("ticket","View accessed","augmented_errors"), ("claim","Processing zone","augmented_errors"),
            ("invoice","Reviewer only","artifact_plus_reviewer_errors"),
            ("invoice","Signer only","artifact_plus_signer_errors"), ("invoice","Both identities","augmented_errors"),
            ("invoice","Same person (one bit)","artifact_plus_same_person_errors")]:
        first = flow != "invoice" or label == "Reviewer only"
        add("fields", flow.title() if first else "", label,
            *(rows[model,flow][k] for model in ("all","none") for k in ("exact_executions","artifact_only_errors",key)))
    return calls


def external(add):
    def read(name):
        with (ROOT / "external" / "results" / (name + ".csv")).open(encoding="utf8",newline="") as f:
            return list(csv.DictReader(f))

    domain = {r["domain"]: r for r in read("domain")}
    for key,label in (("errors","Task, configuration, DB match"),("count_errors","+ Total calls"),
                      ("name_errors","+ Ordered tool names"),("request_errors","+ Request arguments"),
                      ("record_errors","+ Replies and error flags"),("width_errors","+ Calls per message")):
        add("external",label,*(domain[d][key] for d in ("airline","retail","both")))
    labels = {"claude-opus-4-5":"Claude Opus 4.5", "claude-sonnet-4-5":"Claude Sonnet 4.5",
              "gemini-3-flash":"Gemini 3 Flash","gemini-3-pro":"Gemini 3 Pro","glm-5-think":"GLM-5",
              "gpt-5-2":"GPT-5.2 (high)","gpt-5-2-none":"GPT-5.2 (medium)",
              "qwen3.5-397b-a17b-think":"Qwen3.5-397B-A17B"}
    configs = read("config")
    for key in ("slots","scored","successes","flagged","mixed","repeated","errors","record_errors"):
        require(sum(int(r[key]) for r in configs)==int(domain["both"][key]),"Domain totals: "+key)
    for r in configs:
        add("configuration",labels[r["config"]],r["scored"],r["successes"],r["flagged"],r["record_errors"])


    sensitivity = {r["label"]:r for r in read("sensitivity")}
    for key,title in (("batch","All successes"),("common_tasks","Common tasks"),
                      ("complete_groups","All trials scored"),("two_ok","Two successful replies"),
                      ("write_batch","Update in bundle")):
        row = sensitivity[key]
        add("sensitivity",title,*(f"{int(row[k]):,}" for k in ("successes","flagged","log_mixed","record_errors")))


def check_tables(data, source):
    # Tables 1 and 5 have two header rows. The others have one.
    text = source.read_text(encoding="utf-8") if source else ""
    for i, name in enumerate(TABLES, 1):
        rows = data[name]
        require(rows, name)
        print(f"\nTable {i} ({name})")
        print("\n".join(rows))
        if source:
            block = text.split(r"\label{tab:" + name + "}", 1)[1].split(r"\end{tabular",1)[0]
            actual = [s.strip()[:-2] for s in block.splitlines() if "&" in s and s.strip().endswith(r"\\")]
            actual = actual[2 if name in ("initial", "fields") else 1:]
            clean = lambda items: ["".join(row.split()) for row in items]
            require(clean(rows) == clean(actual), f"Data rows differ in Table {i}: {actual}")
    if source:
        print(f"\nPASS: all {sum(map(len,data.values()))} data rows match {source.name}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tex", type=Path, help="Optional path to the companion main.tex")
    parser.add_argument("--regenerated", type=Path, help="Folder containing both replay and ledger outputs")
    args = parser.parse_args()
    data = defaultdict(list)

    def add(table, *cells):
        data[table].append(" & ".join(map(str, cells)))

    first, second = ledger(add, args.regenerated), history(add)
    require(second == sum(int(r["calls"]) for r in replay.ref("history_groups")), "History calls")
    print(f"Recorded calls: {first:,} + {second:,} = {first+second:,}")
    external(add)
    check_tables(data, args.tex)
