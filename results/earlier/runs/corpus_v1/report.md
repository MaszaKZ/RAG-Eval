# Pipeline run: corpus_v1

Seven NVIDIA filings (10-Qs for Q1-Q3 fiscal 2024 and 2025, 10-K fiscal 2024). Structured questions labelled from the fact index, reviewed by a fourth model family, split into dev and test. Three RAG systems: the assignment's baseline, the best configuration with the prompts tuned on the single-filing benchmark, and the same with the general prompts.

Items: 70 dev, 74 test (0 of the test items were written independently of this project's generator).

## How far these numbers can be trusted

- `baseline`: one version (061014336807) has been scored on the test set. Its test score is held out.
- `best`: one version (003a039e8657) has been scored on the test set. Its test score is held out.
- `best_general`: one version (fac921ab20ee) has been scored on the test set. Its test score is held out.
- `best_perperiod`: one version (0a8d38c2a09c) has been scored on the test set. Its test score is held out.
- `best_docroute`: one version (5346cf493668) has been scored on the test set. Its test score is held out.
- No independently written questions. Dev and test items come from the same generator and share its question patterns (a metric, a scope, a period), which the answer prompts were also written around. A held-out score here shows the system is not fitted to particular items; it does not show it handles questions of other kinds. Add questions with `external_items` in the config (see pipelines/external_items.example.jsonl).
- Model families: item writer: openai; fact index and grader: google; reviewer: x-ai; answerer of 'baseline': openai; answerer of 'best': anthropic; answerer of 'best_general': anthropic; answerer of 'best_perperiod': anthropic; answerer of 'best_docroute': anthropic. The reviewer shares a family with no other part.
- Reviews and grades are by models. No item or grade here was checked by a person unless it is in the human queue and someone worked through it.

## Test results

Run once the systems were final (`--stages test`).

Fully correct on the required key points, with a 95% bootstrap interval:

| capability | n | baseline | best | best_general | best_perperiod | best_docroute |
|---|---|---|---|---|---|---|
| ALL | 74 | 0.65 [0.54, 0.76] | 0.86 [0.78, 0.93] | 0.85 [0.77, 0.93] | 0.76 [0.66, 0.85] | 0.91 [0.84, 0.96] |
| corpus_annual | 13 | 0.77 [0.54, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] |
| corpus_cross_compare | 12 | 0.42 [0.17, 0.67] | 0.83 [0.58, 1.00] | 0.83 [0.58, 1.00] | 0.50 [0.25, 0.83] | 0.83 [0.58, 1.00] |
| corpus_latest | 12 | 0.67 [0.42, 0.92] | 0.83 [0.58, 1.00] | 0.75 [0.50, 1.00] | 0.83 [0.58, 1.00] | 1.00 [1.00, 1.00] |
| corpus_missing | 12 | 0.83 [0.58, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] |
| corpus_partial | 13 | 0.69 [0.38, 0.92] | 0.77 [0.54, 1.00] | 0.77 [0.54, 1.00] | 0.77 [0.54, 1.00] | 0.92 [0.77, 1.00] |
| corpus_restated | 2 | 0.50 [0.00, 1.00] | 0.50 [0.00, 1.00] | 0.50 [0.00, 1.00] | 0.50 [0.00, 1.00] | 0.00 [0.00, 0.00] |
| corpus_trend | 10 | 0.50 [0.20, 0.80] | 0.80 [0.50, 1.00] | 0.80 [0.50, 1.00] | 0.40 [0.10, 0.70] | 0.80 [0.50, 1.00] |

The same on all key points (the stricter rule): `baseline` 0.64, `best` 0.86, `best_general` 0.85, `best_perperiod` 0.76, `best_docroute` 0.91.

Paired against `baseline`:

- `best`, required points: 0.65 -> 0.86, P(not better) = 0.00
- `best`, all points: 0.64 -> 0.86, P(not better) = 0.00
- `best_general`, required points: 0.65 -> 0.85, P(not better) = 0.00
- `best_general`, all points: 0.64 -> 0.85, P(not better) = 0.00
- `best_perperiod`, required points: 0.65 -> 0.76, P(not better) = 0.02
- `best_perperiod`, all points: 0.64 -> 0.76, P(not better) = 0.01
- `best_docroute`, required points: 0.65 -> 0.91, P(not better) = 0.00
- `best_docroute`, all points: 0.64 -> 0.91, P(not better) = 0.00

## Dev results

The items the systems were developed against. Expect these to be higher than test.

Fully correct on the required key points, with a 95% bootstrap interval:

| capability | n | baseline | best | best_general | best_perperiod | best_docroute |
|---|---|---|---|---|---|---|
| ALL | 70 | 0.59 [0.47, 0.70] | 0.74 [0.64, 0.84] | 0.76 [0.66, 0.86] | 0.70 [0.59, 0.80] | 0.89 [0.81, 0.96] |
| corpus_annual | 11 | 0.73 [0.45, 1.00] | 0.91 [0.73, 1.00] | 0.91 [0.73, 1.00] | 0.91 [0.73, 1.00] | 0.91 [0.73, 1.00] |
| corpus_cross_compare | 12 | 0.42 [0.17, 0.67] | 0.58 [0.33, 0.83] | 0.58 [0.33, 0.83] | 0.67 [0.42, 0.92] | 0.83 [0.58, 1.00] |
| corpus_latest | 12 | 0.50 [0.25, 0.75] | 0.58 [0.33, 0.83] | 0.67 [0.42, 0.92] | 0.58 [0.33, 0.83] | 1.00 [1.00, 1.00] |
| corpus_missing | 12 | 0.67 [0.42, 0.92] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] |
| corpus_partial | 12 | 0.67 [0.42, 0.92] | 0.83 [0.58, 1.00] | 0.83 [0.58, 1.00] | 0.50 [0.25, 0.83] | 0.92 [0.75, 1.00] |
| corpus_restated | 1 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 0.00 [0.00, 0.00] |
| corpus_trend | 10 | 0.50 [0.20, 0.80] | 0.50 [0.20, 0.80] | 0.50 [0.20, 0.80] | 0.50 [0.20, 0.80] | 0.70 [0.40, 1.00] |

