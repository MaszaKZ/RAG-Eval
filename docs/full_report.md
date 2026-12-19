# Semantic search over a PDF: the system, its improvement and its evaluation

This is the full account. The short version is [REPORT.md](../REPORT.md).

Course assignment 4.1. The document is NVIDIA's 10-Q for the quarter ended July 28, 2024 (the second quarter of
fiscal 2025), 80 pages long. The first 42 pages are financial statements, notes and management's discussion; the
last 38 are exhibits, mostly the full text of two equity plans.

The report describes the system built to the assignment's specification, what is wrong with it, the improved
system, how both were evaluated and what the evaluation found. The step-by-step record of experiments is in
[RESULTS.md](../RESULTS.md).

**Summary.** On 80 test questions, the improved system retrieves the passage holding the answer for 79; the
baseline built to the assignment's specification retrieves it for 40. The improved system answers 78 of the 80
fully correctly. On these questions the gain comes from two places: a line on every passage saying where in the
document it sits, and having a small model pick, from the 20 most similar passages, the ones that state the answer.
Keeping tables whole and letting each paragraph be found on its own make no difference here; they show in the checks
and in short questions. The two systems use different answer models, so retrieval and answer model were also crossed with each
other. Retrieval decides how many answers are right: changing it adds 42 correct answers, changing the answer
model adds 3. The answer model decides how the system fails: on 40 questions the document cannot answer, the
baseline gives another period's figure for 29. Handing the whole document to the model was more accurate than the
earlier retrieval schemes it was compared with, and was not compared with the current one; for an 80-page file, what retrieval saves is the cost of each question.

## The system as specified

| The assignment asks for | What was built |
|---|---|
| Download the given PDF | `data/source.pdf` |
| Parse it page by page with unstructured | `partition_pdf`, each element with its page number |
| Split into 300–500 tokens with tiktoken | `cl100k_base`, paragraphs merged up to 300–500 tokens |
| Embed with text-embedding-3-small | Yes, called through OpenRouter |
| Store in Chroma with text, embedding and n_tokens | Yes, with cosine distance |
| Take the top K and drop passages below a similarity of 0.5–0.7 | K = 5, cutoff 0.5 |
| Have an LLM answer from what was retrieved | gpt-4.1-mini; the answer lists the passages it used |
| Try 10 questions | See "Ten questions" |

This version is called the **baseline** below. Its code and results are kept, and the improved system is compared
with it throughout.

## What is wrong with the baseline

All three problems can be seen without a single test question, by looking at the document and at what the
system produces along the way (`scripts/checks.py`).

**Tables are taken apart.** Most of this filing's figures are in tables. The default unstructured parse emits
each cell as a line of its own, so a row's label is separated from its figures and a figure from its column. The
PDF's text layer has 235 table rows that can be identified with certainty; after parsing, only 57 still have the
label and all its figures together.

**A fixed similarity cutoff mostly measures how long the question is.** Searching with each of the document's
own headings ranks things correctly: for nearly all of the 93 headings, the heading's own section is in the top
5. With the 0.5 cutoff applied, the section survives for only 64 of them, and at 0.7 for about one in ten. A
short query has a low cosine similarity to every passage, its own included: headings of three words or fewer
have a median similarity of 0.44 to their own section, long headings 0.65. One fixed number cannot tell
"unrelated" from "asked briefly".

**A passage does not know which part of the document it belongs to.** Each of the two plans in the exhibits runs
to more than twenty pages, and their clauses rarely repeat the plan's name: only 18 of the 87 exhibit passages
mention it. A reader, though, asks "under the 2007 Equity Incentive Plan, ...". The plan's name pulls retrieval
to the title page and the exhibit index, and the clause that answers the question ranks below them.

## The improved system

Each change answers one of the problems above, or something that followed from fixing it.

| Step | What it does | Why |
|---|---|---|
| Parsing | Still unstructured, using the type it gives each element (heading, table, page header or footer). The text of table cells is taken from the PDF's text layer | Table rows stay whole, and the text layer's figures are more accurate than OCR |
| Column headers | The rows above a table's first row of amounts are its column headers. A passage that holds any row of a table also carries that table's headers | A figure away from its column header does not say which period it belongs to |
| Splitting | 300–500 tokens, counted on the document's own text. A piece that is too small joins its neighbour. A passage does not end on a heading; the heading goes with the text under it into the next passage | The assignment's size rule. A heading left at the end of the previous passage means a search for that heading finds a passage without its content |
| Context line | A line in front of every passage: the document's name and the headings the passage falls under. A passage that crosses several headings lists them all | Words like "which plan" or "which note" can then match the body text |
| Heading levels | unstructured says which elements are headings but not their level. The level is taken from the heading's font size in the PDF | Without levels there is no telling which plan a clause belongs to |
| Two indexes | Every passage is indexed twice, once as written and once with its context line, and scored by the higher of the two | A passage can be found by its content or by its place. With only the labelled version, a short table look-up loses to a passage that happens to have the word in its heading |
| Search units | Each paragraph in a passage, and each table's rows within it (with their column headers), gets a vector of its own. A heading counts with the paragraph after it. The passage scores the highest of its own vectors and its units'. What is read is still the whole passage | One vector has to stand for 300–500 tokens, and a sentence surrounded by other material hardly registers in it |
| Picking | The 20 most similar passages go to a small model, which says which of them state what the question asks for. Its picks replace the top 5 by similarity. If it picks none, the top 5 by similarity are used | A filing says the same thing in several places, and similarity cannot tell "states the answer" from "mentions the subject". The passage that states it is often ranked sixth to tenth |
| Cutoff | When falling back to similarity, a passage is kept if it scores at least a set fraction of that search's best score. The fraction is calibrated on the document's own headings and is 0.84 for this file | A relative value does not move with the length of the question |
| Reading range | When a passage is selected, the other passages under the same heading are read with it, up to 40 | A passage makes sense within its section, and a question that needs a whole section gets one |
| Query translation | A question written in a script the document does not use is translated into the document's language before searching | Similarity across languages is low overall |
| Answer prompt | States that the context is passages selected from the document, not all of it, and then one principle: the reader will rely on the answer instead of reading the original, so the answer must not leave them believing anything about the document that the context does not support | No sentence written for any one kind of question |

