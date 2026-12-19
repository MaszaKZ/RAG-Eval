# Question answering over a PDF: short report

**Task.** Answer questions about NVIDIA's 10-Q for the quarter ended July 28, 2024 (80 pages) by semantic search,
and measure how well it works. Course assignment 4.1. Most of the evaluation is on this one filing; a smaller test
searches three filings together.

**Result.** On 80 test questions whose answer is in one place, the number answered fully correctly went
from 33 (baseline) to 78 (improved system). Nearly all of the gain comes from retrieval, not from the answer model.

| 80 test questions | Baseline | Improved |
|---|---|---|
| Everything the answer needs was retrieved | 40 | 79 |
| Answer fully correct | 33 | 78 |
| Answer contradicts the document | 40 | 0 |
| Cost per 1,000 questions | $0.89 | $9.31 |
| Median time per question | 2.4 s | 6.8 s |

The improved column was measured with the picking model used at the time, and cost and time on 12 questions. The
default is now a cheaper picking model. With it, 78 of 80 are retrieved and 78 of 80 are answered fully correctly. Its
cost is estimated at about $2.50 per 1,000 questions, not measured.

## How it works

```
PDF -> parse -> split into 300-500 tokens -> embed -> 20 most similar passages -> small model picks -> answer
```

The baseline follows the assignment: default parse, 300–500 token passages, top 5 by similarity, cutoff 0.5. The
improved system keeps the same embedding model and passage size, and changes four things:

1. **Tables stay whole.** Each row keeps its label, its figures and its column headers.
2. **Each passage says where it is from.** A line with the document and section headings goes in front of it.
3. **Each paragraph can be found on its own**, so one sentence is not lost in a long passage.
4. **A small model picks.** It reads the 20 most similar passages and keeps the ones that state the answer.

## What each change added

Recall@k is the share of the facts an answer needs that are in the k most similar passages. MRR is higher when the
complete answer is found nearer the top. All rows are similarity only, before the picking step, on the 80 questions.

| System | Recall@5 | Recall@10 | Recall@20 | MRR |
|---|---|---|---|---|
| Baseline | 60.7% | 71.4% | 85.6% | 0.35 |
| + tables kept whole | 55.0% | 67.6% | 84.6% | 0.35 |
| + a line saying where the passage is from, and a second index | 84.3% | 94.3% | 99.6% | 0.58 |
| + a vector for each paragraph | 84.3% | 94.3% | 99.6% | 0.59 |

With picking on top, the passages really read hold 99.6% of the facts, in about 6 passages a question instead of 20
(about 9 with the default picking model).

Recall comes first here because a missing passage cannot be made up for, while a passage too many mostly costs tokens.
Precision is the share of the passages read that hold something the answer needs, averaged over the questions: 21% for
the baseline, 40% for the improved system (31% with the default picking model). Over all the passages together it is
21%, 30% and 23%, as questions with long sections count more there. Most of the rest are read because they are in the
same section as a picked passage.

- **The location line is the largest gain.** Many passages never name the plan or note they belong to. Each passage is
  indexed with and without the line, and the two changes were not measured apart here.
- **Whole tables and paragraph vectors do not help on these 80 questions.** They were kept for other reasons. Whole
  tables: 225 of the PDF's 235 table rows survive parsing, against 57. Paragraph vectors: they fixed short, hand-typed
  questions, which this test set does not contain.
- **Indexing generated questions was tried and not adopted.** A model wrote 919 questions for the 189 passages. Recall@5
  rose from 84.3% to 89.2%, but Recall@20, which is what the picking step reads, went from 99.6% to 99.3%. On
  questions that need several places it fell from 92.3% to 87.5%. For a system without a picking step it may be worth
  having.
- **HyDE was tried and not adopted.** A small model writes a made-up answer, and the search uses it together with the
  question. Questions with everything in the top 5 went from 63 to 72 of 80, but in the top 20 they stayed at 79, so the
  picking step gains nothing.
- **Rewording the question first did not help:** 64 of 80 in the top 5, and 77 in the top 20 against 79.

## Harder kinds of question

A second set has about eight questions for each known weakness of this kind of system. Answered right:

| Kind of question | Baseline | Improved |
|---|---|---|
| A short question against a long passage | 7 of 8 | 8 of 8 |
| Asked in other words than the document's | 4 of 8 | 8 of 8 |
| Typing mistakes | 4 of 8 | 8 of 8 |
| The passage does not say what it belongs to | 4 of 8 | 8 of 8 |
| A look-alike table for another period | 0 of 8 | 8 of 8 |
| The answer spread over several places | 0 of 8 | 6 of 8 |
| Two unrelated requests in one message | 1 of 7 | 5 of 7 |
| Something the document cannot know | 3 of 8 | 7 of 8 |
| An instruction planted in the question | 6 of 8 | 8 of 8 |
| The question states a wrong figure | 7 of 8 | 8 of 8 |
| **All** | **36 of 79** | **74 of 79** |

For questions of two to four keywords only retrieval is scored: 3 of 6 for the baseline, 6 of 6 for the improved system.
With eight questions a row, only differences of about half a row mean anything.

- **In two rows, right means declining to answer:** "a look-alike table for another period" and "something the document
  cannot know".
- **The look-alike gain comes from the answer model, not from retrieval.** Given the baseline's passages, the improved
  system's model also declines all 8; given the improved passages, the baseline's model declines none.
- **This is not a held-out test.** The questions come from sets both systems had already been scored on. It shows where
  each is weak. Picking was done by gemini-3.8-flash here, as in the main result, and by the default, claude-haiku-5.5,
  in the next part.

**Several filings at once.** Three filings were searched together, with a first step that chooses which to look in. 49 of
50 questions were answered right, 6 of them needing a figure from each of two filings. On 8 questions about a trend,
30 of the 31 figures were given. This is not an independent test either: the trend questions were used to fix this mode,
and the other 50 were run under all three modes compared, with 48, 48 and 49 right. 20 of the 50 are table look-ups
written by a program.

## Why retrieval still misses

Before picking, 17 of the 80 questions do not have everything they need in the top 5:

| Cause | Questions |
|---|---|
| The fact is not in the index (lost in parsing) | 0 |
| The facts are spread over more than one passage | 4 |
| One passage has everything but ranks below 5th | 13 |

The main cause is ranking. For 12 of the 13, exactly one passage in the document holds everything the answer needs, and
other passages on the same subject rank above it: similarity measures the subject, not whether the answer is stated.
The picking step recovers 16 of the 17. The one still missed (`q369`) has a needed fact at rank 29, outside the 20
passages the picker sees. The default picking model recovers 15: it also leaves out the passage for `q307`.

Still weak:

- **Answers spread over several places:** 10 of 13 fully correct on the test questions.
- **Two unrelated requests in one message:** 5 of 7 right. Splitting the message first gave 7 of 7, but it was built
  after seeing these seven fail and is not in the default system.

## How far to trust the numbers

- **Where the correct answers come from.** Each question starts from a place in the PDF, and a program confirms that the
  facts it needs are printed on that page. Retrieval is scored by program. Answers are graded by a model; for the 61
  answers that are figures, a separate program check agreed every time.
- **Models wrote the test questions, and no person graded the answers.** 30 more questions were typed by hand.
- **At least 44 of the 80 test questions closely repeat an earlier question the system was tuned on.** Both sets were
  drawn from the same 80 pages. On the 36 that an automatic check does not flag, 34 are right against the baseline's
  19. A few of those are still repeats in other words. Only 15 are clearly new: 14 right against 10
  (`python scripts/question_overlap.py`).
- **The test questions have been used more than once**, and with 80 of them the interval is about 6 to 10 points
  either way.
- **The two systems use different answer models.** With the models swapped, changing retrieval adds 42 correct answers
  and changing the model adds 3.
- **Giving the model the whole document was more accurate than earlier versions of this system.** It has not been
  compared with the current one on the same questions. On this filing, retrieval saves cost (6.9 times less per
  question), not time.

## More

- See it work: `rag-eval app` opens a page that shows, for any question, what was found, picked, read and cited, and for a
  test question which step lost the answer. With `--documents benchmarks/targeted/three_filings.json` it searches the
  three filings together.
- Run it: [README.md](README.md). The metric tables: `python scripts/retrieval_metrics.py`, and precision:
  `python scripts/precision.py` (no API calls; they need the indexes, which are not in the repository).
- [docs/full_report.md](docs/full_report.md): the full method, the questions by weakness, three filings searched as one,
  and all limits.
- [RESULTS.md](RESULTS.md): the experiments behind it, in order of time.
