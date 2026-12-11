"""Estribos de columnas de concreto reforzado: detallado y confinamiento. SAGRADO.

Fórmulas del ACI 318-19 (páginas del PDF de docs/codigos/). Reciben números y devuelven números, en
unidades internas (m, m², kN, kN/m²); las que vienen en pulgadas o psi se convierten aquí. El cortante
(Vc con Nu, Vs, Av,min y la separación de la Tabla 10.7.6.5.2, que es la de vigas) está en viga.py.

Columnas en general:
- Estribos (§25.7.2.1, p. 501): separación centro a centro ≤ el menor de 16db de la barra longitudinal,
  48db del estribo y la menor dimensión de la columna.
- Diámetro del estribo (§25.7.2.2, p. 501): #3 con barras longitudinales hasta la #10; #4 con la #11 o
  mayores (o paquetes).
- Arreglo (§25.7.2.3, p. 501): cada esquina y una barra de por medio apoyadas en una esquina de estribo
  (≤ 135°), y ninguna barra sin apoyo a más de 6 in libres de una apoyada (eso lo revisa modelo/).
- Cortante biaxial (§22.5.1.10 y 22.5.1.11, p. 404–405): si vu/φvn pasa de 0.5 en las dos direcciones,
  su suma ≤ 1.5.

Columnas de pórticos especiales (§18.7.5, p. 309–311):
- lo ≥ el mayor de la altura de la columna en la cara del nudo, ℓu/6 y 18 in (§18.7.5.1).
- Arreglo (§18.7.5.2): hx ≤ 14 in; si Pu > 0.3Ag·f'c o f'c > 10 000 psi, todas las barras apoyadas y
  hx ≤ 8 in.
- Separación en lo (§18.7.5.3): el menor de la cuarta parte de la menor dimensión, 6db de la barra
  longitudinal más chica en Grado 60 (5db en Grado 80) y so = 4 + (14 − hx)/3 (in, Ec. 18.7.5.3), con
  4 in ≤ so ≤ 6 in.
- Cantidad (§18.7.5.4, Tabla 18.7.5.4, estribos rectilíneos): Ash/(s·bc) ≥ el mayor de
  (a) 0.3(Ag/Ach − 1)·f'c/fyt y (b) 0.09·f'c/fyt; si Pu > 0.3Ag·f'c o f'c > 10 000 psi, también
  (c) 0.2·kf·kn·Pu/(fyt·Ach), con kf = f'c/25 000 + 0.6 ≥ 1 (Ec. 18.7.5.4a, f'c en psi) y
  kn = nl/(nl − 2) (Ec. 18.7.5.4b). fyt ≤ 100 000 psi en el confinamiento (Tabla 20.2.2.4(a)).
- Fuera de lo (§18.7.5.5): s ≤ el menor de 6 in y 6db (Grado 60) o 5db (Grado 80).
- Cortante (§18.7.6, p. 312): Ve con el Mpr de los extremos (eso lo arma modelo/, con el diagrama de
  interacción y 1.25fy); Vc = 0 en lo si el cortante del sismo es al menos la mitad y Pu < Ag·f'c/20.
"""
from calculo.concreto import PSI

PULGADA = 0.0254                     # m
FY_GRADO_60 = 60000 * PSI            # kN/m²
FYT_MAXIMO_CONFINAMIENTO = 100000 * PSI   # Tabla 20.2.2.4(a): confinamiento, fyt ≤ 100 ksi
FC_ALTO = 10000 * PSI                # §18.7.5.2(f) y Tabla 18.7.5.4: f'c > 10 000 psi


def lo_minima(h_mayor, lu):
    """El largo mínimo lo de la zona confinada (m): el mayor de la altura de la columna en la cara, ℓu/6 y
    18 in (§18.7.5.1)."""
    return max(h_mayor, lu / 6, 18 * PULGADA)


def so(hx):
    """so = 4 + (14 − hx)/3 (Ec. 18.7.5.3), en pulgadas, entre 4 y 6 in; hx y so en m."""
    hx_in = hx / PULGADA
    return min(6.0, max(4.0, 4 + (14 - hx_in) / 3)) * PULGADA


def _veces_db(fy):
    """6 en Grado 60 (o menos) y 5 en Grado 80 (§18.7.5.3 y 18.7.5.5)."""
    return 6 if fy <= FY_GRADO_60 * (1 + 1e-6) else 5


def s_maxima_confinada(b_menor, db_long, fy, hx):
    """{qué: s (m)} de §18.7.5.3, en la zona lo: un cuarto de la menor dimensión, 6db (5db en Grado 80) de
    la barra longitudinal más chica y so."""
    return {"b/4": b_menor / 4, f"{_veces_db(fy)}db": _veces_db(fy) * db_long, "so": so(hx)}


def s_maxima_fuera(db_long, fy):
    """{qué: s (m)} de §18.7.5.5, fuera de lo: 6 in y 6db (5db en Grado 80)."""
    return {"6 in": 6 * PULGADA, f"{_veces_db(fy)}db": _veces_db(fy) * db_long}


def s_maxima_amarres(db_long, db_estribo, b_menor):
    """{qué: s (m)} de §25.7.2.1(b): 16db de la barra longitudinal, 48db del estribo y la menor dimensión."""
    return {"16db": 16 * db_long, "48db estribo": 48 * db_estribo, "menor dimensión": b_menor}


def estribo_minimo(barra_long):
    """El número de estribo mínimo (§25.7.2.2): #3 con barras hasta la #10 y #4 con la #11 o mayores."""
    return 3 if barra_long <= 10 else 4


def kf(fc):
    """kf = f'c/25 000 + 0.6 ≥ 1 (Ec. 18.7.5.4a, f'c en psi)."""
    return max(1.0, fc / PSI / 25000 + 0.6)


def kn(nl):
    """kn = nl/(nl − 2) (Ec. 18.7.5.4b): nl, las barras de la periferia apoyadas por una esquina de
    estribo o un gancho sísmico."""
    return nl / (nl - 2)


def ash_por_s(fc, fyt, ag, ach, bc, pu, nl):
    """(Ash/s requerido en m²/m, {"a": …, "b": …, "c": …}) de la Tabla 18.7.5.4 con estribos rectilíneos,
    para el lado del núcleo bc (m, a los bordes de afuera de los estribos). ag y ach en m², pu en kN
    (compresión positiva), nl las barras apoyadas. (c) solo si Pu > 0.3Ag·f'c o f'c > 10 000 psi.
    fyt ≤ 100 ksi."""
    fyt = min(fyt, FYT_MAXIMO_CONFINAMIENTO)
    partes = {"a": 0.3 * (ag / ach - 1) * fc / fyt * bc, "b": 0.09 * fc / fyt * bc}
    if pu > 0.3 * ag * fc or fc > FC_ALTO:
        partes["c"] = 0.2 * kf(fc) * kn(nl) * pu / (fyt * ach) * bc
    return max(partes.values()), partes


def interaccion_biaxial(r_y, r_z):
    """(cumple, suma) de §22.5.1.10–11: r = vu/φvn en cada dirección. Si alguna es ≤ 0.5 se puede ignorar
    la interacción (cumple si las dos ≤ 1); si no, r_y + r_z ≤ 1.5."""
    if r_y <= 0.5 or r_z <= 0.5:
        return max(r_y, r_z) <= 1.0, r_y + r_z
    return r_y + r_z <= 1.5, r_y + r_z
