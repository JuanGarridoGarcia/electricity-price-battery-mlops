"""The model registry of the forecasts (step 3.7, D-060, D-061).

A registered version is the trained forecaster of one plan: its fitted members, the
signature of the rows it reads and the settings of its calibration and scenarios. Production
loads a version only by an alias (`champion`, `challenger`) or by its number, never "the
latest" (test T-178). New versions of the same recipe become `champion` on their own when
they pass the gates; a new recipe waits as `challenger` until the rules of D-061 promote it.

- `forecaster`: what a version holds and how it forecasts (no MLflow).
- `rules`: the gates, the challenger's rule, the rollback target and the clean-up (no MLflow).
- `store`: the versions, aliases and history in MLflow's registry.
"""
