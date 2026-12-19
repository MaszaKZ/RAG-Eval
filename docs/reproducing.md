# Reproducing the results

These are Git Bash commands. They need the indexes, and most make paid calls unless the answer is already in the cache
on this computer. Commands that name `picked` run the improved system and need its settings:

```bash
export RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph RAG_PROMPT_SET=general RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5
export RAG_PICK_MODEL=google/gemini-3.8-flash   # the picking model of the reported results; the default is claude-haiku-5.5
```

Many write their results into `results/`, over the ones the report quotes; `git diff` shows what changed. The saved
answers of the models can be put in the cache with `python scripts/cache_export.py import`.

The indexes are built with `python -m rag_eval ingest`, once with these settings and once without them for the baseline.

```bash
python scripts/checks.py unstructured layout       # checks that need no questions, the parses side by side
python -m rag_eval.probes auto                     # build probes from the PDF (table cells, blanked figures)
python -m rag_eval.probes auto-retrieve picked     # probes: retrieval, scored by program
python -m rag_eval.probes auto-answers picked      # probes: answers, graded on giving the figure exactly
python -m rag_eval.probes short                    # short questions of at most 15 words, from the blanked figures
python -m rag_eval.probes short-retrieve picked    # short questions: retrieval, scored by program
python -m rag_eval.probes typos                    # misspelled short questions, made from the short questions
python -m rag_eval.probes typo-retrieve picked     # retrieval, scored by program
python -m rag_eval.probes absent                   # questions the document cannot answer, from other filings' table probes
python -m rag_eval.probes absent-answers picked _improved   # answers: does it say the document does not state it
python -m rag_eval.probes absence-claims _improved # which of those answers speak for the whole document (read by a model)
python -m rag_eval.probes premise                  # statements with a changed figure, from the blanked figures
python -m rag_eval.probes premise-answers picked _improved  # answers: does it give the figure the document prints
bash scripts/located_retrieval.sh test2            # written test questions: retrieval for every system, scored by program
python scripts/located_retrieval_report.py test2
python scripts/retrieval_metrics.py test2           # recall@k and MRR for each version, and where the misses are; no API calls
python scripts/precision.py                          # how many of the passages read hold something the answer needs; no API calls
python scripts/unseen_report.py                    # the test on the unseen filing (RESULTS section 40), from saved rows; no API calls
python scripts/question_overlap.py                 # results on test questions not found to repeat an earlier one; no API calls
python scripts/ten_questions.py                    # the assignment's ten questions, both systems' answers side by side
python -m rag_eval.targeted run picked _rerun      # 85 questions, each aimed at one bottleneck
python scripts/targeted_report.py _baseline _improved   # the table by bottleneck
python scripts/question_index.py                   # retrieval with and without questions indexed beside each passage
python scripts/query_forms.py                      # retrieval with a made-up answer (HyDE) or a reworded question; --max-usd allows new calls
python scripts/cost_speed.py report baseline improved whole_document   # measured cost and speed per question
python scripts/several_filings.py                  # three filings searched as one (add `answers` for picking and answers, `page-file` to write the file `rag-eval app --documents` opens)
python -m rag_eval.targeted run split _split_multi general multi   # split a message into its requests, on the two-request questions
RAG_QUESTIONS=1 python -c "from rag_eval import ingest; ingest.index_questions()"   # index questions beside each passage (189 model calls)
RAG_NO_CACHE=1 python scripts/cost_speed.py picked improved   # measure cost and speed: every call is really made
RAG_PICK_MODEL=anthropic/claude-haiku-5.5 python -m rag_eval.located retrieve test2 picked 5 _picked_haiku   # a cheaper picking model
```

How the written questions are sampled, written and reviewed is described at the top of `rag_eval/located.py`.
The briefs given to the writers and reviewers are in `benchmarks/located/`.

The questions in `benchmarks/targeted/` are rebuilt with `python -m rag_eval.targeted build`, the writing and checking
steps described in the brief files it writes, then `tocheck` and `assemble`. The first two rounds of written questions
were run with `scripts/located_runs.sh` and `scripts/located_answers.sh`, and `scripts/located_report.py` prints their
table.

The unseen filing was tested with these commands. The places are drawn once: the command refuses to draw them again.