The same on all key points (the stricter rule): `baseline` 0.57, `best` 0.74, `best_general` 0.76, `best_perperiod` 0.70, `best_docroute` 0.89.

Paired against `baseline`:

- `best`, required points: 0.59 -> 0.74, P(not better) = 0.00
- `best`, all points: 0.57 -> 0.74, P(not better) = 0.00
- `best_general`, required points: 0.59 -> 0.76, P(not better) = 0.00
- `best_general`, all points: 0.57 -> 0.76, P(not better) = 0.00
- `best_perperiod`, required points: 0.59 -> 0.70, P(not better) = 0.01
- `best_perperiod`, all points: 0.57 -> 0.70, P(not better) = 0.01
- `best_docroute`, required points: 0.59 -> 0.89, P(not better) = 0.00
- `best_docroute`, all points: 0.57 -> 0.89, P(not better) = 0.00

## Item review (acceptance test per type)

| capability | items | reviewed first | errors | error upper 95% | accepted | then reviewed | how |
|---|---|---|---|---|---|---|---|
| corpus_annual | 24 | 22 | 0 | 0.149 | yes | 0 | sampled |
| corpus_cross_compare | 25 | 22 | 1 | 0.218 | no | 3 | sampled, then escalated |
| corpus_latest | 24 | 22 | 0 | 0.149 | yes | 0 | sampled |
| corpus_missing | 24 | 22 | 0 | 0.149 | yes | 0 | sampled |
| corpus_partial | 25 | 22 | 0 | 0.149 | yes | 0 | sampled |
| corpus_restated | 3 | 3 | 0 | 0.562 | no | 0 | full review (fewer items than the smallest sample that can pass) |
| corpus_trend | 20 | 20 | 0 | 0.161 | no | 0 | full review (fewer items than the smallest sample that can pass) |

Labelling dropped 3 items automatically (a candidate contradicted the label). Review dropped 1 of 145 items. Reviews per 100 items: 93.8. Human queue: 0 items (0.0 per 100).

## Grader calibration

Behaviour verdicts agree with stored blind grades on 102/105 calibration answers. The blind grades are by a model, from single-filing runs.

## Item labels (from the fact index)

| capability | split and expected behaviour |
|---|---|
| corpus_annual | dev answer 11, test answer 13 |
| corpus_cross_compare | dev answer 12, test answer 12 |
| corpus_latest | dev answer 12, test answer 12 |
| corpus_missing | dev refuse 12, test refuse 12 |
| corpus_partial | dev partial 12, test partial 13 |
| corpus_restated | dev answer 1, test answer 2 |
| corpus_trend | dev answer 10, test answer 10 |
