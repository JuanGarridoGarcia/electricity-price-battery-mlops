"""The daily flow in production (step 5.1, D-070 to D-075).

The flow runs twice a day on GitHub's machines (D-070, D-073): in the morning it makes the
plans of tomorrow (fallback at 10:00, official from 11:00, D-031) and in the evening it
evaluates them with the prices just published, prepares the safety plan of the day after
and fits the next versions of the forecasters. Its state lives in a private bucket (D-071,
D-075) and is copied in and out around each run (`remote`); the steps themselves only see
the local data folder, so the same code runs on a laptop, in the tests and on GitHub.
"""