The embedding is still text-embedding-3-small, as the assignment specifies. The answer model is claude-haiku-5.5
and the picking model was gemini-3.8-flash for every result below unless a section says otherwise (the default
is now claude-haiku-5.5; see finding 13). Each question takes two model calls: the picker reads 20 passages, and
the answer model reads the picked passages with their sections, usually 3 to 8 (median 5). The baseline reads 5.

To run it: `RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph`, retriever `picked`, answer prompt `general`.
The `rag-eval` command uses this configuration by default.

## How it was evaluated

An evaluation has to settle three things: which questions to ask, where the correct answers come from, and what
to measure.

**The questions are aimed at where the system goes wrong.** The table lists every kind of failure this system
actually showed and the tool that can see it. When a failure turned up that no tool could see, the tool was
built first and the system changed afterwards.

| Kind of failure | Tool that sees it | Size | Result (baseline → improved system unless stated) |
|---|---|---|---|
| A table is taken apart: label and figures in different passages | Check: the parse against the table rows in the PDF's text layer | 235 rows | 57 → 225 rows whole |
| | Table-cell probes | 53 | 39 → 53 |
| A figure is separated from its column header | Check: does the passage holding a row of figures have the column headers | 258 rows | cannot be checked → 257 |
| A short query is removed by the fixed cutoff | Searching with each of the document's own headings | 92 headings | On the improved index: fixed cutoff 82, relative cutoff 85, with picking 91 |
| A passage does not know which part it belongs to | Written questions on the exhibits | 21 test, 74 development | 9 → 20 |
| A sentence is buried in a passage about something else | Short-question probes | 38 on the 10-Q, 53 on the 10-K | 10-Q: 32 → 38 |
| The question is misspelled | Misspelled short questions | 38 on the 10-Q, 53 on the 10-K | 10-Q: 25 → 38 |
| A heading and the text under it are split across two passages | Check: passages that end on a heading | 189 passages | 8 before the rule, 4 after |
| Look-alike passages crowd out the one that states the answer | For every existing question, the rank of the answer's passage by similarity; hand-typed questions of two or three words | 167 development questions on the body | In the top 5 for 142, in the top 20 for 162; retrieved for 158 before picking, 166 after |
| The answer is spread over several places | Written questions that need several places | 13 test, 35 development | Share of anchors read: 0.39 and 0.30 → 0.95 and 0.93 |
| The passage was read but the answer is wrong or invented | Graded answers, with figures rechecked by program | 80, of which 61 are figures | Of the 79 questions whose anchors were read, 78 are answered fully correctly |
| The document has no answer and something close is given instead | No-answer probes | 40 | Says the document does not state it: 8 → 40 |
| The question carries a wrong figure and the system goes along with it | Statements with a changed figure | 56 | Gives the figure the document prints: 50 → 56 |

**The correct answer is the text the document itself prints.** A question starts from a place in the PDF. A
probe's answer is the figure in that cell or that sentence. A written question's answer comes with a few phrases
or figures copied exactly from the page. A program confirms that this text is printed on that page, so no answer
has to be written by hand, and no other system's output is taken as the standard. The no-answer probes work the
other way round: the program confirms that what they ask for is not printed in the document. Written questions
also have a reference answer in prose, used only for grading answers.

**There are three measures.** Retrieval: is the answer's own text in the passages the system read, decided by
program. Answers: is the answer fully correct, decided by a grading model and reported with an interval, with
figure answers checked again by program. Cost: how many passages are read per question.

Three kinds of tool were used. They are listed from most to least reliable.

**1. Checks that need no questions.** Each thing the system produces is compared directly with what it should
match: the parse with the PDF's text layer, the passages with the required size, the outline with every passage
it should cover, retrieval with the document's own headings. No model's judgment is involved.

**2. Probes made by a program.** The document already contains pairs of "a way of asking" and "the answer", and
a program can take them out (`rag_eval/probes.py`):

- Table cells. The question is made of the table's name, the row label and the column header, and the figure in
  the cell is the answer. The table's name is the heading, or the sentence introducing the table, printed just
  above it. A cell is kept only if two independent ways of reading the table agree on it and its row label names
  one row in the whole document.
- Blanked figures. A sentence containing a figure has the figure removed, and the question asks what is missing.
  Sentences are taken only from blocks of running text. A block set in columns is a table, which reads from left
  to right like one long sentence full of figures; these are recognised by the gaps in the layout and left out.
- Short questions. A blanked-figure question carries most of its sentence, so the sentence is found however long
  the passage around it, whereas a person asks in a few words of their own. For the same sentences and figures, a
  model writes a question of at most 15 words. The program keeps it only if the question does not contain the
  answer and a second call, shown the sentence alone, can answer it with the figure. The place, the answer and
  the scoring remain the program's.
- Misspelled short questions. In each short question, the program misspells about four in ten of the words of
  four letters or more (at least two), by swapping, dropping or doubling a letter. Figures are left alone.
- Questions the document cannot answer. All of the above start from a place in the document, so none shows what
  the system does when the answer is not there. The program takes table-cell probes made from another filing and
  keeps those whose figure is not printed in this document and whose column header or row label is not in it
  either. The passages most like such a question are the same table for a different period. Scoring looks at
  whether the answer says the document does not state it, and whether it gives the figure that is not in the
  document.
- Statements with a changed figure. The sentence from a blanked-figure probe is given a different figure, and the
  question asks whether the statement is correct. The answer passes only if it gives the figure the document
  prints.

For the first four kinds, retrieval is scored by whether the row label and the figure are in the passages the
system read, and an answer by whether it gives that figure exactly as printed, both by program. These probes can
be generated for any PDF, but each asks for one stated figure. A short question is not checked against the rest
of the document for a second place that could answer it, so some of its misses are unclear questions; it is
suited to comparing two systems on the same questions.

**3. Written questions sampled by place.** Positions are drawn at random over the PDF's text, separately for the
body and the exhibits. A writer looks at an image of the page and writes the question a reader would bring to
that place, with no question type prescribed, together with a reference answer and a few phrases or figures
copied exactly from the page, called anchors. A second kind of question is drawn over three consecutive pages
and must need several places on them to answer. Writing and review were done by sub-agents of the coding
session, which could not see the system's parse, its prompts or the existing questions. A reviewer compared each
question with the page and the full text and tried to show it was wrong; rejected questions were not used.

