"""Hand-calculable battery cases for docs/battery.md, solved with the reference battery LP."""
import numpy as np
from scipy.optimize import linprog
ETA, P, E, DEG, DT, CAP = 0.88 ** 0.5, 1.0, 2.0, 15.0, 0.25, 2.0
def solve(p):
    n = len(p)
    cost = np.concatenate([p * DT, -(p - DEG) * DT, np.zeros(n)])
    A = np.zeros((n + 1, 3 * n)); b = np.zeros(n + 1)
    for t in range(n):
        A[t, 2*n+t] = 1
        if t: A[t, 2*n+t-1] = -1
        A[t, t] = -ETA*DT; A[t, n+t] = DT/ETA
    A[n, 3*n-1] = 1
    A_ub = np.zeros((1, 3*n)); A_ub[0, n:2*n] = DT / ETA
    r = linprog(cost, A_ub=A_ub, b_ub=[CAP*E], A_eq=A, b_eq=b, bounds=[(0, P)]*(2*n)+[(0, E)]*n, method="highs")
    c, d = r.x[:n], r.x[n:2*n]
    return -r.fun, c.sum()*DT, d.sum()*DT
def blocks(*vals):
    k = 96 // len(vals); return np.concatenate([np.full(k, v, float) for v in vals])
cases = {
    "flat 50": blocks(50),
    "10 then 100": blocks(10, 100),
    "50 then 60": blocks(50, 60),
    "-10 then 30": blocks(-10, 30),
    "10 then 26": blocks(10, 26),
    "10 then 27": blocks(10, 27),
    "10/100 x3 (4 h blocks)": blocks(10, 100, 10, 100, 10, 100),
}
for k, p in cases.items():
    eur, buy, sell = solve(p)
    print(f"{k:24s} euros {eur:8.2f}  bought {buy:.3f} MWh  sold {sell:.3f} MWh")
print("eta one-way", ETA, "grid energy to fill", E/ETA, "delivered from full", E*ETA)
