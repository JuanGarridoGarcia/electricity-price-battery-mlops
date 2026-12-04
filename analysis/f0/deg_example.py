"""Battery duration comparison: euros per MW for 1 h, 2 h and 4 h with degradation."""
import sys
from pathlib import Path
import numpy as np
from scipy.optimize import linprog
sys.path.insert(0, str(Path(__file__).parent))
import c02_analysis as c

df = c.load()
ETA = 0.88 ** 0.5
def plan(p, E, deg, dt=0.25, P=1.0):
    n = len(p); S0 = E / 2
    cost = np.concatenate([p * dt, -(p - deg) * dt, np.zeros(n)])
    A = np.zeros((n + 1, 3 * n)); b = np.zeros(n + 1)
    for t in range(n):
        A[t, 2*n+t] = 1
        if t: A[t, 2*n+t-1] = -1
        else: b[t] = S0
        A[t, t] = -ETA*dt; A[t, n+t] = dt/ETA
    A[n, 3*n-1] = 1; b[n] = S0
    r = linprog(cost, A_eq=A, b_eq=b, bounds=[(0, P)]*(2*n)+[(0, E)]*n, method="highs")
    return r.x[:n], r.x[n:2*n]
days = {d: g.sort_values("period")["price"].to_numpy() for d, g in df.groupby("day")}
keys = sorted(days)
import os; DEG = float(os.environ.get("DEG", "10"))
for E in (2.0,):
    pf = m7 = 0.0; nd = 0; cyc = 0.0
    for i, d in enumerate(keys):
        if i < 7: continue
        y = days[d]; prev = [days[keys[i-k]] for k in range(1, 8)]
        if any(len(x) != len(y) for x in prev): continue
        ch, dis = plan(y, E, DEG); pf += np.sum((y * (dis - ch) - DEG * dis) * 0.25); cyc += dis.sum() * 0.25 / E
        ch, dis = plan(np.mean(prev, axis=0), E, DEG); m7 += np.sum((y * (dis - ch) - DEG * dis) * 0.25)
        nd += 1
    print(f"{E:.0f} h: perfect {pf/nd:6.1f} €/day/MW, media7 {m7/nd:6.1f} €/day/MW, capture {m7/pf:.0%}, perfect per MWh capacity {pf/nd/E:5.1f}, cycles/day {cyc/nd:.2f}")
