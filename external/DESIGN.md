# External evaluation design

The aim is to check whether the grouping test transfers to a benchmark whose authors chose the tasks, policies, agents and success criteria. This is a retrospective analysis. This design was recorded after checking the public data layout, illustrative records, policies and availability but before computing flag rates. It has no public preregistration.

## Selection

Use the public Sierra 2026 text submissions in the pinned τ²-Bench index that list both the airline and retail trajectories. There are eight configurations among the identified February 26 and March 2 submissions. Use all their available records, without choosing configurations by reward. Keep the 2025 legacy results out of this analysis because their tasks predate revisions. Use the policy in each release. Report incomplete coverage and data integrity exclusions if present.

## Questions

1. In each domain, how often do successful agent runs violate the one-call-per-turn instruction? A flag means that one assistant message requests at least two tools. It refers to bundling requests. We do not infer that they executed simultaneously. As a stricter test require successful tool responses for at least two calls in one batch. Separate simultaneous natural-language answers are outside this measure.
2. Do repeated successes for the same task and configuration disagree on the flag despite matching the target database? Require full archived reward and a recorded positive database match. Count mixed groups and minimum errors by Equation 2 for task, domain and configuration plus the benchmark-equivalent database outcome. Include singletons in the error denominator and give the number of repeated groups separately. Compare the same grouping enriched with total requested call count, the ordered names of calls without turn boundaries, or the number of calls per assistant action turn. Keep failures and ineligible rows visible in the accounting.
3. For retail, check two additional procedural requirements. Flag a successful read of a user or order record before a successful email or name-and-ZIP identity lookup. Separately flag a successful change to an order without a prior status observation for that order. Inspect the tool schema to define observable evidence. Use these narrower tests as secondary diagnostics only. Absence of a flag cannot certify full compliance.

## Reporting

Use descriptive counts. Each submitted trace counts once. Do not treat repeats or configurations as independent tasks. If interval estimates are used, resample task IDs within domain with all configurations and trials kept together. Preserve observed null results. Do not pool the different studies or compare their magnitudes as if each tested the same policy. No new model inference, benchmark rescore or live service is needed.
