"""Fuerzas internas y deformada a lo largo de una barra. SAGRADO.

Datos: el largo L, las 12 fuerzas de los extremos (las que los nodos ejercen sobre la barra, en ejes
locales, [N, Vy, Vz, T, My, Mz] de i y de j; con cargas en la barra ya incluyen las FEF) y las
cargas de la barra en ejes locales (como en empotramiento.py).

Fuerzas internas en una sección x: equilibrio del tramo de 0 a x. La parte derecha ejerce sobre
la cara positiva (la que mira hacia +x) de la parte izquierda:
    S = −(F_i + cargas entre 0 y x)                       fuerza
    Mc = −(M_i + r_i × F_i + Σ r × cargas)                momento respecto de la sección
con r medido desde la sección. Los diagramas usan la convención clásica de vigas:
    N = Sx       > 0 es tracción
    Vy = −Sy,  Vz = −Sz
    T = Mcx
    Mz = Mcz     > 0 tracciona la fibra −y
    My = −Mcy    > 0 tracciona la fibra −z
Así, en una viga con z hacia arriba (α = 0), My > 0 es el momento positivo: la viga simple con
carga hacia abajo da My = wL²/8 al centro y Vz = wL/2 en el apoyo izquierdo. Y se cumple, en los
dos planos, dM/dx = V (dMz/dx = Vy, dMy/dx = Vz) y dV/dx = q (la carga en el sentido +y o +z).
En una carga puntual hay salto: la sección x = a se evalúa dos veces, justo antes y justo después.
Una carga trapezoidal (lineal de q1 en a a q2 en b) no tiene salto: se evalúa también en a y en b,
donde cambia la pendiente. Su aporte en x es la parte entre a y min(x, b): la resultante ∫q y su
momento ∫(s − x)·e1 × q, que se integran con Gauss de 2 puntos (exacto: los integrandos son de
grado 1 y 2, y 2 puntos integran sin error hasta grado 3).

Deformada (Euler-Bernoulli), en ejes locales, integrando:
    u' = N/EA,  φ' = T/GJ,  v'' = Mz/(E·Iz),  w'' = My/(E·Iy)
u y φ parten del extremo i; v y w usan los desplazamientos de los dos extremos (v(0) = vi y
v(L) = vj), así la curva es la exacta para estas fuerzas y coincide con los nodos.
"""
import numpy as np

NOMBRES = ("N", "Vy", "Vz", "T", "My", "Mz")
# Gauss–Legendre de 2 puntos en [−1, 1]: (posición, peso). Exacto hasta polinomios de grado 3
GAUSS_2 = ((-1 / np.sqrt(3), 1.0), (1 / np.sqrt(3), 1.0))


def secciones(L, cargas, n=41):
    """Puntos x donde evaluar: n puntos parejos; en cada carga puntual o momento, dos (antes y
    después); y en cada trapezoidal, uno en cada extremo (a y b: ahí cambia la pendiente, sin salto).

    Devuelve (x, lado): lado = −1 si la sección queda justo antes de una carga en ese x, +1 si no."""
    xs = [(float(x), 1) for x in np.linspace(0.0, L, n)]
    for tipo, _vector, a in cargas:
        if tipo == "uniforme":
            continue
        if tipo == "trapezoidal":
            xs += [(float(p), 1) for p in a if 0.0 < p < L]
        elif 0.0 < a < L:
            xs += [(float(a), -1), (float(a), 1)]
    xs = sorted(set(xs))
    return np.array([x for x, _ in xs]), np.array([lado for _, lado in xs])


def _e1_cruz(v):
    """e1 × v = (0, −vz, vy), para v de forma (..., 3). Un brazo r = s·e1 va sobre el eje de la barra, así que
    r × v = s·(e1 × v): es lo mismo que np.cross, pero para todas las secciones de una vez."""
    v = np.asarray(v, dtype=float)
    return np.stack([np.zeros_like(v[..., 0]), -v[..., 2], v[..., 1]], axis=-1)


