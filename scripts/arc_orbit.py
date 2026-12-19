"""Short-arc J2 or rotating EGM2008 dynamics, signal flight time and analytic range/rate partials.

Inertial axes coincide with ECEF at the input orbit epoch. All units are SI.
The state transition matrix differentiates only the six orbital initial values.
"""
from functools import lru_cache

import numpy as np
from scipy.integrate import solve_ivp

C = 299792458.
OMEGA = 7.292115e-5
W = np.array([[0., -OMEGA, 0.], [OMEGA, 0., 0.], [0., 0., 0.]])
MU, RE, J2 = 3.986004418e14, 6378137., 1.08262668e-3
INERTIAL = np.eye(6)
INERTIAL[3:, :3] = W


def rotation(t):
    """ECEF to inertial at t seconds from the orbit epoch."""
    a = OMEGA * np.asarray(t)
    c, s = np.cos(a), np.sin(a)
    z = np.zeros_like(a)
    return np.stack([c, -s, z, s, c, z, z, z, z+1], axis=-1).reshape(a.shape+(3, 3))


def gravity(p):
    """Monopole plus J2 acceleration and position derivative in inertial axes."""
    r2 = p @ p
    if not np.isfinite(r2) or r2 < RE**2:
        raise ValueError("Invalid orbital radius")
    r = np.sqrt(r2)
    w = 5*p[2]**2/r2
    dw = -2*w*p/r2
    dw[2] += 10*p[2]/r2
    factors = w - np.array([1., 1., 3.])
    q = 1.5 * J2 * RE**2 / r2
    a = -1 + q*factors
    scale = MU/r**3
    gradient = np.diag(a) + q*np.outer(p, dw) - np.outer(p*(3*a+2*q*factors), p)/r2
    return scale*a*p, scale*gradient


MODELS = ("j2", "egm2008_70")


@lru_cache(maxsize=1)
def _backend():
    try:
        import satkit
    except ImportError as exc:
        raise ValueError("egm2008_70 requires satkit==0.25.0") from exc
    return satkit


def force(p, t, model):
    """Return acceleration and its spatial Jacobian in the integration frame."""
    if model == "j2":
        return gravity(p)
    if model != "egm2008_70":
        raise ValueError("Unknown gravity model")
    if not np.isfinite(p).all() or p @ p < RE**2:
        raise ValueError("Invalid orbital radius")
    sk = _backend()
    axes = rotation(t)
    g, gradient = sk.gravity_and_partials(axes.T @ p, degree=70, order=70,
                                          model=sk.gravmodel.egm2008)
    return axes @ g, axes @ gradient @ axes.T


def propagate(initial, end, model="j2"):
    def rhs(t, y):
        a, gradient = force(y[:3], t, model)
        phi = y[6:].reshape(6, 6)
        return np.r_[y[3:6], a, phi[3:].ravel(), (gradient @ phi[:3]).ravel()]

    y = np.r_[INERTIAL @ initial, INERTIAL.ravel()]
    sol = solve_ivp(rhs, (0., end), y, method="DOP853", dense_output=True,
                    rtol=2e-13, atol=1e-11, max_step=20.)
    if not sol.success:
        raise ValueError("Orbit integration failed")
    sol.sol.gravity_model = model
    return sol.sol


def ecef_state(path, seconds):
    y = path(seconds)
    r = rotation(seconds).T
    tx = np.block([[r, np.zeros((3, 3))], [-W @ r, r]])
    return tx @ y[:6], tx @ y[6:].reshape(6, 6)


def dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def geometry(path, seconds, receiver):
    """Return rho, receding d(rho)/dt and Jacobians wrt orbit0 and static site.

    Each row has a separate light time. The implicit derivative includes the
    motion of the satellite during a change of light time, also for Doppler.
    """
    axes = rotation(seconds)
    rx = (axes @ receiver[:, :, None])[:, :, 0]
    vr = rx @ W.T
    tau = np.zeros(len(seconds))
    for _ in range(8):
        if np.any(seconds < tau):
            raise ValueError("Orbit epoch must precede transmission")
        state = path(seconds-tau).T
        baseline = state[:, :3] - rx
        rho = np.linalg.norm(baseline, axis=1)
        if not np.isfinite(rho).all() or np.any(rho < 1):
            raise ValueError("Invalid range geometry")
        if np.max(abs(rho/C-tau)) < 1e-14:
            break
        tau = rho/C
    else:
        raise ValueError("Light time failed to converge")

    u = baseline/rho[:, None]
    v = state[:, 3:6]
    acceleration = np.array([force(p, t, path.gravity_model)[0]
                             for p, t in zip(state[:, :3], seconds-tau)])
    k = 1 + dot(u, v)/C
    rate = dot(u, v-vr)/k
    phi = state[:, 6:].reshape(-1, 6, 6)
    diff = np.concatenate((phi[:, :3], -axes), axis=2)
    dr = np.einsum("ij,ijk->ik", u, diff)/k[:, None]
    du = (diff - (u + v/C)[:, :, None]*dr[:, None, :])/rho[:, None, None]
    scale = 1-rate/C
    dv = np.concatenate((phi[:, 3:]*scale[:, None, None], -W @ axes), axis=2)
    dv -= (scale[:, None]*acceleration/C)[:, :, None]*dr[:, None, :]
    dq = (np.einsum("ij,ijk->ik", v*scale[:, None]-vr, du)
          + np.einsum("ij,ijk->ik", u, dv))/k[:, None]
    return rho, rate, dr, dq
