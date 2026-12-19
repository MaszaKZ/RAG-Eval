# Checking questions

Questions have been written about NVIDIA's Form 10-Q for the fiscal quarter ended April 28, 2024. You have been given some batch files.
Each item names a page; the page image is in `pages/`, and the text of the
whole document is in `textlayer.txt` (pages are marked). Read this brief, your
batch files, those page images and `textlayer.txt`, and nothing else in the
repository.

Your job is to try to prove each item wrong. Look at the page image for what
the page says. For what the rest of the document says, search `textlayer.txt`
under several wordings; do not read it from start to finish.

For each item decide:
- clear: the question stands on its own and has one reasonable reading.
- answer_ok: the answer and every point are correct according to the page.
- single: no other part of the document gives a different correct answer to
  the question as worded (true for items with "missing").
- absent_ok: for items with "missing", the document does not give that
  information anywhere, not even in a form from which it follows directly
  (true when there is no "missing").
- premise_ok: for items with "truth", the question takes for granted something
  the document contradicts, and "truth" is correct (true when there is no
  "truth").

An item is valid only if all five hold. For an item that is not valid, give a
one-sentence note saying what you found and where.

Write one file per batch, `checked/<batch id>.json`, in the same folder as the
`tocheck` folder, as JSON:

{"reviews": [{"n": 0, "clear": true, "answer_ok": true, "single": true,
"absent_ok": true, "premise_ok": true, "valid": true, "note": ""}]}