def internas(L, fuerzas, cargas, x=None, lado=None):
    """Fuerzas internas en cada sección: diccionario {"N", "Vy", "Vz", "T", "My", "Mz", "x"}.

    Todas las secciones a la vez (filas de `fuerza` y `momento`), con las mismas operaciones y en el mismo
    orden que sección por sección: da lo mismo, unas 100 veces más rápido (la deformada usa 801 secciones)."""
    if x is None:
        x, lado = secciones(L, cargas)
    x = np.asarray(x, dtype=float)
    lado = np.ones_like(x) if lado is None else np.asarray(lado)
    f = np.asarray(fuerzas, dtype=float)
    fi, mi = f[0:3], f[3:6]
    fuerza = np.tile(fi, (len(x), 1))
    momento = mi + (-x)[:, None] * _e1_cruz(fi)        # r_i = (−x, 0, 0)
    for tipo, vector, a in cargas:
        v = np.asarray(vector, dtype=float)
        if tipo == "uniforme":                         # resultante q·x en el centro del tramo, x/2
            w = v * x[:, None]
            fuerza += w
            momento += (-x / 2)[:, None] * _e1_cruz(w)
            continue
        if tipo == "trapezoidal":                      # la parte de la carga entre a1 y min(x, a2)
            (q1, q2), (a1, a2) = v, a
            fin = np.minimum(x, a2)
            k = fin > a1                               # las secciones a las que ya llegó la carga
            mitad, centro = (fin[k] - a1) / 2, (fin[k] + a1) / 2
            for t, peso in GAUSS_2:
                s = centro + mitad * t
                q = (q1 + (q2 - q1) * (s - a1)[:, None] / (a2 - a1)) * peso * mitad[:, None]
                fuerza[k] += q
                momento[k] += (s - x[k])[:, None] * _e1_cruz(q)
            continue
        k = (a < x) | ((a == x) & (lado > 0))          # las secciones que ya pasaron la carga
        if tipo == "puntual":
            fuerza[k] += v
            momento[k] += (a - x[k])[:, None] * _e1_cruz(v)
        else:                                          # momento concentrado
            momento[k] += v
    S, M = -fuerza, -momento
    return {"x": x, "N": S[:, 0], "Vy": -S[:, 1], "Vz": -S[:, 2],
            "T": M[:, 0], "My": -M[:, 1], "Mz": M[:, 2]}


def _integral(x, y):
    """Integral acumulada por trapecios, desde 0 (vale 0 en x[0])."""
    pasos = np.diff(x) * (y[1:] + y[:-1]) / 2
    return np.concatenate([[0.0], np.cumsum(pasos)])


def deformada(L, fuerzas, cargas, u_local, e, g, a, iy, iz, j, x=None, n_fino=801):
    """Desplazamientos locales a lo largo de la barra: {"x", "u", "v", "w", "phi"}.

    u_local: los 12 desplazamientos locales de los extremos [ui, vi, wi, φxi, φyi, φzi, uj, ...].
    Se integra en una malla fina (n_fino puntos, con las cargas puntuales) para que el error de la
    integración numérica sea despreciable, y se devuelve en los puntos x pedidos."""
    xf, lado = secciones(L, cargas, n_fino)
    d = internas(L, fuerzas, cargas, xf, lado)
    ul = np.asarray(u_local, dtype=float)
    u = ul[0] + _integral(xf, d["N"] / (e * a))
    phi = ul[3] + _integral(xf, d["T"] / (g * j))

    def flecha(curvatura, inicio, fin):
        gx = _integral(xf, _integral(xf, curvatura))
        c = (fin - inicio - gx[-1]) / L
        return inicio + c * xf + gx

    v = flecha(d["Mz"] / (e * iz), ul[1], ul[7])
    w = flecha(d["My"] / (e * iy), ul[2], ul[8])
    x = secciones(L, cargas)[0] if x is None else np.asarray(x, dtype=float)
    return {"x": x, **{k: np.interp(x, xf, y) for k, y in (("u", u), ("v", v), ("w", w), ("phi", phi))}}
