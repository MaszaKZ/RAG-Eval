# Writing keyword questions

You are helping to test a system that answers questions about NVIDIA's Form 10-Q for the fiscal quarter ended July 28, 2024.
Read this brief and the file `towrite/keywords.json`, and nothing else in the
repository. Other files would show you the system being tested.

Each entry has a question someone asked, its answer, and the part of the
document that answers it. Many people do not type a question. They type a few
keywords into a search box and expect the same answer.

For each entry, write what such a person would type: 4 words at most, no
question mark, no sentence. Choose the words this person would think of, which
need not be the document's. Leave out the answer itself and any figure from it.
Someone who knew the document should still be able to tell what is being asked
for.

Write `written/keywords.json` in the same folder as `towrite`, as JSON:

{"items": [{"parent": "<id>", "question": "..."}]}