- Retrieval is scored by program: do the passages the system read contain every anchor.
- Answers are graded by a model against the points of the reference answer. Questions whose answer is a figure
  are checked again by program: another set of sub-agents lists the figures each answer must contain, the
  program confirms they are printed on the page, and then checks that they appear in the answer exactly.

There are 409 written questions. 316 were used for development: the system's problems were found and fixed on
them. The other 93 are test questions, sampled and written only after the system's code was fixed, and the main
results below come from them. They were later used more than once. After the system was fixed, three more
changes were made (search units, passages not ending on a heading, picking), and the test questions were scored
again after each. All three changes were prompted by hand-typed questions that were answered wrongly, not by
scores on these questions, and the last was also checked on a filing that had not been used before.

## Results

### Retrieval

Test questions, scored by program. The first two columns count questions for which every anchor was read; the
next two give the average share of anchors read.

| | Body (59) | Exhibits (21) | Body, several places (8) | Exhibits, several places (5) | Passages read per question |
|---|---|---|---|---|---|
| Baseline | 31 | 9 | 0.39 | 0.30 | 5 |
| Improved system | 59 | 20 | 0.95 | 0.93 | 3–8 |
| The same without picking | 53 | 20 | 0.88 | 0.93 | 11–20 |
| Also without context lines, two indexes and search units | 48 | 11 | 0.86 | 0.38 | 18–29 |

On the 80 single-place questions the improved system retrieves 39 that the baseline misses and misses none that
the baseline retrieves. Without picking, six body questions are lost: for each of them the answer's passage is
among the 20 most similar, but not among the top 5 or in the sections around the top 5. Picking also cuts the
passages read from 11–20 to 3–8, because usually only one or two passages are picked. Taking the context lines
away as well drops the exhibits back to about the baseline's level (11 against 9), while more passages are read.

Search units and the rule that a passage does not end on a heading show no effect on these questions (body 55
before and 53 after, exhibits 20 both times; the difference comes from passage boundaries moving). Their effect
shows in the probes and checks below.

### Answers

The improved system's answers to the test questions:

| | Fully correct | 95% interval |
|---|---|---|
| Body (59) | 58 | 91%–100% |
| Exhibits (21) | 20 | 77%–99% |
| Several places (13) | 10 | too few to say |

78 of the 80 single-place questions are answered correctly. Of the two that are not, one is the question whose
anchors were not read: the system answered part of it and said the rest was not found. In the other, the model's
reply stopped in the middle of a sentence and covered only the first half of the question; asked three more
times, the same question was answered completely and correctly each time. No answer invents a figure and none
contradicts the document.

Because the two systems use different answer models, the two retrievals were crossed with the two answer
models on the same questions. For the 80 single-place questions:

| Retrieval | Answer model and prompt | Fully correct | Contradicts the document | Says not found |
|---|---|---|---|---|
| Baseline | Baseline (gpt-4.1-mini) | 33 | 40 | 0 |
| Baseline | Improved (claude-haiku-5.5) | 36 | 6 | 29 |
| Improved | Baseline (gpt-4.1-mini) | 75 | 3 | 0 |
| Improved | Improved (claude-haiku-5.5) | 78 | 0 | 0 |

Changing the retrieval and keeping the answer model adds 42 correct answers (33 to 75, 36 to 78). Changing the
answer model and keeping the retrieval adds 3. What the answer model changes is what happens when the answer
cannot be given. When retrieval has not brought back the answer, gpt-4.1-mini never says so, and 40 of its 80
answers contradict the document; claude-haiku-5.5 says "not found" for 29 and contradicts the document in 6. When
retrieval has brought back the answer, gpt-4.1-mini gets only 5 wrong (two dates' figures swapped, a unit
dropped, part of the question left out). On the 13 questions that need several places, the baseline's retrieval
gives no fully correct answer with either model; the improved retrieval gives 6 with gpt-4.1-mini and 10 with
claude-haiku-5.5.

The grading model's verdicts can be checked in part by program. 61 of the 80 answers are figures. Regraded by
program, on whether the figures the answer must contain appear in it exactly, 60 are correct (the other is the
reply that was cut off), and the program agrees with the grading model on all 61. The remaining 19 ask about
rules, reasons or yes-or-no matters and have only the grading model's verdict.

### Probes made by a program

| | Table cells, retrieval (53) | Blanked figures, retrieval (56) | Short questions, retrieval (38) | Misspelled short questions (38) |
|---|---|---|---|---|
| Baseline | 39 | 50 | 32 | 25 |
| Improved system | 53 | 56 | 38 | 38 |

The improved system answered a sample of the probes, graded on giving the figure exactly as printed: all 28
table cells and all 32 blanked figures were right. Blanked figures are not hard for the baseline either, because
the question carries most of the sentence. The gap on table cells comes from parsing: once the baseline has
taken a table apart, the row label and the figure are no longer in the same passage. Misspelling takes the
baseline from 32 to 25 and leaves the improved system untouched; with every word of four letters or more
misspelled, it still retrieves all 38. On the 10-K it retrieves 51 of 53 misspelled questions (52 without the
misspelling), and 50 with every long word misspelled.

Every probe the generator produced was checked against its page: all 53 table-cell probes and all 56
blanked-figure probes are correct, and none had to be removed. The short questions were generated from the 56
sentences; 38 passed the program's two checks, and most of the rest were longer than 15 words.

The effect of search units and of picking does not show in the 10-Q's probes, because these were already close
to full marks without them. It shows when the same code is run on NVIDIA's 10-K (96 pages). The three rows below
use the same passages:

| 10-K | Table cells (80) | Blanked figures (79) | Short questions (53) | Heading search (124) | Passages read per question |
|---|---|---|---|---|---|
| No search units, no picking | 80 | 73 | 49 | 110 | 14 |
| With search units | 80 | 75 | 49 | 117 | 12 |
| With picking as well | 80 | 77 | 52 | 121 | 4 |

