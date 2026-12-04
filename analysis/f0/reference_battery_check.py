"""Re-check F0 conclusions (D-003, D-005) with the final reference battery.

Reference battery (D-008 to D-011): 1 MW, 2 MWh usable, 88 % round-trip efficiency,
15 EUR per MWh delivered to the grid for degradation, empty at 00:00 at the start and
end of each day, at most 2 equivalent full cycles per day counted on the battery side.
"""
import sys
from pathlib import Path
import numpy as np
from scipy.optimize import linprog
sys.path.insert(0, str(Path(__file__).parent))
import c02_analysis as c

ETA, P, E, DEG, CAP = 0.88 ** 0.5, 1.0, 2.0, 15.0, 2.0


def plan(p: np.ndarray, dt: float) -> tuple[np.ndarray, np.ndarray]:
    n = len(p)
    cost = np.concatenate([p * dt, -(p - DEG) * dt, np.zeros(n)])
    a_eq = np.zeros((n + 1, 3 * n))
    for t in range(n):
        a_eq[t, 2 * n + t] = 1
        if t:
            a_eq[t, 2 * n + t - 1] = -1
        a_eq[t, t] = -ETA * dt
        a_eq[t, n + t] = dt / ETA
    a_eq[n, 3 * n - 1] = 1
    a_ub = np.zeros((1, 3 * n))
    a_ub[0, n : 2 * n] = dt / ETA
    r = linprog(cost, A_ub=a_ub, b_ub=[CAP * E], A_eq=a_eq, b_eq=np.zeros(n + 1),
                bounds=[(0, P)] * (2 * n) + [(0, E)] * n, method="highs")
    assert r.status == 0, r.message
    return r.x[:n], r.x[n : 2 * n]


def euros(actual: np.ndarray, ch: np.ndarray, dis: np.ndarray, dt: float) -> float:
    return float(np.sum((actual * (dis - ch) - DEG * dis) * dt))


df = c.load()
days = {d: g.sort_values("period") for d, g in df.groupby("day")}
keys = sorted(days)
r15 = r60 = 0.0
for d in keys:
    g = days[d]
    q = g["price"].to_numpy()
    h = g.groupby("hour")["price"].mean().to_numpy()
    r15 += euros(q, *plan(q, 0.25), 0.25)
    r60 += euros(h, *plan(h, 1.0), 1.0)
print(f"D-003 check ({len(keys)} days): per quarter {r15/len(keys):.1f} EUR/day, per hour {r60/len(keys):.1f} EUR/day, gain {100*(r15/r60-1):.1f}%")

tot = {"perfect": 0.0, "yesterday": 0.0, "last_week": 0.0, "mean7": 0.0}
mae = {"yesterday": 0.0, "last_week": 0.0, "mean7": 0.0}
nd = 0
for i, d in enumerate(keys):
    if i < 7:
        continue
    y = days[d]["price"].to_numpy()
    prev = [days[keys[i - k]]["price"].to_numpy() for k in range(1, 8)]
    if any(len(x) != len(y) for x in prev):
        continue
    fc = {"yesterday": prev[0], "last_week": prev[6], "mean7": np.mean(prev, axis=0)}
    tot["perfect"] += euros(y, *plan(y, 0.25), 0.25)
    for k, f in fc.items():
        tot[k] += euros(y, *plan(f, 0.25), 0.25)
        mae[k] += float(np.mean(np.abs(y - f)))
    nd += 1
print(f"D-005 check ({nd} days): perfect {tot['perfect']/nd:.1f} EUR/day")
for k in mae:
    print(f"  {k:10s} MAE {mae[k]/nd:5.1f}  {tot[k]/nd:6.1f} EUR/day  capture {tot[k]/tot['perfect']:.1%}")
