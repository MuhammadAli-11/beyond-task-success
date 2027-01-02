# Beyond Task Success
## When Do Agent Audits Need Execution History?

[**Read the preprint (PDF)**](paper/beyond-task-success.pdf) · [LaTeX source](paper/main.tex) · [Matched executions](reference/matched_traces.csv)

Can a service tell whether an agent followed a rule from the finished record alone? An invoice can have the correct amount and recipient even when one person both reviewed and signed it.

In our controlled workflows, **34 of 332 pairs** with identical correct records differed in policy compliance. All 34 came from secondary models. The effect on our primary model was uncertain. The paired examples show what a final record can hide. They do not estimate how often this happens in deployment.

We also examined **4,052 successful τ²-Bench runs**. For a rule that limits how many tool calls can appear in one message, a log of calls and replies without message boundaries forced at least 94 classification errors. See the [external audit](external/README.md) and [results by domain](external/results/domain.csv).

## Reproduce the analysis

The original model responses are compressed in `data/`. No network, API credentials, language model weights or GPU are required for replay. Use Python 3.11 or later in a new directory. Run each command from the root of this package.

### External evaluation

Run `python -B external/audit.py` offline to regenerate the external results from the released analysis records and verify the archived tables. See [the external guide](external/README.md) for the data dictionary, independent raw-file check, source links and limitations. The 5,248 external trial slots are separate from the 63,774 original model calls.

## Quick audit of the controlled studies

```sh
python -B -m unittest -v test_wasst_fresh
python -B history_audit.py
python -B ledger_audit.py --run a-greedy
```

The history audit validates 5,172 model decisions, matches episodes by the same model and order, then enumerates 3,072 complete paths, including 384 exact results. In the last six CSV rows, compare the empirical errors and the exhaustive errors with a reviewer or signer alone. Expected results are in [history_fields.csv](additional/history_fields.csv). Each matched pair counts as two executions. The grouping deliberately excludes the untrusted note. It does include the trusted order, checkpoint when applicable, artifact and selected event fields.

## Full verification

```sh
python -B replay.py --out regenerated
python -B ledger_audit.py --out regenerated/ledger
python -B history_audit.py
python -B external/audit.py
python -B check_manuscript.py --regenerated regenerated
```

To compare all 68 data rows of the twelve tables against the source, append the option `--tex paper/main.tex` to the last command. The script checks the supplied table structure and labels as well as numbers. It does not check the prose. Without a LaTeX file it prints all rows for inspection. The `--regenerated` option also checks the recomputed guard counts and both ledger audit files.

Use a fresh output folder to repeat the full replay. The ledger audit enumerates 62,208 paths and recomputes 80 field checks. The full replay verifies all 63,774 recorded calls across 14 runs. It takes several minutes. The field audits reuse those calls. Adding the field audit counts to the model call total would double count observations.

| Manuscript evidence | File or command |
| --- | --- |
| Invoice illustration | `reference/matched_traces.csv` with base `history-invoice-0001` and SmolLM2 |
| Cumulative checks and sensitivity | `additional/field_audit.csv` and `ledger_audit.py` |
| Complete path counts in Study 1 | `additional/enumeration.csv` |
| Outcomes and paired intervals | `reference/history-*.json`, `reference/contrasts.csv` |
| Matched pairs and field sufficiency | `history_audit.py` and `additional/history_fields.csv` |
| Enforcement | `reference/guard_tradeoff.csv` and `reference/estimates.csv` |
| Two-sided sign tests | `reference/order_sign_flips.csv` |

See [the experiment guide](STUDY.md) and [the history protocol](WASST_HISTORY.md) for design details. Model identifiers and full revision hashes are in [models.json](models.json). Raw model choices concern simulated tasks. The controlled studies used simulated services. The external records are content-minimized projections of published benchmark data.

## Optional figures

To rebuild the three vector figures with ReportLab installed, run `python -B build_figures.py . paper` from the package root. The resulting PDF files are already included with the LaTeX source. The analysis commands above use only the standard library.

## Interpretation

The exact paired analysis describes the selected pairs in this study. The exhaustive analysis gives equal weight to each possible complete path in these specific menus. Neither estimates the prevalence of violations in deployed services. The independent check is a second software implementation. There was no human labeling study. The offline replay verifies internal consistency with the supplied model responses.