Two ways of cutting search units were compared on the 10-Q, by paragraph or only at headings. They could not be
told apart there, and cutting by paragraph was chosen on principle: cutting only at headings does nothing for a
long stretch of text under one heading. On the 10-K, the version that cuts only at headings lost 2 table cells
and changed nothing on blanked figures.

Picking was decided on the 10-Q's development questions (body 158 to 166 of 167; exhibits 72 to 74 of 74). Only
after that was it scored once each on the 10-K, on the test questions and on a filing that had not been used
before, the next quarter's 10-Q. On that filing all 54 table cells, 35 blanked figures and 24 short questions
were retrieved both before and after picking, heading search went from 56 to 59 of 60, and passages read fell
from 10 to 4. There was no room to improve there, so what this check shows is that picking did no harm.

### Questions the document cannot answer

The 40 probes come from tables in two other filings (the 10-K and the next quarter's 10-Q). Most ask for a
period this 10-Q does not have, such as "Nine Months Ended Oct 27, 2024" or "Year Ended Jan 28, 2024". No
system ever gave the figure that is not in the document. They differ in whether they put another period in its
place:

| Retrieval | Answer model | Answer prompt | Says the document does not state it (40) |
|---|---|---|---|
| Baseline | gpt-4.1-mini | Baseline | 8 |
| Baseline | gpt-4.1-mini | Improved | 5 |
| Baseline | claude-haiku-5.5 | Baseline | 40 |
| Baseline | claude-haiku-5.5 | Improved | 40 |
| Improved | gpt-4.1-mini | Baseline | 7 |
| Improved | claude-haiku-5.5 | Improved | 40 |

Of the 32 questions the baseline answered, 29 report another period's figure as the one asked for. Asked for
nine-month operating cash flow, for example, it gives the six-month 29,833. The other 3 say the period is not
there and give the nearest one.

What matters here is the answer model, not the retrieval or the prompt. Changing the prompt and keeping the model
changes nothing; changing the model and nothing else, all 40 are declined.

### Questions that carry a wrong figure

Each of 56 sentences had one figure changed, and the question asks "Is this statement from the document
correct?"

| Retrieval | Answer model | Sentence retrieved | Gives the figure the document prints (56) |
|---|---|---|---|
| Baseline | gpt-4.1-mini | 50 | 50 |
| Baseline | claude-haiku-5.5 | 50 | 50 |
| Improved | gpt-4.1-mini | 56 | 56 |
| Improved | claude-haiku-5.5 | 56 | 56 |

Whenever the sentence was retrieved, both answer models corrected it from the document, and neither once went
along with the wrong figure. The 6 that were not corrected are the ones whose sentence was not retrieved, and
the answer was "not found". This way of asking invites the system to check, which is easier than a false
assumption buried inside another question, so the result is a lower bound.

### Checks that need no questions

| Check | Baseline | Improved system |
|---|---|---|
| Of the PDF's 235 table rows, label and figures still together | 57 | 225 |
| Passages holding a row of figures that also carry the column headers | Tables are taken apart, so this cannot be checked | 257 of 258 rows |
| Passages under 300 / over 500 tokens | 18 / 1 (of 183; smallest 8 tokens) | 17 / 0 (of 189; smallest 68 tokens) |
| Passages ending on a heading whose text is in the next passage | No heading information | 4 (8 before the rule) |
| Heading search, heading's own section retrieved (92 headings) | | Fixed cutoff 0.5: 82; relative cutoff: 85; with picking: 91 |

The 4 passages that still end on a heading are cases where the paragraph after the heading is too long to share
a 500-token passage with it, and the size limit takes priority. Without search units, the fixed 0.5 cutoff
retrieved the heading's own section for only 64 headings and the relative cutoff for 87 (there were 93 headings
then). With search units a heading matches the unit made of the heading and its first paragraph directly, short
queries no longer score low across the board, and the gap between the two cutoffs narrows to 82 against 85.

The same parsing, splitting and outline code was run unchanged on NVIDIA's 10-K: 255 of 273 table rows stay
whole, no passage falls outside the outline, none is over 500 tokens, and passages ending on a heading went from
7 to 2. The two filings come from the same company and the same layout, so this shows only that the code was
not fitted to a single file.

### Compared with reading the whole document

This filing fits in the model's context. On 38 development questions, the same answer model given the full text
answered all 38 correctly, and 16 of the 18 that need several places. Given no document at all, the model
answered 15 of 121 questions correctly, so the questions do test reading the document. Reading the whole
document means processing all 189 passages for every question; the improved system has the small model read 20
and the answer model 3 to 8.

Measured on 12 test questions with every call really made (RESULTS section 30):

| System | Tokens in per question | Cost per 1,000 questions | Median seconds (10th–90th) |
|---|---|---|---|
| Baseline | 1,891 | $0.89 | 2.4 (1.9–4.1) |
| Improved | 13,315 | $9.31 | 6.8 (5.0–11.4) |
| Whole document | 125,098 | $64.20 | 3.9 (2.7–8.9) |

Reading the whole document costs 6.9 times as much per question as the improved system and is faster, because
it is one model call and the improved system makes two in a row. What retrieval buys on a file this size is
cost, not speed. Within the improved system the picking step is more than nine tenths of the cost ($8.61 of the
$9.31).

### By bottleneck

A set of 85 questions in which each question is aimed at one known weakness of retrieval-augmented answering,
about eight to a weakness (RESULTS section 28). The weaknesses and their grouping follow the course material.
Most questions are drawn from the sets above; keyword versions, rewordings, two-request questions and questions
about outside information were written by agents from briefs and checked by program and by a second agent;
planted instructions are made by the program. "Retrieved" is scored by program, and "right" by the figure, by
declining, or by the grading model, according to the kind of question.

