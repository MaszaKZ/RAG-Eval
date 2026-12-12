# Pipeline run: corpus_v1

Seven NVIDIA filings (10-Qs for Q1-Q3 fiscal 2024 and 2025, 10-K fiscal 2024). Structured questions labelled from the fact index, reviewed by a fourth model family, split into dev and test. Three RAG systems: the assignment's baseline, the best configuration with the prompts tuned on the single-filing benchmark, and the same with the general prompts.

Items: 11 dev, 15 test (0 of the test items were written independently of this project's generator).

## How far these numbers can be trusted

- The test set has not been run. Everything below is a dev score: the systems' prompts and settings may have been changed while looking at these items.
- No independently written questions. Dev and test items come from the same generator and share its question patterns (a metric, a scope, a period), which the answer prompts were also written around. A held-out score here shows the system is not fitted to particular items; it does not show it handles questions of other kinds. Add questions with `external_items` in the config (see pipelines/external_items.example.jsonl).
- Model families: item writer: openai; fact index and grader: google; reviewer: x-ai; answerer of 'baseline': openai; answerer of 'best': anthropic; answerer of 'best_general': anthropic. The reviewer shares a family with no other part.
- Reviews and grades are by models. No item or grade here was checked by a person unless it is in the human queue and someone worked through it.

## Test results

Run once the systems were final (`--stages test`).

Not run.

## Dev results

The items the systems were developed against. Expect these to be higher than test.

Fully correct on the required key points, with a 95% bootstrap interval:

| capability | n | baseline | best | best_general |
|---|---|---|---|---|
| ALL | 11 | 0.45 [0.18, 0.73] | 0.73 [0.45, 1.00] | 0.73 [0.45, 1.00] |
| corpus_annual | 3 | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] |
| corpus_cross_compare | 2 | 0.50 [0.00, 1.00] | 0.50 [0.00, 1.00] | 0.50 [0.00, 1.00] |
| corpus_missing | 2 | 0.00 [0.00, 0.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] |
| corpus_partial | 2 | 0.00 [0.00, 0.00] | 0.50 [0.00, 1.00] | 0.50 [0.00, 1.00] |
| corpus_trend | 2 | 0.50 [0.00, 1.00] | 0.50 [0.00, 1.00] | 0.50 [0.00, 1.00] |

The same on all key points (the stricter rule): `baseline` 0.45, `best` 0.73, `best_general` 0.73.

Paired against `baseline`:

- `best`, required points: 0.45 -> 0.73, P(not better) = 0.03
- `best`, all points: 0.45 -> 0.73, P(not better) = 0.03
- `best_general`, required points: 0.45 -> 0.73, P(not better) = 0.03
- `best_general`, all points: 0.45 -> 0.73, P(not better) = 0.03

## Item review (acceptance test per type)

| capability | items | reviewed first | errors | error upper 95% | accepted | then reviewed | how |
|---|---|---|---|---|---|---|---|
| corpus_annual | 6 | 6 | 0 | 0.39 | no | 0 | full review (fewer items than the smallest sample that can pass) |
| corpus_cross_compare | 8 | 8 | 3 | 0.694 | no | 0 | full review (fewer items than the smallest sample that can pass) |
| corpus_missing | 4 | 4 | 0 | 0.49 | no | 0 | full review (fewer items than the smallest sample that can pass) |
| corpus_partial | 6 | 6 | 1 | 0.564 | no | 0 | full review (fewer items than the smallest sample that can pass) |
| corpus_restated | 4 | 4 | 3 | 0.954 | no | 0 | full review (fewer items than the smallest sample that can pass) |
| corpus_trend | 8 | 8 | 3 | 0.694 | no | 0 | full review (fewer items than the smallest sample that can pass) |

Labelling dropped 16 items automatically (a candidate contradicted the label). Review dropped 10 of 36 items. Reviews per 100 items: 100.0. Human queue: 0 items (0.0 per 100).

## Grader calibration

Behaviour verdicts agree with stored blind grades on 102/105 calibration answers. The blind grades are by a model, from single-filing runs.

## Item labels (from the fact index)

| capability | split and expected behaviour |
|---|---|
| corpus_annual | dev answer 3, test answer 3 |
| corpus_cross_compare | dev answer 2, test answer 3 |
| corpus_missing | dev refuse 2, test refuse 2 |
| corpus_partial | dev partial 2, test partial 3 |
| corpus_restated | test answer 1 |
| corpus_trend | dev answer 2, test answer 3 |
