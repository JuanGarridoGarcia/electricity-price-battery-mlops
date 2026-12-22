"""Watching the system day by day (phase F6): is the forecast as good as it should be, are its
inputs like those it learnt from, and did the flow run (step 6.1, docs/monitoring.md).

- `metrics`: the scores of each live day and their means over 7 and 28 days (D-086, D-087);
- `limits`: what is normal, from two years of the champion's own history;
- `drift`: how far the inputs are from anything the model has seen (D-088);
- `notices`: when to warn that the model or its margin is off (step 6.2, D-089, D-090);
- `health`: what the run records say of each day;
- `store`: where all of it is kept, under `DATA_DIR/live/monitoring/`.
"""
