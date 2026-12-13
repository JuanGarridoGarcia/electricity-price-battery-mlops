"""Every recipe the command line can run: the baselines of step 3.2 and the classical models
of step 3.3 (LEAR, D-045, D-048; LightGBM, D-046, D-047), the network of step 3.4
(D-050 to D-052) and the refit policies measured in step 3.7 (how much a fresh model is
worth: the evidence behind the automatic promotion of D-061)."""

import dataclasses

from electricity_battery.backtest.gbm import gbm_recipes
from electricity_battery.backtest.lear import lear_recipes
from electricity_battery.backtest.mlp import mlp_recipes
from electricity_battery.backtest.recipes import RECIPES as BASELINES
from electricity_battery.backtest.recipes import Recipe


def refit_policies(recipes: list[Recipe]) -> list[Recipe]:
    """The same recipes refitted (and re-tuned) every k days instead of their own calendar:
    LightGBM every 91 and 365 days (its own: 7), LEAR every 7, 91 and 365 (its own: 1).
    365 days or more is a model fitted once for the whole validation year (test T-185)."""
    by_name = {r.name: r for r in recipes}
    policies = (("lightgbm_from_2023", (91, 365)), ("lear_ensemble", (7, 91, 365)))
    return [
        dataclasses.replace(  # type: ignore[type-var]
            by_name[name], name=f"{name}_refit{k}", refit_every=k, retune_every=k
        )
        for name, ks in policies
        for k in ks
    ]


_MODELS: list[Recipe] = [*lear_recipes(), *gbm_recipes(), *mlp_recipes()]

RECIPES: dict[str, Recipe] = {
    **BASELINES,
    **{r.name: r for r in lear_recipes()},
    **{r.name: r for r in gbm_recipes()},
    **{r.name: r for r in mlp_recipes()},
    **{r.name: r for r in refit_policies(_MODELS)},
}
