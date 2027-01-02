# External evaluation on τ²-Bench

This folder supports Section 6, Appendix D and Figure 3 of the review draft. It contains a retrospective analysis of public benchmark records. The agents and user simulator were run by the benchmark contributors. We did not run these models, change their recorded scores or create a new leaderboard submission.

## Offline reproduction

Use Python 3.11 or later. Run these commands in this directory. No dependencies outside the standard library are required.

```sh
python -B -m unittest -v test_audit
python -B audit.py
python -B audit.py --write regenerated
```

The default audit recalculates all outputs from `episodes.jsonl.gz` and compares them to every file in `results/`. The third command writes a separate copy. The parent folder includes a checker for the numeric rows of all twelve LaTeX tables. First run this external audit, then run the table checker. Figures use the parent's ReportLab script. The scripts never call a model.

## Optional verification from the original publisher files

The 16 public JSON files occupy 500,732,402 bytes. To download them from the publisher and verify checksums, request and reply linkage, trial coverage, policy consistency and all derived records, use a dedicated directory.

```sh
python -B extract.py --raw original --download
python -B verify_raw.py original
```

If the files are already available locally, omit `--download`. The extractor checks SHA-256 before parsing each release. It stops if the archive has changed. The verification script uses a separate implementation that identifies tool response blocks and checks the classification independently of the request grouping. It recreates the exact ordered log using the original tool names, sorted argument keys, unmodified reply strings and error flags. It does not import the extraction or audit implementation. The scripts assume an unmodified source manifest. Keep the original downloads separate from any anonymous supplement.

## Benchmark choice

[τ²-Bench](https://proceedings.mlr.press/v306/barres26a.html) provides externally designed tasks, published policies, trial-level rewards and repeated runs. [AgentPex](https://doi.org/10.1145/3786335.3813153) analyzed procedural failures on this benchmark, including multiple calls in a turn. [Lee and Barke](https://arxiv.org/abs/2610.25552) evaluated tool constraints on it. [Near-Miss](https://doi.org/10.18653/v1/2026.gem-main.30) used a verified airline variant. The external test asks which observations are sufficient to reconstruct one specific property of the trace. It does not claim discovery of a new kind of failure.

The [pinned public submission index](https://github.com/sierra-research/tau2-bench/tree/9826b62bc1ef4d00e70339c0d84a083d7e35ec79/web/leaderboard/public/submissions) and the public [leaderboard](https://taubench.com/) identify the source files. We included the eight Sierra text configurations in the February 26 and March 2, 2026 cohorts with both airline and retail data. We selected these domains because they share the same tool-call rule. We did not mix these records with the [older paper archive](https://github.com/sierra-research/tau2-bench/blob/9826b62bc1ef4d00e70339c0d84a083d7e35ec79/data/tau2/results/final/README.md). See `sources.json` for direct URLs and hashes. The recorded software revisions are provenance metadata from the files. Replication uses the stored trajectories and does not require a checkout of those revisions. A copy of the upstream project license is included. No license for proprietary model weights is implied.

## What is represented

The [airline](https://github.com/sierra-research/tau2-bench/blob/v1.0.1/data/tau2/domains/airline/policy.md) and [retail](https://github.com/sierra-research/tau2-bench/blob/v1.0.1/data/tau2/domains/retail/policy.md) texts were compared with the policies stored in these runs. The code tests whether more than one request appears in any assistant message. The test is observable even if the backend serializes calls. The flags are audit labels defined for this study. They are not official violation labels, proof of concurrent execution, or a measure of harm.

Each JSON line represents one trial slot. All 5,248 slots are present. The 78 infrastructure errors have no reward or tool projection. Task identifiers belong to the benchmark. The field `config` identifies the submission. The GPT-5.2 directory ending in “none” records medium reasoning effort in both files. We display the recorded setting.

| Field | Meaning |
| --- | --- |
| domain, config, task, trial | Domain, submission label, task number and trial index, starting at zero |
| end, reward, db | Recorded termination, official binary reward and database match |
| common_target | Reference tool names and arguments agree with the majority of configurations for this task |
| turns | One list for each tool-bearing assistant message, in order |
| Each list entry | Tool name, successful response indicator, within-trial order ordinal or null, status observed indicator |
| request_class | Local equality class for the ordered sequence of tool names and arguments |
| record_class | Local equality class for that sequence including response text and error flags |

Class numbers are meaningful only within the same configuration, domain and task. They identify equality without retaining request arguments or response contents. Keys ignore call identifiers, timing, conversational text and message boundaries. The projections omit customer data, model reasoning and free text. Hashes in the source manifest verify integrity. The analysis uses direct equality of canonicalized records.

## Reading the outputs

- `domain.csv` reports all trial slots, scored episodes, successful episodes, flags, groups and lower bounds. Among 4,052 successes, 302 of 1,142 repeated task and configuration groups were mixed. After adding the entire ordered tool sequence without message boundaries, 83 of 736 repeated groups remained mixed. The minimum number of errors on this fixed collection fell from 375 to 94. It is zero when message sizes are available. The number of mixed groups and the number of misclassified runs have different units.
- `config.csv` gives the same quantities by configuration. Every submission remains in the analysis, including the one with no bundled calls.
- `sensitivity.csv` includes the structural checks in the local design note and exploratory subsets. `common_tasks` removes the 11 airline tasks with differing reference actions for every configuration. `complete_groups` removes any task and configuration group with a missing score. `two_ok` requires at least two non-error replies in the same block. `write_batch` requires at least one successful response to an update tool in a bundle. `any_write` conditions on an update anywhere. `preauth` and `no_status` restrict the denominator to episodes with a successful protected read or a successful order update. The status check accepts any prior response carrying the same order ID and status. A result in the same message cannot be used when choosing another request in that message.
- `mixed_groups.csv` lists the baseline mixed groups. `example.csv` gives the four illustrated trial structures for Gemini 3 Pro retail task 96. The example was selected after inspecting the results. `lookup_timing.json` separates missing, later and same-message identity lookups.
- `intervals.json` contains 95% percentile intervals. The 5,000 stratified bootstrap draws resample tasks with all configurations and trials together. Seed 314159 fixes the computation. Draws resample task contributions to the empirical error statistic. These intervals do not cover uncertainty over other models or production services.

This validation tests how much evidence is lost in a particular representation of a trace. It cannot establish a causal effect of conflicting notes. Simulated users and archived benchmark labels remain limitations. We have no independent human compliance annotations.
