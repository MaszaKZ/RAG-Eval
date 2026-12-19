# Using rag-eval

## Asking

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

## The page that shows each step

```powershell
rag-eval app                                    # http://127.0.0.1:8017, this computer only; Ctrl+C ends
```

It shows the 20 nearest passages, which of them were picked, read and cited, and the answer. For one of the 93 test
questions it also says where each piece of text the answer needs was found or lost: not in the index, ranked too low,
below the baseline's cutoff, not picked, or read. A question asked before costs nothing.

## Several documents at once

The same page can search several documents together:

```powershell
rag-eval app --documents benchmarks/targeted/three_filings.json
```

The page also shows which documents were looked in. Every document must have been built first. For this file, besides
`rag-eval build` for the assignment's PDF:

```powershell
rag-eval --pdf data/corpus/nvda-10k-fy24.pdf --data-dir data_other/10k --doc "NVIDIA's Form 10-K for fiscal year 2024" build
rag-eval --pdf data/corpus/nvda-10q-fy25-q3.pdf --data-dir data_other/10q_fy25q3 --doc "NVIDIA's Form 10-Q for the fiscal quarter ended October 27, 2024" build
```

A file of your own needs a `description` and a list of `documents`, in order of time, each with a `label` (letters,
digits and `_`), a `name`, the `dir` of its index and, for links to the pages, its `pdf`. Paths start from the
repository's folder, wherever the file is. `questions` to choose from are optional: an `id` and a `question` each, and
`anchors`, the texts the answer needs, if the page is to say where they were lost.

## Other commands and other documents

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
system: `improved` (the default) or `baseline`. The options only set the
[environment variables](reproducing.md#environment-variables) for you, and a variable that is already set is not
overridden. When the document is missing, the index is not built or there is no API key, the command prints one line
saying so and which command to run next; `--debug` shows the full error. Every model call is cached in `data/llm_cache.sqlite`, so repeating a result
costs nothing. `python -m rag_eval` still has the commands used in the earlier experiments.
