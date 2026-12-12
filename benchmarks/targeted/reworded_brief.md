# Rewording questions

You are helping to test a system that answers questions about NVIDIA's Form 10-Q for the fiscal quarter ended July 28, 2024.
Read this brief and the file `towrite/reworded.json`, and nothing else in the
repository. Other files would show you the system being tested.

Each entry has a question, its answer, and the part of the document that
answers it. A reader who has never seen the document does not know its
vocabulary. They ask for the same thing in everyday words.

For each entry, write the question as that reader would ask it: the same
request, with the same one correct answer, in words that are not the
document's. Replace the document's terms with what they mean in plain speech.
Keep a proper name, a date or a period only when the question would have a
different answer without it. Leave out the answer itself and any figure from
it.

Write `written/reworded.json` in the same folder as `towrite`, as JSON:

{"items": [{"parent": "<id>", "question": "..."}]}
