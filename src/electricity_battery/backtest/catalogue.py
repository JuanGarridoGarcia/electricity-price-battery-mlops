"""Every recipe the command line can run: the baselines of step 3.2 and the classical models
of step 3.3 (LEAR, D-045, D-048; LightGBM, D-046, D-047)."""

from electricity_battery.backtest.gbm import gbm_recipes
from electricity_battery.backtest.lear import lear_recipes
from electricity_battery.backtest.recipes import RECIPES as BASELINES
from electricity_battery.backtest.recipes import Recipe

RECIPES: dict[str, Recipe] = {
    **BASELINES,
    **{r.name: r for r in lear_recipes()},
    **{r.name: r for r in gbm_recipes()},
}
