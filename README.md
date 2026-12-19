# RAG-Eval

Course assignment 4.1: question answering over one PDF by semantic search (RAG), and an evaluation of it. The
document is NVIDIA's 10-Q for the quarter ended July 28, 2024, 80 pages long.

The repository holds two systems and an evaluation:

- **Baseline**: built to the assignment's specification. Parsed with unstructured, split into 300–500 tokens
  with tiktoken, embedded with text-embedding-3-small, stored in Chroma (cosine), the top 5 passages taken and
  those below a similarity of 0.5 dropped, and an LLM answering from what was retrieved.
- **Improved system**: table rows stay whole and carry their column headers, and every passage carries its place
  in the document. A small model picks, from the 20 most similar passages, the ones that state the answer, and
  the sections around them are read. The embedding and the passage size are unchanged.
- **Evaluation**: checks that need no questions, probes made by a program, written questions sampled by
  place in the document, and a small set in which each question is aimed at one known bottleneck.

On 80 test questions, the improved system retrieves the passage holding the answer for 79 and the baseline for
40; the improved system answers 78 fully correctly. The improved system was also run over three filings at
once (full report, "Three filings searched as one").

Where to read:

- [REPORT.md](REPORT.md): what was built, how well it works, what each change added, what still fails. Start here.
- [docs/full_report.md](docs/full_report.md): the full method, every result and the limits.
- [RESULTS.md](RESULTS.md): the record of experiments in order of time, 39 sections. The report rests on
  sections 22 to 39; sections 1 to 21 are an earlier evaluation, kept for the record.
