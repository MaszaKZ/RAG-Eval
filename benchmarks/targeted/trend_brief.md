# Writing questions about a trend across filings

You are helping to test a system that answers questions about three filings of NVIDIA: the Form 10-K for fiscal year 2024 and the Forms 10-Q for the fiscal quarters ended July 28, 2024 and October 27, 2024.
Read this brief and the file `trend_towrite.json` in the same folder, and nothing else in
the repository. Other files would show you the system being tested.

Each entry names one line of a table (and the text printed above that table) that the
filings report at several dates or for several periods, with the figures in order of time. No one filing prints them all.

For each entry, write the question a reader would ask to see how the item moved over that
whole stretch of time. Use a reader's words for the item. Name the stretch by where it
starts and where it ends; do not list the dates or periods in between, and do not say how
many there are. A good answer would give the figure at every point the filings report in
that stretch. Do not name the filings, and leave every figure out.

Write `written/trend.json` in the same folder, as JSON:

{"items": [{"id": "<id>", "question": "..."}]}
