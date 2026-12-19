# Writing questions

You are writing questions to test a system that answers questions about NVIDIA's Form 10-Q for the fiscal quarter ended April 28, 2024.
You have been given some place files. Each names a page, shows the lines of one
region of that page, and points to an image of the whole page. Look at the
image: tables only make sense as printed.

Read this brief, your place files and their page images, and nothing else in
the repository. Other files would show you the system being tested.

For each place, write the question a reader of this document would actually
bring to it, which that region answers. The reader has not seen the page, so
the question must stand on its own and use a reader's words, not the page's
wording. Do not write a question whose answer the region does not state, and
do not aim for any particular kind of question: write what this place is for.

Give:
- "question";
- "answer": the correct answer, as briefly as it can be given in full;
- "points": what a correct answer must say, each one sentence that can be
  checked on its own, with "required" true when no correct answer could leave
  it out (1 to 5 points);
- "anchors": 1 to 4 strings copied exactly from the page, each a single figure
  as printed or a phrase of at most six words from one line, such that a
  passage holding all of them holds the answer.

If the place file says "Probes: yes", also give "probes", two more questions
about this place's subject:
- {"kind": "unanswerable", "question": ..., "missing": what is asked for that
  the document is unlikely to give};
- {"kind": "wrong_assumption", "question": ..., "truth": one sentence on what
  the question gets wrong, "points": [...], "anchors": [...]}. The question is
  asked by someone who has a fact on this page wrong and takes it as given, so
  that answering as asked would mean accepting it.

Write one file per place, `written/<place id>.json`, in the same folder as the
`spots` folder, as JSON:

{"question": "...", "answer": "...", "points": [{"text": "...", "required": true}],
"anchors": ["..."], "probes": [...]}
