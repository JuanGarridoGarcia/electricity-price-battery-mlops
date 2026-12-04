"""Daily cycle cap: euros with perfect foresight and with the 'media 7' forecast (2 h, empty at midnight)."""
import sys
from pathlib import Path
import numpy as np
from scipy.optimize import linprog
sys.path.insert(0, str(Path(__file__).parent))
import c02_analysis as c

df = c.load()
ETA, P, E, DEG, DT = 0.88 ** 0.5, 1.0, 2.0, 15.0, 0.25

def plan(p, cap):
    n = len(p)
    cost = np.concatenate([p * DT, -(p - DEG) * DT, np.zeros(n)])
    A = np.zeros((n + 1, 3 * n)); b = np.zeros(n + 1)
    for t in range(n):
        A[t, 2*n+t] = 1
        if t: A[t, 2*n+t-1] = -1
        A[t, t] = -ETA*DT; A[t, n+t] = DT/ETA
    A[n, 3*n-1] = 1
    A_ub = b_ub = None
    if cap is not None:
        A_ub = np.zeros((1, 3*n)); A_ub[0, n:2*n] = DT / ETA; b_ub = [cap * E]
    r = linprog(cost, A_ub=A_ub, b_ub=b_ub, A_eq=A, b_eq=b, bounds=[(0, P)]*(2*n)+[(0, E)]*n, method="highs")
    return r.x[:n], r.x[n:2*n]

days = {d: g.sort_values("period")["price"].to_numpy() for d, g in df.groupby("day")}
keys = sorted(days)
for cap in (None, 2.0, 1.5, 1.0):
    pf = m7 = 0.0; nd = 0; cyc = []
    for i, d in enumerate(keys):
        if i < 7: continue
        y = days[d]; prev = [days[keys[i-k]] for k in range(1, 8)]
        if any(len(x) != len(y) for x in prev): continue
        ch, dis = plan(y, cap); pf += np.sum((y * (dis - ch) - DEG * dis) * DT); cyc.append(dis.sum()*DT/ETA/E)
        ch, dis = plan(np.mean(prev, axis=0), cap); m7 += np.sum((y * (dis - ch) - DEG * dis) * DT)
        nd += 1
    cyc = np.array(cyc)
    print(f"cap {cap}: perfect {pf/nd:.1f} €/day, media7 {m7/nd:.1f} €/day, capture {m7/pf:.1%}, cycles mean {cyc.mean():.2f} max {cyc.max():.2f}, per year {365*cyc.mean():.0f}")
