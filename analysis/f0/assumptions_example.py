"""Effect of degradation cost and a revenue tax on perfect-foresight battery results."""
import sys
from pathlib import Path
import numpy as np
from scipy.optimize import linprog
sys.path.insert(0, str(Path(__file__).parent))
import c02_analysis as c

df = c.load()
P, E, ETA, S0 = 1.0, 2.0, 0.88 ** 0.5, 1.0
def solve(p, deg, tax, dt=0.25):
    n = len(p)
    # sell revenue taxed: (1-tax)*p*d ; buying cost p*c ; degradation deg per MWh discharged
    cost = np.concatenate([p * dt, -((1 - tax) * p - deg) * dt, np.zeros(n)])
    A = np.zeros((n + 1, 3 * n)); b = np.zeros(n + 1)
    for t in range(n):
        A[t, 2*n+t] = 1
        if t: A[t, 2*n+t-1] = -1
        else: b[t] = S0
        A[t, t] = -ETA*dt; A[t, n+t] = dt/ETA
    A[n, 3*n-1] = 1; b[n] = S0
    r = linprog(cost, A_eq=A, b_eq=b, bounds=[(0, P)]*(2*n)+[(0, E)]*n, method="highs")
    return -r.fun, r.x[n:2*n].sum()*dt / E  # net euros, full cycles
for deg, tax in [(0, 0), (10, 0), (20, 0), (0, 0.07), (10, 0.07)]:
    out = [solve(g.sort_values("period")["price"].to_numpy(), deg, tax) for _, g in df.groupby("day")]
    eur = np.array([o[0] for o in out]); cyc = np.array([o[1] for o in out])
    print(f"deg {deg:>2} €/MWh tax {tax:.0%}: net €/day {eur.mean():6.1f}  cycles/day {cyc.mean():.2f}  days idle {(cyc<0.05).mean():.0%}")

print("C-02 recheck with degradation:")
for deg in (0, 10, 20):
    r15 = r60 = 0.0
    for _, g in df.groupby("day"):
        g = g.sort_values("period")
        r15 += solve(g["price"].to_numpy(), deg, 0)[0]
        r60 += solve(g.groupby("hour")["price"].mean().to_numpy(), deg, 0, dt=1.0)[0]
    print(f"deg {deg}: r15 {r15:.0f} r60 {r60:.0f} gain {100*(r15/r60-1):.1f}%")