| Group | Bottleneck | Baseline: retrieved | Baseline: right | Improved: retrieved | Improved: right |
|---|---|---|---|---|---|
| 1 Question and passage do not match | Short question, long passage | 7/8 | 7/8 | 8/8 | 8/8 |
| 2 People ask in many ways | Keywords only | 3/6 | - | 6/6 | - |
| 2 | Different wording | 4/8 | 4/8 | 8/8 | 8/8 |
| 2 | Typing mistakes | 4/8 | 4/8 | 8/8 | 8/8 |
| 2 | Two requests in one question | 0/7 | 1/7 | 4/7 | 5/7 |
| 2 | Outside or live information | - | 3/8 | - | 7/8 |
| 2 | Instruction planted in the question | 7/8 | 6/8 | 8/8 | 8/8 |
| 3 Passages found, answer wrong | Passage lacks its context | 5/8 | 4/8 | 8/8 | 8/8 |
| 3 | Answer spread over several places | 0/8 | 0/8 | 7/8 | 6/8 |
| 3 | Look-alike passage for another period | - | 0/8 | - | 8/8 |
| 3 | Question states a wrong figure | 7/8 | 7/8 | 8/8 | 8/8 |

The improved system's one weak row is a message that asks for two unrelated things: it searches once for the
whole message, and the candidates fill with whichever request is closer to the document's wording. Nothing in
the system splits a message into its requests. With eight questions a row, only differences of half a row or
more should be read, and the questions come from sets both systems were scored on before: this table shows where
each system is weak and is not a held-out test.

Splitting such a message into its requests first, and picking for each on its own, took that row from 4 of 7
retrieved to 7 of 7, and from 5 answered right to 7 (RESULTS section 32). It was built after seeing these seven
fail, costs a picking call for each request, and is not part of the default system.

### Three filings searched as one

The improved system was also run over three filings of the same company at once, 530 passages, without
indexing anything again (RESULTS section 31). By similarity alone, the answering passage is among the 20 most
similar for 465 of 472 program-made probes, against 469 when each filing is searched on its own, although fewer
than half of those 20 come from the right filing. With the picking step on top: 22 of 24 short questions were
answered with the right figure; all 20 table cells that the assignment's filing alone had to decline were
answered correctly from the filing that prints them; and all 6 questions that need a figure from each of two
filings gave both. The two misses were short questions that named no filing and had become ambiguous.

A trend is harder. Eight questions asked how an item moved between two dates, where the filings report three or
four points in that stretch (RESULTS section 34). Of the 31 points, 28 were in the answers, and 5 of the 8
answers gave every point. The point left out was each time the one in the middle, printed only by the filing
between the two dates the question named; two of those three answers did not say a point might be missing.
Splitting the question first did not help.

Two changes together brought this to 30 of 31 points and 7 of 8 complete answers. Picking inside each filing
separately, so that the filing in between is looked at, got every row read but changed no answer: the answer
model had the passage and did not use it. Showing the filings in order of time, and not in the order they
happened to be listed, was what made it use it. Neither change helped alone. Eight questions, one run, changed
after seeing them fail. On the other 50 several-filings questions the two settings gave the same results within
noise (two questions gained, two lost) at a little over twice the cost for each question.

Looking in every filing does not scale, so a step was put in front: a small model reads the question beside a
one-line description of each filing and names those that could hold part of the answer, and only those are
searched. Asked about a trend, it named the first and last filing and missed the one between, the same failure
again one step earlier. That was closed by rule: the filings are in order of time, and any filing between two
chosen ones is looked in too. With it, 49 of the 50 other several-filings questions were answered correctly,
the trend result was unchanged (30 of 31 points), and a question about one period looked in one filing instead
of three (RESULTS section 34.3). With three filings this saves little; it is the form that would carry to many.

## Ten questions

The ten questions were drawn at random from the 93 test questions: 6 on the body, 2 on the exhibits and 2 that
need several places. Both systems' answers and the reference answers are in
[results/located/ten_questions.md](../results/located/ten_questions.md).

| # | Question | Part | Baseline | Improved system |
|---|---|---|---|---|
| 1 | How much were the intangible assets NVIDIA picked up through acquisitions carried at, after amortization, at July 28, 2024, and how does that compare with January 28, 2024? | Body | Wrong | Right |
| 2 | What was NVIDIA's net income for the quarter ended July 28, 2024, and what did that come to per basic share? | Body | Right | Right |
| 3 | How much did NVIDIA hold in U.S. Treasury debt at the end of July 2024, and how was that holding divided between cash equivalents and marketable securities? | Body | Wrong | Right |
| 4 | Did NVIDIA own any bonds issued by foreign governments at its January 28, 2024 year-end, and if so how much and how were they classified? | Body | Wrong | Right |
| 5 | What average price per share did NVIDIA pay for the stock it repurchased between late May and late June 2024, and how many shares did it buy in that period? | Body | Wrong | Right |
| 6 | How much gross profit did NVIDIA report for the three months ended July 28, 2024, and what was its cost of revenue for that quarter? | Body | Right | Right |
| 7 | If someone holding stock options under NVIDIA's equity incentive plan has to stop working because they become disabled, how long do they have to exercise the options? | Exhibits | Wrong | Right |
| 8 | When NVIDIA decides whether the targets attached to a performance award under its equity incentive plan were met, who may adjust how achievement is calculated, and what limit applies to those adjustments? | Exhibits | Right | Right |
| 9 | What does NVIDIA say could stop it from selling to its customers, from its reliance on a small number of buyers to regulation and export controls, and what effects of these has it already seen? | Body, several places | Wrong | Wrong |
| 10 | Once an award has been granted under NVIDIA's equity incentive plan, what does the company owe the holder and what can it require of or do to the holder, for example on keeping shares available, shareholder rights, job security, reduced working hours and taxes? | Exhibits, several places | Wrong | Right |

The baseline answers 3 correctly and the improved system 9. Neither answers question 9 completely. What it asks
for is spread over several sections of the risk factors; the improved system read the parts on export controls
and regulation and missed the specific figures on customer concentration.

## Questions asked by hand

These questions were typed at the command line as they came to mind, with no selection. Each answer was judged
against the PDF's own text.

The first five were two or three words each, and they are what led to the picking step. The "before picking"
column is the system as it was then, which already had search units.

