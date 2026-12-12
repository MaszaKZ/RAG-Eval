# Checking rewritten questions

Questions about NVIDIA's Form 10-Q for the fiscal quarter ended July 28, 2024 have been rewritten in other forms. Read this brief and
the file `tocheck.json`, and nothing else in the repository. Your job is to try
to prove each rewrite wrong.

Each entry has a kind, the rewrite ("question"), and what it was made from.

- keywords: the rewrite is a few keywords. It is valid if a person who knew the
  document would take it as asking for the same thing as "original", and the
  answer is not given away.
- reworded: valid if it asks for exactly what "original" asks, so that "answer"
  is still the one correct answer, and it stands on its own.
- multi: "originals" are two questions. Valid if the rewrite asks for both in
  full, so each keeps its own correct answer.
- outside: there is no original. Valid if the document described above could
  not contain the answer, for the reason given in "missing".

For an entry that is not valid, give a one-sentence note saying why.

Write `checked.json` in the same folder as `tocheck.json`, as JSON:

{"reviews": [{"id": "...", "valid": true, "note": ""}]}
