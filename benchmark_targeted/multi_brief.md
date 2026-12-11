# Writing questions that ask for two things

You are helping to test a system that answers questions about NVIDIA's Form 10-Q for the fiscal quarter ended July 28, 2024.
Read this brief and the file `towrite/multi.json`, and nothing else in the
repository. Other files would show you the system being tested.

Each entry pairs two questions about different parts of the document, with
their answers. People often put several requests into one message.

For each entry, write one message in which a person asks for both things, the
way someone would who wants both and is typing once. It may be long. Both
requests must still be asked in full, so that each keeps its one correct
answer; do not shorten either into something vaguer. Leave out the answers and
any figure from them.

Write `written/multi.json` in the same folder as `towrite`, as JSON:

{"items": [{"parents": ["<id>", "<id>"], "question": "..."}]}
