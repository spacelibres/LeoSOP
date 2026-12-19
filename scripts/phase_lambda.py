"""LAMBDA integer least squares for short GNSS-style phase arcs.

See Teunissen (1995), doi:10.1007/BF00863419, and Chang, Yang & Zhou
(2005), doi:10.1007/s00190-005-0004-x. Two best candidates are required.
"""
import math

import numpy as np


def factors(q):
    # Q = L.T diag(D) L with a unit lower triangle.
    root = np.linalg.cholesky(q[::-1, ::-1])[::-1, ::-1].T
    diag = np.diag(root)
    return root/diag[:, None], diag**2


def reduce_ambiguities(cov):
    """Integer Gauss transformations and adjacent ambiguity permutations."""
    n = len(cov)
    transform = np.eye(n, dtype=int).astype(object)
    lower, d = factors(cov)
    j = n-2
    steps = 0
    while j >= 0:
        steps += 1
        if steps > 10000:
            raise ValueError("Ambiguity reduction limit")
        for i in range(j+1, n):
            mu = round(float(lower[i, j]))
            if mu:
                lower[i:, j] -= mu*lower[i:, i]
                transform[:, j] -= mu*transform[:, i]
        if d[j]+lower[j+1, j]**2*d[j+1] < d[j+1]*(1-1e-12):
            transform[:, [j, j+1]] = transform[:, [j+1, j]]
            # Short receiver arcs only. Refactor after a permutation to keep
            # the stochastic model explicit rather than updating it in place.
            z = np.asarray(transform, dtype=float)
            lower, d = factors(z.T @ cov @ z)
            j = n-2
        else:
            j -= 1
    return np.asarray(transform, dtype=float), lower, d


def candidates(cycles, covariance, *, max_nodes=50000):
    """Two integer vectors and squared distances. Never return a partial search."""
    a = np.asarray(cycles, dtype=float)
    q = np.asarray(covariance, dtype=float)
    if (a.ndim != 1 or not 1 <= len(a) <= 48 or q.shape != (len(a), len(a))
            or not np.isfinite(q).all() or not np.isfinite(a).all()
            or not np.allclose(q, q.T, rtol=1e-10, atol=1e-14)):
        raise ValueError("Invalid ambiguity vector or covariance")
    z, lower, d = reduce_ambiguities((q+q.T)/2)
    if not np.isfinite(d).all() or np.linalg.cond(z) > 1e9:
        raise ValueError("Ill-conditioned ambiguity transformation")
    # Subtract whole cycles before transforming long carrier counts.
    origin = np.rint(a)
    target = z.T @ (a-origin)
    eta = np.zeros_like(a)
    trial = np.zeros_like(a)
    best = []
    nodes = 0

    def search(i, cost):
        nonlocal nodes
        center = target[i]+eta[i+1:] @ lower[i+1:, i]
        nearest = round(float(center))
        sign = 1 if center >= nearest else -1
        k = 0
        while True:
            # Visit successively more distant integer cycles on both sides.
            offset = ((k+1)//2)*sign*(1 if k % 2 else -1)
            trial[i] = nearest+offset
            eta[i] = trial[i]-center
            total = cost + eta[i]**2/d[i]
            if len(best) == 2 and total >= best[-1][0]:
                break
            nodes += 1
            if nodes > max_nodes:
                raise ValueError("Ambiguity search exhausted its budget")
            if i:
                search(i-1, total)
            else:
                best.append((float(total), trial.copy()))
                best.sort(key=lambda pair: pair[0])
                del best[2:]
            k += 1

    search(len(a)-1, 0.)
    solutions = []
    for cost, transformed in best:
        delta = np.rint(np.linalg.solve(z.T, transformed))
        if not np.array_equal(z.T @ delta, transformed):
            raise ValueError("Non-integral ambiguity back transformation")
        integer = delta+origin
        check = float((a-integer) @ np.linalg.solve(q, a-integer))
        if not math.isclose(cost, check, rel_tol=1e-6, abs_tol=1e-7):
            raise ValueError("Unstable ambiguity score")
        solutions.append([int(x) for x in integer])
    probability = math.prod(math.erf(.5/math.sqrt(2*v)) for v in d)
    return dict(candidates=solutions, distances=[c for c, _ in best],
                bootstrap_success=probability, nodes=nodes)