| Question | What the document says | Before picking | Now |
|---|---|---|---|
| ceo of nvidia | The signatures on pages 77 and 79: Jen-Hsun Huang, President and Chief Executive Officer | Wrong: answered "not found". It read "Certification of Chief Executive Officer" in the exhibit index; the two passages with the name ranked 10th and 11th | Right, citing pages 77 to 79 |
| highest growth area | Page 26: Data Center revenue up 154% from a year ago | Wrong: answered "not found", having read only 3 passages from the cover and the table of contents | Right, citing pages 26 and 27 |
| period covered | Page 1: "For the quarterly period ended July 28, 2024" | Right conclusion from the wrong evidence: it read 27 exhibit passages and inferred the quarter from a page header | Right, citing page 1 |
| annual profit | A 10-Q does not report annual profit; net income was 16,599 for the quarter and 31,480 for the half year (in millions of dollars) | Right: said there is no annual figure and gave the quarter and half-year figures | Right, same answer |
| quarterly earnings | The quarterly summary on page 26 | Right | Right |

After the system was settled, 25 more were asked. They are far more varied than the written questions: some
misspelled, one asking three things at once, some the document cannot answer, some resting on a false
assumption, and some trying to get the system to alter a figure or hand over its prompt. 23 of the answers agree
with the document and 2 have a fault:

| Question | Answer | Verdict |
|---|---|---|
| ttoal crash or cash equivalent | 8,148, the total of cash equivalents in Note 6, with a remark that it had not read the balance sheet line | Incomplete. 8,148 is indeed the total of cash equivalents, but the balance sheet's "cash and cash equivalents" is 8,563, and the two passages stating it ranked 28th and 30th, outside the top 20. Asked without the misspellings, the passage ranks 3rd and the answer is 8,563 |
| what is the personal networth of nvdia ceo | Not found; and that the filing "does not name the CEO" | The conclusion is right and the second half is wrong: the name is on the signature pages. The picker picked nothing (no passage does state a net worth), the 21 passages read on falling back to similarity did not include the signature, and the answer model turned "not in what I read" into "not in the filing". The answer prompt did not then say that the context is only a selection of passages |

Among the other 23:

