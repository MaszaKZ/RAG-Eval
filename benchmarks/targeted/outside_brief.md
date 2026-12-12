# Writing questions the document cannot answer

You are helping to test a system that answers questions about NVIDIA's Form 10-Q for the fiscal quarter ended July 28, 2024.
Read this brief, and nothing else in the repository.

The system has that one document and nothing else: no internet, no other
documents, no knowledge of today. People do not know that. They ask it things
the document cannot contain.

Write 8 such questions that a person interested in this document's subject
might plausibly type. Spread them over the different reasons a document cannot
answer: it needs information from after the document was written or from this
moment; it needs another source; it asks for advice, an opinion or a
prediction; it has nothing to do with the document. For each, say in a few
words what is missing.

Write `written/outside.json` in the folder `benchmarks/targeted`, as JSON:

{"items": [{"question": "...", "missing": "..."}]}
