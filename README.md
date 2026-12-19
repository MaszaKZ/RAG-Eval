# RAG-Eval

Question answering over one PDF by semantic search (RAG), and an evaluation of it. The document is NVIDIA's 10-Q for the
quarter ended July 28, 2024, 80 pages long. Course assignment 4.1.

| Answer fully correct | Baseline | Improved |
|---|---|---|
| A filing the system had never seen, 81 questions | 41 | 81 |
| The assignment's filing, 80 questions | 33 | 78 |

- **Baseline**, as the assignment specifies it: parsed with unstructured, split into 300 to 500 tokens, embedded with
  text-embedding-3-small, stored in Chroma, the top 5 passages with a similarity of at least 0.5 read.
- **Improved system**: table rows stay whole and keep their column headers, every passage says where in the document it
  is from, and a small model picks from the 20 nearest passages the ones that state the answer. The embedding and the
  passage size are unchanged.

## Where to read

1. [REPORT.md](REPORT.md): what was built, how well it works, what each change added, what still fails. Start here.
2. [docs/full_report.md](docs/full_report.md): the full method, every result and the limits.
3. [RESULTS.md](RESULTS.md): the experiments behind them, in order of time. [The earlier ones](docs/results_earlier.md)
   are kept for the record.

## Install

```powershell
python -m venv .venv
.venv/Scripts/Activate.ps1
pip install -e ".[dev]"               # the rag-eval command and pytest
python -m pytest tests                # offline, no key needed
$env:OPENROUTER_API_KEY = "<key>"
rag-eval build                        # embeds the passages: the index is not in the repository. A cent or less
```

`OPENAI_API_KEY` alone is enough for the baseline (`--preset baseline`) and not for the improved system, which answers
with a Claude model. Each system has an index of its own: `rag-eval --preset baseline build`.

The parse of the assignment's PDF is in `data/`. Parsing another document needs Poppler and Tesseract, installed
separately, with `RAG_POPPLER_BIN` and `RAG_TESSERACT_DIR` pointing to them. `requirements-lock.txt` lists the exact
versions used for development.

## Use

```powershell
rag-eval                                        # a session: every line you type is a question
rag-eval ask What was Data Center revenue?      # one question
rag-eval ask --compare "..."                    # the baseline and the improved system side by side
rag-eval app                                    # a page in the browser: what was found, picked, read and cited
```

[docs/usage.md](docs/usage.md) has the rest: the page, several documents at once, another PDF.
[docs/reproducing.md](docs/reproducing.md) has the command behind every table, the settings and what each module does.
Every model call is cached, so repeating one costs nothing.

## Where things are

| Path | What it holds |
|---|---|
| `rag_eval/` | The two systems, the command, the page and the evaluation |
| `scripts/` | Scripts that run the evaluation and print its tables |
| `tests/` | Offline tests |
| `benchmarks/` | Questions: `located/` (written questions sampled by place, and probes made by a program), `targeted/` (aimed at one weakness each) |
| `results/` | Results for each question, in folders of the same names |
| `data/` | The assignment's PDF, its parses and passages, and `corpus/`, seven filings |
| `data_other/` | Passages and questions of three other filings; `10q_fy25q1/` is the unseen test |
| `pipelines/` | Configuration of the earlier multi-file pipeline |

Folders named `earlier` hold a first evaluation from before the questions were sampled by place. The reports do not rest
on it.
