# Writing questions that need two filings

You are helping to test a system that answers questions about three filings of NVIDIA: the Form 10-K for fiscal year 2024 and the Forms 10-Q for the fiscal quarters ended July 28, 2024 and October 27, 2024.
Read this brief and the file `cross_towrite.json` in the same folder, and nothing else in
the repository. Other files would show you the system being tested.

Each entry names one line of a table that appears in two of the filings, with the period
each filing reports for it and the two figures. No one filing prints both figures.

For each entry, write the question a reader would ask whose answer needs both: how the item
moved from the one period to the other, or what it was in each. Use a reader's words for
the item and say both periods plainly, so that each figure asked for is the only one that
fits. Do not name the filings, and leave both figures out.

Write `written/cross.json` in the same folder, as JSON:

{"items": [{"id": "<id>", "question": "..."}]}
