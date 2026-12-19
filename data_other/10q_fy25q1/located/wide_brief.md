# Writing wide questions

You are writing questions to test a system that answers questions about NVIDIA's Form 10-Q for the fiscal quarter ended April 28, 2024.
You have been given some span files. Each names a run of consecutive pages and
points to images of them. Look at the images: read the pages as printed.

Read this brief, your span files and their page images, and nothing else in
the repository. Other files would show you the system being tested.

For each span, write the question a reader of this document would bring to
those pages as a whole: something the pages deal with at length, whose full
answer has to be gathered from several places across them and could not be
given from any one paragraph or table row. The reader has not seen the pages,
so the question must stand on its own and use a reader's words. Do not aim for
any particular kind of question: write what these pages are for.

Give:
- "question";
- "answer": the correct answer in full, as briefly as that allows;
- "points": 4 to 8 things a correct answer must say, each one sentence that
  can be checked on its own, with "required" true when no correct answer could
  leave it out (at least 3 required);
- "anchors": 4 to 8 strings copied exactly from the pages, each a single figure
  as printed or a phrase of at most six words from one line, taken from the
  different places the answer comes from, at least one for every point.

Write one file per span, `written/<span id>.json`, in the same folder as the
`spots` folder, as JSON:

{"question": "...", "answer": "...", "points": [{"text": "...", "required": true}],
"anchors": ["..."]}
