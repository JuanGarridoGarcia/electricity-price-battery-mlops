"""State-of-charge rules: daily 50 % start/end versus one continuous optimisation, and cycles per day."""
import sys
from pathlib import Path
import numpy as np
import scipy.sparse as sp
from scipy.optimize import linprog
sys.path.insert(0, str(Path(__file__).parent))
import c02_analysis as c

df = c.load().sort_values(["day", "period"])
ETA, P, E, DEG, DT = 0.88 ** 0.5, 1.0, 2.0, 15.0, 0.25

def solve(p, s0, s_end):
    n = len(p)
    cost = np.concatenate([p * DT, -(p - DEG) * DT, np.zeros(n)])
    rows, cols, vals = [], [], []
    for t in range(n):
        rows += [t, t, t]; cols += [2*n+t, t, n+t]; vals += [1.0, -ETA*DT, DT/ETA]
        if t: rows.append(t); cols.append(2*n+t-1); vals.append(-1.0)
    b = np.zeros(n); b[0] = s0
    A = sp.csr_matrix((vals, (rows, cols)), shape=(n, 3*n))
    bounds = [(0, P)]*(2*n) + [(0, E)]*(n-1) + [((s_end, s_end) if s_end is not None else (0, E))]
    r = linprog(cost, A_eq=A, b_eq=b, bounds=bounds, method="highs")
    assert r.status == 0, r.message
    d = r.x[n:2*n]
    return -r.fun, d

daily, cyc = 0.0, []
for _, g in df.groupby("day"):
    v, d = solve(g["price"].to_numpy(), E/2, E/2); daily += v; cyc.append(d.sum()*DT/E)
cont, _ = solve(df["price"].to_numpy(), E/2, E/2)
cyc = np.array(cyc); nd = len(cyc)
print(f"days {nd}; daily 50% rule: {daily/nd:.1f} €/day; continuous: {cont/nd:.1f} €/day; gap {100*(cont/daily-1):.1f}%")
print(f"cycles/day mean {cyc.mean():.2f}, p95 {np.percentile(cyc,95):.2f}, max {cyc.max():.2f}, share > 2: {(cyc>2).mean():.1%}, share > 1.5: {(cyc>1.5).mean():.1%}")
for s in (0.0, 0.25, 0.75, 1.0):
    tot = sum(solve(g["price"].to_numpy(), E*s, E*s)[0] for _, g in df.groupby("day"))
    print(f"daily rule with start/end at {s:.0%}: {tot/nd:.1f} €/day")