```bash
export RAG_PDF=data/corpus/nvda-10q-fy25-q1.pdf RAG_DATA_DIR=data_other/10q_fy25q1
export RAG_DOC_DESCRIPTION="NVIDIA's Form 10-Q for the fiscal quarter ended April 28, 2024"
python -m rag_eval ingest                          # once for the baseline, and once with the improved system's settings
python -m rag_eval.located unseen 41 data/source.pdf data/corpus/nvda-10k-fy24.pdf data/corpus/nvda-10q-fy25-q3.pdf
python -m rag_eval.located tocheck                 # after the writers; then the checkers, then:
python -m rag_eval.located assemble
export RAG_ITEMS=$RAG_DATA_DIR/located/items.jsonl RAG_RUN_DIR=$RAG_DATA_DIR/located/results RAG_GRADER=cascade RAG_RECALL_MODEL=0
python -c "from rag_eval import capability as c; c.run(retrievers=('dense',), tag='_unseen_baseline')"
python -c "from rag_eval import capability as c; c.run(retrievers=('picked',), system='general', tag='_unseen_improved')"   # with the improved system's settings
```

The `layout` parse is cached in `data/unstructured_tables_elements.json`; parsing again needs Poppler and Tesseract.

## Environment variables

| Variable | What it does | Default |
|---|---|---|
| `RAG_PARSER` | The parse: `unstructured` (baseline) or `layout` (improved system) | `unstructured` |
| `RAG_CONTEXT` | `1`: put a context line on every passage and build the two indexes | off |
| `RAG_UNITS` | `paragraph`: each paragraph in a passage, and each table's rows, gets a vector of its own, and the passage is found by the highest score among them (`part`: cut only at headings) | off |
| `RAG_QUESTIONS` | `1`: also index questions a small model writes for each passage, and find a passage through them. Tested and not adopted (RESULTS section 29) | off |
| `RAG_QUERY_FORM` | `hyde`: search with the question and a made-up answer together; `rewrite`: search with the question reworded. Tested and not adopted (RESULTS section 37) | off |
| `RAG_PROMPT_SET` | The answer prompt: `general` is the version with a single principle | `tuned` |
| `RAG_TRANSLATE` | `1`: translate a question written in a script the document does not use | off |
| `RAG_CHAT_MODEL`, `RAG_EMBED_MODEL` | The answer model and the embedding model | `gpt-4.1-mini`, `text-embedding-3-small` |
| `RAG_PICK_MODEL` | The model that picks among the top 20 passages in the improved system. The reported results used `google/gemini-3.8-flash`; the default was changed afterwards (RESULTS section 33) | `anthropic/claude-haiku-5.5` |
| `RAG_PICK_DEPTH` | How many of the most similar passages the picking step is shown | `20` |
| `RAG_THRESHOLD` | The baseline's fixed similarity cutoff | `0.5` |
| `RAG_RUN_TAG` | A name for the run; every call really made is recorded under it in `data/usage.jsonl` with its tokens, charge and seconds | none |
| `RAG_PDF`, `RAG_DATA_DIR` | Run on another document, with its files in another directory | `data/source.pdf`, `data` |

## Modules

| Module | What it does |
|---|---|
| `config.py`, `llm.py` | Paths and settings; model calls behind a cache |
| `ingest.py` | Parsing, column headers, context lines, splitting, search units, building the index |
| `retrieve.py`, `sections.py` | Retrieval, the two indexes, the relative cutoff, picking, reading by section, several filings |
| `answer.py` | Answering |
| `cli.py` | The `rag-eval` command |
| `app.py`, `app.html` | The page that shows what each step did with a question |
| `checks.py` | Checks that need no questions |
| `probes.py` | Probes made by a program, and grading by figure |
| `located.py` | Written questions: sampling, assembly, scoring by program |
| `targeted.py` | Questions aimed at each bottleneck: sampling, briefs for the writers, checks, scoring |
| `capability.py`, `progscore.py`, `metrics.py` | Running a system over a question file and grading its answers |
| `helpers.py`, `errors.py` | Small functions used in several places; the error that is printed as one line |
| `earlier/` | The earlier evaluation: its question sets, graders, reviews and the multi-file pipeline. Nothing current uses it |
| `__main__.py` | `python -m rag_eval`: `ingest`, `ask`, and the commands of the earlier experiments |
