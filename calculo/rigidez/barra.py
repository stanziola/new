import numpy as np
from ..tolerancias import TOL_LONGITUD

def k_local(e, g, a, l, iy, iz, j):
    return (e / l**3) * np.array([
        [ a*l**2,     0,        0,        0,           0,          0,         -a*l**2,     0,        0,        0,           0,          0        ],
        [ 0,          12*iz,    0,        0,           0,          6*l*iz,     0,         -12*iz,    0,        0,           0,          6*l*iz   ],
        [ 0,          0,        12*iy,    0,          -6*l*iy,     0,          0,          0,       -12*iy,    0,          -6*l*iy,     0        ],
        [ 0,          0,        0,        g*j*l**2/e,  0,          0,          0,          0,        0,       -g*j*l**2/e,  0,          0        ],
        [ 0,          0,       -6*l*iy,   0,           4*l**2*iy,  0,          0,          0,        6*l*iy,   0,           2*l**2*iy,  0        ],
        [ 0,          6*l*iz,   0,        0,           0,          4*l**2*iz,  0,         -6*l*iz,   0,        0,           0,          2*l**2*iz],
        [-a*l**2,     0,        0,        0,           0,          0,          a*l**2,     0,        0,        0,           0,          0        ],
        [ 0,         -12*iz,    0,        0,           0,         -6*l*iz,     0,          12*iz,    0,        0,           0,         -6*l*iz   ],
        [ 0,          0,       -12*iy,    0,           6*l*iy,     0,          0,          0,        12*iy,    0,           6*l*iy,     0        ],
        [ 0,          0,        0,       -g*j*l**2/e,  0,          0,          0,          0,        0,        g*j*l**2/e,  0,          0        ],
        [ 0,          0,       -6*l*iy,   0,           2*l**2*iy,  0,          0,          0,        6*l*iy,   0,           4*l**2*iy,  0        ],
        [ 0,          6*l*iz,   0,        0,           0,          2*l**2*iz,  0,         -6*l*iz,   0,        0,           0,          4*l**2*iz],
    ], dtype=float)

def angulos(nodo_i, nodo_f):
    dx = nodo_f[0] - nodo_i[0]
    dy = nodo_f[1] - nodo_i[1]
    dz = nodo_f[2] - nodo_i[2]
    l = np.sqrt(dx**2 + dy**2 + dz**2)
    if l < TOL_LONGITUD:
        raise ValueError("Barra de longitud 0")
    gamma = np.arctan2(dy, dx)
    beta = -np.arctan2(dz, np.sqrt(dx**2 + dy**2))   # negativo por la convención de B
    return beta, gamma, l

def rotacion(alfa, beta, gamma):
    ca, sa = np.cos(alfa), np.sin(alfa)
    cb, sb = np.cos(beta), np.sin(beta)
    cg, sg = np.cos(gamma), np.sin(gamma)

    A = np.array([[1,   0,   0],
                  [0,  ca,  sa],
                  [0, -sa,  ca]])

    B = np.array([[cb, 0, -sb],
                  [0,  1,   0],
                  [sb, 0,  cb]])

    C = np.array([[ cg, sg, 0],
                  [-sg, cg, 0],
                  [  0,  0, 1]])

    return A @ B @ C

def transformacion(r):
    t = np.zeros((12, 12))
    for k in range(4):
        t[3*k:3*k+3, 3*k:3*k+3] = r
    return t

def condensar(k, fef, liberados):
    """Condensación estática de los GDL liberados de una barra (liberaciones: articulaciones en sus extremos).

    liberados: 12 booleanos en el orden de los GDL locales [N, Vy, Vz, T, My, Mz] de i y de j; True = esa
    fuerza vale cero en ese extremo. Con r los GDL que siguen unidos y c los liberados:
        k* = k_rr - k_rc·k_cc⁻¹·k_cr        (y cero en las filas y columnas de c)
        FEF* = FEF_r - k_rc·k_cc⁻¹·FEF_c    (y cero en c)
    Devuelve (k*, FEF*). Sin nada liberado, devuelve k y FEF como llegaron. Es idempotente: condensar un
    FEF* otra vez da lo mismo (FEF*_c ya es cero)."""
    k = np.asarray(k, dtype=float)
    fef = np.zeros(12) if fef is None else np.asarray(fef, dtype=float)
    c = np.flatnonzero(np.asarray(liberados, dtype=bool)) if liberados is not None else np.array([], int)
    if len(c) == 0:
        return k, fef
    r = np.setdiff1d(np.arange(12), c)
    kcc_inv = np.linalg.inv(k[np.ix_(c, c)])
    k_rc = k[np.ix_(r, c)]
    ks = np.zeros_like(k)
    ks[np.ix_(r, r)] = k[np.ix_(r, r)] - k_rc @ kcc_inv @ k[np.ix_(c, r)]
    fs = np.zeros(12)
    fs[r] = fef[r] - k_rc @ kcc_inv @ fef[c]
    return ks, fs

def extremos_liberados(k, fef, liberados, u):
    """Los 12 desplazamientos locales de los extremos de la barra: los de los nodos (u) en los GDL que siguen
    unidos y, en los liberados, u_c = -k_cc⁻¹·(k_cr·u_r + FEF_c)."""
    u = np.array(u, dtype=float)
    c = np.flatnonzero(np.asarray(liberados, dtype=bool)) if liberados is not None else np.array([], int)
    if len(c) == 0:
        return u
    k = np.asarray(k, dtype=float)
    fef = np.zeros(12) if fef is None else np.asarray(fef, dtype=float)
    r = np.setdiff1d(np.arange(12), c)
    u[c] = -np.linalg.solve(k[np.ix_(c, c)], k[np.ix_(c, r)] @ u[r] + fef[c])
    return u

def k_global_barra(e, g, a, iy, iz, j, nodo_i, nodo_f, alfa=0.0, liberados=None):
    beta, gamma, l = angulos(nodo_i, nodo_f)
    r = rotacion(alfa, beta, gamma)
    t = transformacion(r)
    kl = k_local(e, g, a, l, iy, iz, j)
    if liberados is not None and np.any(liberados):
        kl = condensar(kl, None, liberados)[0]
    return t.T @ kl @ t