- [Layout](#layout), at the end of this file: what each directory and module holds.

## Install

```powershell
python -m venv .venv
.venv/Scripts/Activate.ps1
pip install -e ".[dev]"               # installs the rag-eval command and pytest; dependencies are in pyproject.toml
python -m pytest tests                # offline tests, no key needed
$env:OPENROUTER_API_KEY = "<key>"     # the improved system's models are reached through OpenRouter
rag-eval build                        # embeds the passages: the index is not in the repository. A cent or less
```

`OPENAI_API_KEY` alone is enough for the baseline (`--preset baseline`) and not for the improved system, which answers
with a Claude model. Each system has an index of its own, so the baseline needs `rag-eval --preset baseline build`.

The improved system uses unstructured's high-resolution parse, which needs Poppler and Tesseract installed
separately, with `RAG_POPPLER_BIN` and `RAG_TESSERACT_DIR` pointing to them. The parse of the assignment's PDF
is already cached in `data/`, so the system runs without them. `requirements-lock.txt` lists the exact versions
on the machine used for development.

## Command line

Asking questions:

```powershell
rag-eval                                        # start a session: every line you type is a question
rag-eval ask What was Data Center revenue?      # one question; quotes are optional
rag-eval ask "first question" "second question" # several questions, each in quotes
rag-eval ask -f questions.txt                   # one question per line; lines starting with # are skipped
rag-eval ask --compare ...                      # the baseline and the improved system answer the same question
rag-eval ask --sources ...                      # also print the passages the answer cites
rag-eval ask --json ...                         # results as JSON, for scripts
```

Questions and actions are kept apart. After a bare `rag-eval`, every line is taken as a question exactly as
typed, and the index is loaded once. A line starting with `/` is an action: `/compare` and `/sources` switch the
comparison and the cited passages on and off, and there are `/info`, `/help` and `/quit`. On the command line,
unquoted words after the command are joined into one question. If a question contains characters the shell
interprets itself, such as `$`, `&`, `|`, `;` or brackets, quote it or type it inside a session.

To see what each step did with a question, open the page in the browser:

```powershell
rag-eval app                                    # http://127.0.0.1:8017, this computer only; Ctrl+C ends
```

It shows the 20 nearest passages, which of them were picked, read and cited, and the answer. For one of the 93 test
questions it also says where each piece of text the answer needs was found or lost: not in the index, ranked too low,
below the baseline's cutoff, not picked, or read. A question asked before costs nothing.

The same page over several documents searched together:

```powershell
rag-eval app --documents benchmarks/targeted/three_filings.json
```

The page also shows which documents were looked in. Every document must have been built first. For this file, besides
the `rag-eval build` above:

```powershell
rag-eval --pdf data/corpus/nvda-10k-fy24.pdf --data-dir data_other/10k --doc "NVIDIA's Form 10-K for fiscal year 2024" build
rag-eval --pdf data/corpus/nvda-10q-fy25-q3.pdf --data-dir data_other/10q_fy25q3 --doc "NVIDIA's Form 10-Q for the fiscal quarter ended October 27, 2024" build
```

A file of your own needs a `description` and a list of `documents`, in order of time, each with a `label` (letters,
digits and `_`), a `name`, the `dir` of its index and, for links to the pages, its `pdf`. Paths start from the
repository's folder, wherever the file is. `questions` to choose from are optional: an `id` and a `question` each, and
`anchors`, the texts the answer needs, if the page is to say where they were lost.

The line after each answer gives the pages it cites and how many passages were read.

Other commands:

```powershell
rag-eval info                                   # which document and system are in use, and whether the index is built
rag-eval build                                  # parse, split and index
rag-eval check                                  # checks that need no questions
rag-eval probes --answers 30                    # build the probes, score retrieval, and score answers for 30 of them
rag-eval probes --short                         # also build the short-question probes and score retrieval
rag-eval targeted                               # the questions aimed at each bottleneck, scored for this system
```

Another document:

```powershell
rag-eval --pdf report.pdf --doc "Acme Corp annual report for 2024" build
rag-eval --pdf report.pdf ask "How many employees does the company have?"
rag-eval --pdf report.pdf check
```

The index goes to `data_other/<file name>` by default; `--data-dir DIR` puts it elsewhere. `--doc` is needed
only for `build`: the description is written to `description.txt` in the data directory, and later commands
read it from there.

`--preset`, `--pdf`, `--data-dir` and `--doc` may come before or after the command. `--preset` chooses the
system: `improved` (the default) or `baseline`. The options only set the variables listed under "Environment
variables" for you, and a variable that is already set is not overridden. When the document is missing, the
index is not built or there is no API key, the command prints one line saying so and which command to run next;
`--debug` shows the full error. Every model call is cached in `data/llm_cache.sqlite`, so repeating a result
costs nothing. `python -m rag_eval` still has the commands used in the earlier experiments.

## Evaluation

These are Git Bash commands. They need the indexes, and most make paid calls unless the answer is already in the cache
on this computer. Commands that name `picked` run the improved system and need its settings:

```bash
export RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph RAG_PROMPT_SET=general RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5
```

Many write their results into `results/`, over the ones the report quotes; `git diff` shows what changed. The saved
answers of the models can be put in the cache with `python scripts/cache_export.py import`.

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
python scripts/question_overlap.py                 # results on test questions not found to repeat an earlier one; no API calls
python scripts/ten_questions.py                    # the assignment's ten questions, both systems' answers side by side
python -m rag_eval.targeted run picked _rerun      # 85 questions, each aimed at one bottleneck
python scripts/targeted_report.py _baseline _improved   # the table by bottleneck
python scripts/question_index.py                   # retrieval with and without questions indexed beside each passage
python scripts/query_forms.py                      # retrieval with a made-up answer (HyDE) or a reworded question; --max-usd allows new calls
python scripts/cost_speed.py report baseline improved whole_document   # measured cost and speed per question
python scripts/several_filings.py                  # three filings searched as one (add `answers` for picking and answers, `page-file` to write the file `rag-eval app --documents` opens)
```

How the written questions are sampled, written and reviewed is described at the top of `rag_eval/located.py`.
The briefs given to the writers and reviewers are in `benchmarks/located/`.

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

## Layout

The work has two parts. The current system and its evaluation are what the reports describe. An earlier
evaluation (RESULTS sections 1 to 21) is kept under directories named `earlier`; the report's conclusions do not
rest on it.

| Path | What it holds |
|---|---|
| `REPORT.md`, `docs/full_report.md`, `RESULTS.md` | The short report, the full one, and the record of experiments behind them |
| `rag_eval/` | The package: the two systems and the evaluation code (modules listed below) |
| `scripts/` | Scripts that run the current evaluation and print its tables |
| `scripts/earlier/` | Scripts of the earlier evaluation |
| `tests/` | Offline tests |
| `data/` | The assignment's PDF, what parsing and splitting produce, the index and the cache of model calls |
| `data/corpus/` | The seven filings used by the earlier multi-file experiments |
| `data_other/` | Indexes and probes of other documents (`--pdf`); two more filings, used for the no-answer probes and the three-filings runs |
| `benchmarks/located/` | Written questions sampled by place, the probes, the briefs for writers and reviewers, the protocol |
| `benchmarks/targeted/` | Questions aimed at each bottleneck; questions across two filings and trend questions |
| `benchmarks/earlier/` | The earlier question sets: `v1`, `v2`, `v3` (the 172 capability questions) and `heldout` |
| `results/located/` | Results for each question on the written questions and probes; the ten questions with both systems' answers |
| `results/targeted/` | Results by bottleneck, cost and speed, the three-filings runs |
| `results/earlier/` | Results of the earlier question sets (`v1`, `v2`, `v3`) and of the multi-file pipeline (`runs/`) |
| `pipelines/` | The configuration of the multi-file pipeline (`python -m rag_eval pipeline`) |

Modules in `rag_eval/`:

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
| `capability.py`, `progscore.py`, `metrics.py` | Running a system over a question file and grading its answers. Written for the earlier evaluation and still used by the current one |
| `bench.py`, `bench_v2.py`, `bench_v3.py`, `qcheck.py`, `facts.py`, `semantic.py`, `slots.py` | The earlier question sets and graders. The current code uses a few helpers from them |
| `earlier/` | The rest of the earlier evaluation: reviews, the held-out set and the multi-file pipeline. Nothing current uses it |
| `__main__.py` | `python -m rag_eval`, the commands of the earlier experiments |
