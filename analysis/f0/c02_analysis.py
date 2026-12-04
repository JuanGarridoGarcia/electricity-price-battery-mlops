"""Exploratory check for decision C-02 (hourly vs quarter-hourly granularity).

Reads OMIE day-ahead marginal price files (marginalpdbc) for the 15-minute era,
measures intra-hour price variation and compares perfect-foresight battery
revenue when the plan is made per quarter-hour versus per hour.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linprog

DATA_DIR = Path(sys.argv[1])
ES_COL = int(sys.argv[2]) if len(sys.argv) > 2 else 5  # 0-based column of the Spanish price

POWER_MW = 1.0
ENERGY_MWH = 2.0
RTE = 0.88
ETA = RTE**0.5
SOC0 = 0.5 * ENERGY_MWH


def load() -> pd.DataFrame:
    rows = []
    latest: dict[str, Path] = {}
    for f in sorted(DATA_DIR.glob("marginalpdbc_*.*")):
        day, version = f.name.split("_")[1].split(".")
        if day not in latest or int(version) > int(latest[day].suffix[1:]):
            latest[day] = f
    for f in sorted(latest.values()):
        for line in f.read_text().splitlines()[1:]:
            parts = line.strip().rstrip(";").split(";")
            if len(parts) < 6 or not parts[0].isdigit():
                continue
            y, m, d, p = (int(x) for x in parts[:4])
            rows.append((pd.Timestamp(y, m, d), p, float(parts[4]), float(parts[5])))
    df = pd.DataFrame(rows, columns=["day", "period", "p_a", "p_b"])
    df["price"] = df["p_a"] if ES_COL == 4 else df["p_b"]
    df["hour"] = (df["period"] - 1) // 4
    return df


def battery_revenue(prices: np.ndarray, dt: float) -> float:
    """Perfect-foresight revenue for the given prices."""
    c, d = battery_plan(prices, dt)
    return float(np.sum(prices * (d - c) * dt))


def battery_plan(prices: np.ndarray, dt: float) -> tuple[np.ndarray, np.ndarray]:
    """LP: max sum p*(d-c)*dt, SoC start = end = 50 %. Returns charge and discharge (MW)."""
    n = len(prices)
    # variables: c (n), d (n), s (n)
    cost = np.concatenate([prices * dt, -prices * dt, np.zeros(n)])
    a_eq = np.zeros((n + 1, 3 * n))
    b_eq = np.zeros(n + 1)
    for t in range(n):
        a_eq[t, 2 * n + t] = 1.0
        if t > 0:
            a_eq[t, 2 * n + t - 1] = -1.0
        else:
            b_eq[t] = SOC0
        a_eq[t, t] = -ETA * dt
        a_eq[t, n + t] = dt / ETA
    a_eq[n, 3 * n - 1] = 1.0
    b_eq[n] = SOC0
    bounds = [(0, POWER_MW)] * (2 * n) + [(0, ENERGY_MWH)] * n
    res = linprog(cost, A_eq=a_eq, b_eq=b_eq, bounds=bounds, method="highs")
    assert res.status == 0, res.message
    return res.x[:n], res.x[n : 2 * n]


def main() -> None:
    df = load()
    days = df.groupby("day")["period"].count()
    print("days:", len(days), "first:", days.index.min().date(), "last:", days.index.max().date())
    print("periods per day counts:", days.value_counts().to_dict())

    g = df.groupby(["day", "hour"])["price"]
    hourly = g.agg(["mean", "min", "max"])
    hourly["range"] = hourly["max"] - hourly["min"]
    df = df.join(g.transform("mean").rename("hmean"))
    df["absdev"] = (df["price"] - df["hmean"]).abs()
    print("\nprice stats:", df["price"].describe().round(2).to_dict())
    print("\nintra-hour range (max-min of the 4 quarters), EUR/MWh:")
    print(hourly["range"].describe(percentiles=[0.5, 0.75, 0.9, 0.99]).round(2).to_dict())
    for thr in (5, 10, 20, 50):
        print(f"  share of hours with range > {thr}: {(hourly['range'] > thr).mean():.1%}")
    print("mean |quarter - hourly mean|:", round(df["absdev"].mean(), 2))
    print("mean |price|:", round(df["price"].abs().mean(), 2))
    by_h = hourly.reset_index().groupby("hour")["range"].mean().round(1)
    print("\nmean range by hour of day:", by_h.to_dict())
    top = hourly.sort_values("range", ascending=False).head(5)
    print("\ntop 5 hours by range:\n", top.round(2))

    # Rolling intra-hour profile: mean deviation from the hourly mean at the same
    # (hour, quarter) over the previous 28 days only (no look-ahead).
    df["q"] = (df["period"] - 1) % 4
    df["dev"] = df["price"] - df["hmean"]
    piv = df.pivot_table(index="day", columns=["hour", "q"], values="dev")
    prof = piv.rolling(28, min_periods=28).mean().shift(1)
    prof_long = prof.stack(["hour", "q"], future_stack=True).rename("dev_hat")
    df = df.join(prof_long, on=["day", "hour", "q"])
    ok = df["dev_hat"].notna()
    ss_res = ((df.loc[ok, "dev"] - df.loc[ok, "dev_hat"]) ** 2).sum()
    ss_tot = (df.loc[ok, "dev"] ** 2).sum()
    print(f"\nrolling 28-day intra-hour profile explains {1 - ss_res / ss_tot:.1%} of intra-hour deviation variance")

    res = []
    for day, d in df.groupby("day"):
        d = d.sort_values("period")
        q = d["price"].to_numpy()
        h = d.groupby("hour")["price"].mean().to_numpy()
        r15 = battery_revenue(q, 0.25)
        r60 = battery_revenue(h, 1.0)
        rc = np.nan
        if d["dev_hat"].notna().all():
            c, dis = battery_plan(d["hmean"].to_numpy() + d["dev_hat"].to_numpy(), 0.25)
            rc = float(np.sum(q * (dis - c) * 0.25))
        res.append((day, r15, r60, rc))
    r = pd.DataFrame(res, columns=["day", "r15", "r60", "rc"]).set_index("day")
    rr = r.dropna()
    print(f"\nsubset with profile ({len(rr)} days): r15 {rr['r15'].sum():.0f}, "
          f"hourly+profile {rr['rc'].sum():.0f}, r60 {rr['r60'].sum():.0f}")
    r["gain"] = r["r15"] - r["r60"]
    r["gain_pct"] = r["gain"] / r["r60"].where(r["r60"] > 1)
    print("\nperfect-foresight revenue 1 MW / 2 MWh, RTE 88 %:")
    print("  total r15:", round(r["r15"].sum()), " total r60:", round(r["r60"].sum()))
    print("  extra with 15 min: ", round(r["gain"].sum()), f"({r['gain'].sum() / r['r60'].sum():.1%})")
    print("  mean per day r15/r60:", round(r["r15"].mean(), 1), round(r["r60"].mean(), 1))
    print("  median daily gain pct:", f"{r['gain_pct'].median():.1%}")
    m = r.groupby(r.index.to_period("M"))[["r15", "r60", "gain"]].sum()
    m = m.round(0)
    m["pct"] = (100 * m["gain"] / m["r60"]).round(1)
    print(m.to_string())
    r.to_csv(DATA_DIR / "c02_daily.csv")
    hourly.to_csv(DATA_DIR / "c02_hourly.csv")


if __name__ == "__main__":
    main()
