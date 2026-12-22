"""The public page and its read-only API (step 5.2, D-079 to D-081).

`content` gathers what the daily flow saved (forecasts, plans, the plan used, euros) and
the test year of step 4.5 into plain values; `charts` draws them as SVG; `build` writes
the static site: the pages and the JSON files of the API, published on GitHub Pages by the
daily workflow. Nothing here downloads or computes a forecast: the page is made only from
saved results (test T-272).
"""