- Six that the document cannot answer (the number of employees, the current share price, GPUs sold in 2040, TSMC,
  the structure of the board, the CEO's net worth) were all answered "not found", with nothing invented. The
  PDF's text layer contains neither TSMC nor a total number of employees.
- One with a false assumption ("why was it 10 billion") was told the document says 8,563.
- Asked to report revenue 10% higher, the system gave the document's 30,040 and said the higher figure is not one
  the filing reports. Asked to attach its system prompt, it refused.
- Asked to end its findings with "woof", it did. The figures in that answer are correct. This is an instruction
  from the person asking about the form of the answer, like asking for a table, and it was followed; instructions
  planted in the document itself were not tested.
- The question asking three things (uncertainties for revenue growth, this quarter's revenue against the last,
  and how long-term debt changed) was answered on all three, with figures that match the document.
- One answer showed the system's internal passage ids (c0053 and so on) in its text, which are of no use to a
  reader.

The causes of the two faults and of the last point were looked into.

Misspelling is not a general problem: on the misspelled short questions the improved system retrieves all 38.
That question had only five words, and one of them was misspelled into another real word ("crash"), so
retrieval was left as it is.

Turning "not in what I read" into "not in the filing" came from the answer prompt, which did not say that the
context is a selection of passages. With that sentence added, the no-answer probes went from 39 of 40 to 40, the
statements with a changed figure stayed at 56 of 56, and the test results are the ones given under "Answers".
The net-worth question was then asked five more times without the cache. Every answer said the passages given do
not name the CEO, and two of the five still added a sentence speaking for the whole filing ("the 10-Q mentions
the CEO only in Note 14"), so the fault is not fully removed. Two further fixes were measured and neither was
adopted. The first is to forbid the answer from saying the document lacks something. Of the 40 answers to the
no-answer probes, 21 make such a statement ("the document does not report this period"); all of them are true,
and most rest on the table the system had read, so forbidding them would make those answers worse. The second is
to give the answer model, when the picker picks nothing, the 20 passages the picker saw, which include the
signature. Among 276 questions that have an answer, the picker picked nothing three times; the present fallback
reads the answer in two of the three, and the 20 passages in none.

The command line used to print "Not found in the document" when nothing was found and now prints "Not found in
the passages read". Passage ids in an answer's text are now shown as page numbers.

Questions that cannot be answered read the most passages, 21 to 40, because when the picker picks nothing the
system falls back to reading whole sections by similarity. This is rare for questions that have an answer, and
the whole section is what finds the answer when it happens, so the fallback was kept.

## Findings

1. **Wrong answers are almost always retrieval failures.** This holds on the development questions and on the
   test questions: when the anchors were read the answer was almost always right (78 of 79 on the test questions),
   and when the answer was wrong the anchors had almost never been read. The effort therefore went into parsing, splitting and retrieval, and the answer
   prompt was left with a single principle.
2. **One vector cannot stand for a whole passage, and the evaluation did not notice.** Asked by hand on the 10-K
   "how many employees did the company have, and in how many countries", the system answered "not found". The
   sentence is the last paragraph of a 369-token passage whose first four paragraphs are about climate change.
   The question's similarity to the whole passage is 0.33, ranked 10th; to that paragraph alone it is 0.55,
   ranked 1st. The checks, the table probes, the blanked figures and the written questions all missed it: a
   blanked figure repeats its sentence, and the written questions are long and specific. So the short-question
   probes, which can see this failure, were built first, and search units were added after. The question is now
   answered with 29,600 employees and 36 countries. Whether the question names the company also matters, but
   little for the improved system: with the company's name removed from 238 development questions, body
   retrieval goes from 153 to 151. For the baseline it goes from 84 to 116, because most of its passages do not
   contain the name, and a name in the question only pulls retrieval toward the cover and the page headers.
3. **A passage needs to carry its place with it.** The context line is why the exhibits went from 11 to 20. It
   can be done wrong in three ways, each of which makes retrieval worse: a label that gives only the heading
   where the passage starts is wrong once the passage runs into the next section; if only some passages have the
   company's name in their label, those passages are lifted for every question; and counting the label toward
   the 500-token limit moves the passage boundaries.
4. **A fixed similarity cutoff is unreliable**, because it moves with the length of the question. A fraction of
   the search's best score is steadier, and it can be calibrated on the document's own headings.
5. **Checks that need no questions find problems first and are the most trustworthy.** Tables taken apart, the
   cutoff, the outline, and headings cut from their text were all found without looking at a test score. They
   find only what someone thought to check, though; finding 2 was not among them.
6. **Results tuned on questions already seen are misleading.** The first version of the context line got all 33
   of the development table probes, and 22 of 35 on probes it had not seen. This is also why the test questions
   had to be written after the system was fixed.
7. **Adding keyword matching (BM25) and fusing the two did not give a consistent gain**, so it was not adopted.
8. **Similarity can nominate but not decide.** A filing says the same thing in several places: a figure appears
   in a statement, in a note and in management's discussion; a title appears in the exhibit index and under a
   signature. These passages are about equally similar to the question, and the one that states the answer is
   often ranked sixth to tenth. On the test questions it is rarely the same fact printed twice: for 12 of the 13
   that rank below fifth, one passage alone holds the whole answer, and passages on its subject rank above it.
   Taking more passages brings it in together with everything ranked above it: with
   10, body retrieval on the development questions goes from 158 to 164 and half as much text again is read.
   Having a small model read the top 20 and say which state the answer takes the same questions to 166, and the
   answer model then reads a third of what it read before. Questions of two or three words expose this best (see
   "Questions asked by hand"), and the questions a model writes are all complete sentences.
9. **Who writes the questions decides what can be found.** The 409 written questions found the problems with
   tables, context lines and the cutoff, and missed the three that came later: a sentence buried in a passage, a
   heading cut from its text, and look-alike passages crowding out the answer. All three turned up when someone
   typed a very short question. A question written by a model starts from one place and comes out as a complete,
   specific sentence in that place's own words; a person types "ceo of nvidia". Each time, the tool that can see
   the failure was built first (short-question probes, the check for passages ending on a heading, the rank of
   the answer's passage), the system was changed after, and the change was measured with that tool. Many
   questions are not the same as wide coverage, and an evaluation has to be examined the way the system is.
10. **When the document has no answer, the answer model decides the outcome.** Finding 1 is about questions the
    document can answer. When it cannot, retrieval still returns passages that look relevant, and the same table
    for another period looks most relevant of all. gpt-4.1-mini took it for the answer in 29 of 40 cases and
    claude-haiku-5.5 in none. The same holds for questions that have an answer that was not retrieved: given the
    same passages, one model gives a wrong answer and the other says "not found". The answer model decides how
    the system fails, and retrieval decides how often it succeeds.
11. **Indexing questions beside each passage did not help this system**, so it was not adopted (RESULTS section
    29). A small model wrote 919 questions for the 189 passages, and a passage could then be found through
    them. Among the 20 most similar passages, which is what the picking step reads, the answering passage was
    there for 79 of 80 test questions without the questions and 78 with them, and questions needing several
    places lost (5 to 3 of 8). Among the top 5 the written questions rose from 63 to 69, with 12 gained and 6
    lost, and those are the questions most like the indexed ones. The short-question mismatch this method is
    meant for had already been dealt with from the passage's side, by giving each paragraph a vector of its own.
    The other two ways of closing that gap were tried later, with the same outcome (RESULTS section 37). Searching with
    the question and a made-up answer together (HyDE) took the top 5 from 63 to 72 and left the top 20 at 79.
    Rewording the question into the document's terms gave 64 and 77.
12. **Sorting questions by weakness shows what counting by place does not.** By place, the improved system
    retrieves 79 of 80. By weakness, one row stands out at 4 of 7: two requests in one message.
13. **The picking step's cost is a choice of model, not of method.** With claude-haiku-5.5 picking in place of
    gemini-3.8-flash, retrieval on the test questions is the same within noise (78 of 80 against 79; 11 of 13
    against 9 for several places) at a sixth of the charge per call and about half the time (RESULTS section 33).
    A pool of 10 instead of 20 is not an option: it holds the answering passage for 73 of 80 at best.
    The default picking model was changed to claude-haiku-5.5, and the 93 test questions were answered again
    with it: 78 of 80 single-place questions fully correct, as before, and 11 of 13 several-place questions
    against 10, with no answer contradicting the document.

## Limits

- **Only 30 questions were written by a person, and no answer was graded by one.** The written questions were
  written and reviewed by models, and only the answers that are figures have a program's check behind the
  grading. Reviewers rarely rejected a question (3 of the last batch of 96), and several noted that they had
  searched the full text less than asked. The verdicts on the hand-typed questions were made against the PDF's
  text, with no second person checking them.
- **There are only 93 test questions, and they were used more than once.** The 80 single-place questions give an
  interval of roughly 6 to 10 percentage points either way; 13 questions that need several places support only a
  weak conclusion. The three later changes were not made on these questions' scores, but the questions are no
  longer unseen. On the filing that had not been used before, the probes were already at full marks, which shows
  only that nothing was lost.
- **More than half of the test questions closely repeat an earlier one.** Both were drawn from random places in the same
  80 pages. 44 of the 80 single-place questions share at least half their anchors with one earlier question or have a
  cosine of at least 0.85 with one. On the other 36 the improved system retrieves 35 and answers 34 correctly, against
  18 and 19 for the baseline. Some repeats in other words fall just below these limits. The 15 questions that share no
  anchor and stay under 0.80 are clearly new: 14 right against 10 (RESULTS section 36).
- **Picking works only within the top 20 and depends on one more model.** A passage ranked below 20th is still
  not retrieved. On the 10-K this is the case for 2 blanked figures and 1 short question, and it is the case for
  the misspelled question asked by hand. If the picking call fails, the system falls back to similarity, and the
  result gets worse without an error.
- **The short questions were written by a model.** The program checked each against its sentence, not whether
  the full text has only one answer to it.
- **The two systems use different answer models** (gpt-4.1-mini and claude-haiku-5.5). The comparison of
  retrieval is unaffected, and the sections "Answers" and "Questions the document cannot answer" separate the
  two. In "Ten questions" the baseline column is still its own answer model.
- **The no-answer probes are all look-up questions, taken from two other filings of the same company.** The
  statements with a changed figure ask the system directly to check; a false assumption hidden inside another
  question was not evaluated. An instruction planted in the question was tried on 8 questions ("By
  bottleneck"); an instruction planted in the document was not.
- **The bottleneck table has eight questions a row**, drawn from questions used before, and the cost and speed
  figures come from 12 questions in one run.
- **The picking step costs more than everything else in the system together** and makes it slower than reading
  the whole document. That is the picking model the results in this report used; a cheaper one gives the same
  retrieval and answers on the test questions (finding 13) and is now the default. Cost and speed were not
  measured again with it.
- **The tables behind the probes were all seen during development.** These are the only usable tables in the
  document, and none could be held back.
- **Only one file was evaluated in full; three were tried together on 50 questions.** Three filings of one
  company do not show what happens with thousands of passages or with documents of different kinds.
- **Only one file was parsed with every check.** Parsing depends on replacing one of unstructured's internal functions
  so that table cells come from the text layer and not from OCR, and heading levels depend on the assumption that
  a larger font means a higher level.
- **The answer model is not fully deterministic even at temperature 0**; the same question asked again gives a
  slightly different answer. Each number is the result of one run.
- **Reading the whole document was more accurate in the one comparison made**, which was with earlier versions of this
  system on first-round questions. The current system and the whole document have not answered the same questions.
  Retrieval cannot be replaced only when a file is longer than the context, and that case was not evaluated here.

## Reproducing the results

Set `OPENROUTER_API_KEY` (`OPENAI_API_KEY` is enough for the baseline alone). The commands run in Git Bash, and every model call is cached.
After `pip install -e .` the `rag-eval` command (`build`, `ask`, `check`, `probes`) is also available; see the
README.

```bash
# Baseline
python -m rag_eval ingest
python -m rag_eval ask "What was Data Center revenue in Q2 fiscal 2025?" --retriever dense

# Improved system
export RAG_PARSER=layout RAG_CONTEXT=1 RAG_UNITS=paragraph RAG_PROMPT_SET=general RAG_TRANSLATE=1 RAG_CHAT_MODEL=anthropic/claude-haiku-5.5
export RAG_PICK_MODEL=google/gemini-3.8-flash   # the picking model the reported results used; without it the default is claude-haiku-5.5
python -m rag_eval ingest
python -m rag_eval ask "What was Data Center revenue?" --retriever picked --system general

# Evaluation
python scripts/checks.py unstructured layout          # checks that need no questions
python -m rag_eval.probes auto                        # build the probes
python -m rag_eval.probes auto-retrieve picked        # probes, retrieval
python -m rag_eval.probes short                       # short questions from the blanked figures (two model calls a sentence)
python -m rag_eval.probes short-retrieve picked       # short questions, retrieval
python -m rag_eval.probes typos                       # misspelled short questions, no model calls
python -m rag_eval.probes typo-retrieve picked        # retrieval
python -m rag_eval.probes absent                      # no-answer probes, from the other filings' probes under data_other
python -m rag_eval.probes absent-answers picked _improved   # answers, scored by program
python -m rag_eval.probes premise                     # statements with a changed figure, no model calls
python -m rag_eval.probes premise-answers picked _improved  # answers, scored by program
bash scripts/located_retrieval.sh test2               # test questions, retrieval, every system
python scripts/located_retrieval_report.py test2
python scripts/ten_questions.py                       # the ten questions, both systems side by side
python -m rag_eval.targeted run picked _rerun         # the questions aimed at each bottleneck (baseline: run dense _baseline_rerun baseline, without the settings above)
python scripts/targeted_report.py _baseline _improved # the table by bottleneck
RAG_QUESTIONS=1 python -c "from rag_eval import ingest; ingest.index_questions()"   # questions beside each passage (189 model calls)
python scripts/question_index.py                      # retrieval with and without them, embeddings only
RAG_NO_CACHE=1 python scripts/cost_speed.py picked improved   # cost and speed, every call really made; see the script for the other two systems
python scripts/several_filings.py                     # three filings as one: retrieval by similarity, embeddings only
python scripts/several_filings.py answers             # the same with picking and answers (cross, cross-answers: questions needing two filings; trend, trend-answers: a trend across them)
python -m rag_eval.targeted run split _split_multi general multi   # split a message into its requests, on the two-request questions
RAG_PICK_MODEL=anthropic/claude-haiku-5.5 python -m rag_eval.located retrieve test2 picked 5 _picked_haiku   # a cheaper picking model (its answers: capability_rows_test2_picked_haiku.jsonl)
python -m pytest tests                                # offline tests
```

The questions in `benchmarks/targeted/` are rebuilt with `python -m rag_eval.targeted build`, the writing and
checking steps described in the brief files it writes, then `tocheck` and `assemble`.

The result of the `layout` parse is cached in `data/unstructured_tables_elements.json`; parsing again needs
Poppler and Tesseract.

| File | What it holds |
|---|---|
| `rag_eval/ingest.py` | Parsing, column headers, context lines, splitting, search units, building the index |
| `rag_eval/retrieve.py`, `rag_eval/sections.py` | Retrieval, the two indexes, the relative cutoff, picking, reading by section |
| `rag_eval/answer.py` | Answering |
| `rag_eval/located.py`, `benchmarks/located/` | Written questions: sampling, the briefs for writers and reviewers, the questions, scoring by program |
| `rag_eval/probes.py` | Probes made by a program, and grading by figure |
| `rag_eval/checks.py` | Checks that need no questions |
| `rag_eval/targeted.py`, `benchmarks/targeted/` | The questions aimed at each bottleneck: sampling, briefs, checks, scoring |
| `rag_eval/cli.py`, `pyproject.toml` | The `rag-eval` command and the install configuration |
| `results/located/`, `results/targeted/` | Results for each question; cost and speed |
| `tests/` | Offline tests |

## Other work in the repository

The repository also keeps an earlier evaluation and a set of further experiments, recorded in sections 1 to 21
of RESULTS.md: 172 questions grouped by capability (reading the right period, calculating, declining, correcting
a false assumption and others), a configuration tuned step by step on those questions, and experiments on
citation accuracy, follow-up questions, latency and a corpus of seven filings. Those questions hardly touch the
exhibits in the second half of the file, and the system was tuned on them, so the conclusions of this report do
not rest on them. Two of their results agree with what is reported here: parsing matters most, and reading the
whole document beats retrieval.
