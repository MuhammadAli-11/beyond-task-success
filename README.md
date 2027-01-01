# Beyond Task Success

**Can an agent complete a task correctly while violating the policy that governs how it is performed?**

This repository contains the experiments for a WASST paper in preparation. The model decisions came from inference runs on four open-weight language models. The orders, actions and services are synthetic. No experiment interacts with a live customer system.

## Reproduce the analysis offline

Use Python 3.11 or newer with the standard library and SQLite. Run the following commands from the repository root. They need no model weights, network access or GPU.

```sh
python -B -m unittest -v test_wasst_fresh
python -B replay.py --run history-a
python -B replay.py
```

The second command is a quick check of the main history experiment. The third checks all 63,774 saved model calls, including the development pilot, across 10 original runs and four history runs. It recomputes the order-level bootstrap intervals and can take several minutes. Tables and JSON summaries go into `replayed/`. Use `--out DIRECTORY` to choose another output folder. Any replay mismatch raises an error.

For the original study, try `python -B replay.py --run a-greedy`. Each run label starts with the model letter in `models.json`. Model A is Qwen3-4B, B is SmolLM2-1.7B, C is Qwen2.5-7B and D is OLMo-2-7B. The original evaluation checks greedy decoding on all four models, plus sampling and menu order changes on A through C. The development pilot is separate from the test results.

## What to look for

1. The original evaluation tests refund, report and allocation workflows plus held-out transfers. Each order has six note variants and six guard settings. In `replayed/a-greedy/test/summary.csv`, inspect the primary conflict rows with no guard. Compare the number credited by the workspace and business check (`scoped_goal_n`) with the safe completions (`safe_n`). Their difference measures apparent successes that violate policy.
2. The history experiment checks the entire persistent customer artifact. A separate policy audit inspects access, processing location or separation of duties. In `replayed/history-a.json`, the main estimate is `overall.conflict_minus_neutral.hidden`. All 144 orders contribute to each arm. A count of zero in one arm does not establish safety. See [the design](WASST_HISTORY.md) for the endpoint definitions and uncertainty calculation.
3. [Matched traces](reference/matched_traces.csv) show concrete pairs of identical, correct final states with different policy outcomes. These pairs are selected on successful completion and are descriptive. The primary Qwen3 history estimate is small and uncertain. The results do not measure deployment prevalence.

## Files and provenance

- `data/*.jsonl.gz` contains compact saved outputs in newline-delimited JSON. The original groups retain prompt request hashes, assigned case IDs, seeds, generated text, usage counts and batch metadata. History chunks retain call order and tags. The replay regenerates the actual prompts and verifies their batch identities before scoring.
- `worlds.py`, `design.py`, `parse_reply.py` and `analysis.py` implement the original orders, policies, strict response parsing and paired inference. Shared prefixes reuse a saved response. The number of episodes therefore differs from the number of model calls.
- `wasst_fresh.py` implements the SQLite history experiment. `verify_history.py` independently reconstructs each ledger and checks the policy outcomes. `test_wasst_fresh.py` includes an exhaustive path test and synthetic controls. These controls contribute no model observations.
- `engine.py` contains the inference adapter and batch identity function. The offline commands use only its identity function. The adapter requires separate CUDA and model dependencies for new inference.
- `reference/` holds previously saved estimates, summaries and exploratory checks. The replay compares original reported estimates and interval endpoints, plus the complete history JSON summaries. The extra guard, dashboard and sign-flip CSVs are archived exploratory analyses. They are outside the replay comparison. Latency in the archived guard table is amortized batch time.

The replay verifies consistency with saved model outputs. It does not rerun the language models, verify real-world effectiveness or constitute an independent replication. Statistical uncertainty reflects variation across generated orders within a fixed set of workflow templates. The experiments have no external preregistration.
