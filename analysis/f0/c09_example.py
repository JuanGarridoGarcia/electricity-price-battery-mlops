"""C-09 illustration: forecast error vs battery euros for simple naive forecasts."""
import sys
import numpy as np
import pandas as pd
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
import c02_analysis as c  # noqa: E402
from c02_analysis import battery_plan, load  # noqa: E402

c.DATA_DIR = __import__("pathlib").Path(sys.argv[1])
df = load()
p = {d: g.sort_values("period")["price"].to_numpy() for d, g in df.groupby("day")}
days = sorted(p)
rows = []
for i, d in enumerate(days):
    if i < 7:
        continue
    y = p[d]
    n = len(y)
    prev = [p[days[i - k]] for k in range(1, 8)]
    if any(len(x) != n for x in prev):
        continue
    fc = {"ayer": prev[0], "semana": prev[6], "media7": np.mean(prev, axis=0)}
    cp, dp = battery_plan(y, 0.25)
    perfect = float(np.sum(y * (dp - cp) * 0.25))
    r = {"day": d, "perfect": perfect}
    for k, f in fc.items():
        cc, dd = battery_plan(f, 0.25)
        r[f"eur_{k}"] = float(np.sum(y * (dd - cc) * 0.25))
        r[f"mae_{k}"] = float(np.mean(np.abs(y - f)))
    rows.append(r)
r = pd.DataFrame(rows).set_index("day")
print("days", len(r))
for k in ["ayer", "semana", "media7"]:
    print(k, "MAE", round(r[f"mae_{k}"].mean(), 1), "eur/day", round(r[f"eur_{k}"].mean(), 1),
          "capture", f"{r[f'eur_{k}'].sum() / r['perfect'].sum():.1%}",
          "loss days", int((r[f"eur_{k}"] < 0).sum()), "worst", round(r[f"eur_{k}"].min(), 1))
print("perfect eur/day", round(r["perfect"].mean(), 1))
rng = np.random.default_rng(0)
for a, b in [("media7", "ayer"), ("ayer", "semana"), ("media7", "semana")]:
    diff = (r[f"eur_{a}"] - r[f"eur_{b}"]).to_numpy()
    bs = [rng.choice(diff, len(diff)).mean() for _ in range(5000)]
    dm = (r[f"mae_{a}"] - r[f"mae_{b}"]).mean()
    print(f"{a}-{b}: eur/day {diff.mean():.1f} CI95 [{np.percentile(bs,2.5):.1f}, {np.percentile(bs,97.5):.1f}] sd daily {diff.std():.1f}; MAE diff {dm:.1f}; days a wins {np.mean(diff>0):.0%}")
r.to_csv(c.DATA_DIR / "c09_daily.csv")
