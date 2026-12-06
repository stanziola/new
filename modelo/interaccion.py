"""Puente entre las secciones del modelo (unidades internas) y el cálculo de interacción (pint).

No es cálculo: solo convierte unidades y llama a calculo/interaccion, donde están las fórmulas.
El cálculo devuelve tonne_force (tonelada métrica) y tonne_force·m; aquí se pasan a kN y kN·m
(× 9.80665), que son las unidades internas del programa.
"""
import math
from dataclasses import astuple, dataclass, field
from functools import lru_cache

import numpy as np

from calculo.interaccion import biaxial, circular
from calculo.interaccion.comun import area_barra, limites_cuantia, propiedades_seccion, ureg

TONF_KN = 9.80665                       # kN por tonelada fuerza métrica (1000 kgf)
KN_M2 = ureg.kilonewton / ureg.meter ** 2


def propiedades(concreto):
    """Propiedades de la sección (el diccionario de calculo.interaccion) desde un Concreto."""
    fc, fy = concreto.fc * KN_M2, concreto.fy * KN_M2
    if concreto.forma == "circular":
        return circular.propiedades_circular(concreto.D * ureg.m, concreto.d * ureg.m,
                                             concreto.nbarras, fc, concreto.barra, fy)
    return propiedades_seccion(concreto.b * ureg.m, concreto.h * ureg.m, concreto.d * ureg.m,
                               concreto.nx, concreto.ny, fc, concreto.barra, fy)


def usada_en_columna(modelo, sid):
    """True si alguna columna (barra vertical) usa la sección sid. El aviso de cuantía es la regla de
    columnas (ACI 318-19 §10.6.1.1 y §18.7.4.1): en vigas no aplica (sus límites, de la etapa 5, son
    otros: §9.6.1.2, §9.3.3.1 y §18.6.3.1)."""
    return any(el.seccion == sid and modelo.es_columna(eid) for eid, el in modelo.elementos.items())


def aviso_cuantia(cuantia, especial):
    """Texto de aviso si la cuantía (%) de una columna se sale de sus límites, o "" si cumple."""
    minima, maxima = limites_cuantia(especial)
    if minima <= cuantia <= maxima:
        return ""
    regla = "pórtico especial, ACI 318-19 §18.7.4.1" if especial else "ACI 318-19 §10.6.1.1"
    return f"fuera de {minima:g} %–{maxima:g} % ({regla})"


@lru_cache(maxsize=None)
def diametro_barra(numero):
    """Diámetro de la barra de refuerzo en m (del área que usa el cálculo de interacción)."""
    return math.sqrt(4 * area_barra(numero).to("m^2").magnitude / math.pi)


def _a_lo_ancho(n, borde, ancho):
    """n posiciones repartidas en el ancho, a `borde` de cada cara (una sola: al centro)."""
    return [borde + i * (ancho - 2 * borde) / (n - 1) for i in range(n)] if n > 1 else [ancho / 2]


def posiciones_barras(c, con_numero=False):
    """Centros de las barras de una sección rectangular, en m, desde la esquina inferior izquierda:
    (a lo ancho b, a lo alto h). Nx barras en las caras de arriba y abajo y dos por cada fila
    intermedia: el mismo arreglo que usa el cálculo (calculo/interaccion/biaxial.py, _barras).
    En una T (con "b" el alma): nx barras abajo, repartidas en el alma, a d del borde inferior, y
    n_sup arriba, a d_superior del borde de arriba, también en el ancho del alma. En una viga, las de
    abajo y las de arriba en sus capas (modelo/concreto.barras_viga).
    con_numero: cada posición lleva también el número de su barra, (x, y, #)."""
    if c.forma == "viga":
        from modelo.concreto import barras_viga
        puntos = barras_viga(c)
    elif c.forma == "T":
        from modelo.concreto import d_superior
        abajo = [(x, c.d, c.barra) for x in _a_lo_ancho(c.nx, min(c.d, c.b / 2), c.b)]
        arriba = []
        if c.n_sup:
            borde = min(d_superior(c), c.b / 2)
            arriba = [(x, c.h - d_superior(c), c.barra_sup) for x in _a_lo_ancho(c.n_sup, borde, c.b)]
        puntos = abajo + arriba
    else:
        xs = _a_lo_ancho(c.nx, c.d, c.b)
        ys = [c.d + j * (c.h - 2 * c.d) / (c.ny - 1) for j in range(c.ny)] if c.ny > 1 else [c.h / 2]
        puntos = [(x, ys[0]) for x in xs] + [(x, ys[-1]) for x in xs]
        puntos += [(x, y) for y in ys[1:-1] for x in (xs[0], xs[-1])]
        puntos = [(x, y, c.barra) for x, y in puntos]
    return puntos if con_numero else [(x, y) for x, y, _n in puntos]


def direccion_momento(my, mz):
    """Dirección (rad) del momento resultante de una barra en el plano de su sección, con los
    momentos My y Mz de la barra (ejes locales): 0 = flexión hacia b (solo Mz) y 90° = flexión hacia h
    (solo My). Es el ángulo que usa curva_direccion.

    Nombres: la sección tiene b en el eje local y, y h en el local z. El cálculo de interacción llama
    x al eje de b e y al de h, y nombra el momento por el eje HACIA el que flexiona: su "My" (Σ F·x,
    hacia b) es el Mz de la barra, y su "Mx" (Σ F·y, hacia h) es el My de la barra. Los signos
    coinciden: Mz > 0 comprime la cara +y local y My > 0, la cara +z local."""
    return math.atan2(my, mz)


def curva_direccion(concreto, sec, direccion):
    """Diagrama para un momento resultante con esa dirección (rad; direccion_momento): arreglos
    (Pn, Mn, φPn, φMn) en kN y kN·m, con Mn = √(My² + Mz²). Es el corte de la superficie contra el
    que se compara un punto Pu–Mu con momento en los dos ejes. En la circular, por simetría, la
    dirección no importa: es su curva de siempre."""
    if concreto.forma == "circular":
        datos = circular.curva_circ(sec, 100)
    else:
        datos = biaxial.curva_direccion(sec, direccion)
    return [np.asarray(d, dtype=float) * TONF_KN for d in datos]


def dentro_del_diagrama(phi_pn, phi_mn, pu, mu, tol=1e-6):
    """True si el punto (Pu, Mu) queda dentro del diagrama de diseño (o en su borde): la curva
    (φPn, φMn) de SU dirección (curva_direccion), cerrada por el eje P. Pu en kN (compresión
    positiva) y Mu, el momento resultante, en kN·m.

    A lo largo de la curva, de la tracción a la compresión, φPn nunca baja (comprobado en
    rectangulares de varias proporciones, en todas las direcciones, y en la circular). Así, la recta
    P = Pu corta la curva una sola vez, y el punto está dentro si Pu está entre el φPn menor (la
    tracción) y el mayor (el techo) y si Mu no pasa del φMn de la curva a esa altura. En el techo,
    que es plano, se toma el mayor φMn. tol es una holgura relativa para los puntos en el borde.

    Es una comparación para el aviso de la pantalla, no la relación demanda/capacidad del diseño
    (etapa 4)."""
    pn = np.asarray(phi_pn, dtype=float)
    mn = np.abs(np.asarray(phi_mn, dtype=float))
    holgura_p, holgura_m = tol * float(np.abs(pn).max()), tol * float(mn.max())
    if not pn.min() - holgura_p <= pu <= pn.max() + holgura_p:
        return False
    pu = min(max(pu, pn.min()), pn.max())               # si se pasó solo por la holgura, al borde
    a, b = pn[:-1], pn[1:]
    corta = (a <= pu) & (pu <= b) & (b > a)              # los tramos que cruzan P = Pu
    cortes = mn[:-1][corta] + (mn[1:][corta] - mn[:-1][corta]) * (pu - a[corta]) / (b[corta] - a[corta])
    en_altura = mn[np.abs(pn - pu) <= holgura_p]         # puntos justo a esa altura (el techo plano)
    capacidad = max(cortes.max(initial=0.0), en_altura.max(initial=0.0))
    return abs(mu) <= capacidad + holgura_m


def superficie_3d(concreto, sec):
    """Superficie de diseño: arreglos X = φMz, Y = φMy (kN·m) y Z = φPn (kN), con los nombres de los
    momentos de la barra (X: flexión hacia b; Y: flexión hacia h; ver direccion_momento). En el
    cálculo, X es su "φMy" e Y su "φMx".

    Rectangular: la superficie biaxial del cálculo. Circular: como es simétrica, la curva de diseño
    girada alrededor del eje P.
    """
    if concreto.forma == "circular":
        _, _, phi_pn, phi_mn = circular.curva_circ(sec, 100)
        giro = np.linspace(0, 2 * np.pi, 73)[:, None]
        X, Y, Z = phi_mn[None, :] * np.cos(giro), phi_mn[None, :] * np.sin(giro), np.tile(phi_pn, (73, 1))
    else:
        X, Y, Z = biaxial.superficie(sec)
    return [np.asarray(d, dtype=float) * TONF_KN for d in (X, Y, Z)]


# ---------------------------------------------------------------- Demanda/capacidad de columnas
_CURVAS = {}            # (datos de la sección, grados) -> (Pn, Mn, φPn, φMn): los cortes ya calculados


def plegada(direccion):
    """La dirección (rad) llevada al primer cuadrante: la sección es doblemente simétrica, así que el
    diagrama es el mismo para ±My y ±Mz."""
    return math.atan2(abs(math.sin(direccion)), abs(math.cos(direccion)))


def grados_de(concreto, my, mz):
    """La dirección de la curva contra la que se revisa un punto con momentos (My, Mz): la de su
    momento, plegada al primer cuadrante y redondeada a 1° (como el aviso de la pestaña Interacción).
    En la circular, o sin momento, da igual: 0 (en la rectangular, sin momento, 90)."""
    if concreto.forma == "circular":
        return 0
    if math.hypot(my, mz) < 1e-9:
        return 90
    return int(round(math.degrees(plegada(direccion_momento(my, mz)))))


def curva_en(concreto, grados):
    """El corte de la superficie de diseño en esa dirección (grados enteros): (Pn, Mn, φPn, φMn) en kN y
    kN·m (curva_direccion). Se guarda por sección y grado: la pestaña Interacción y el D/C de las columnas
    usan los mismos cortes, y una sección que se repite en muchas columnas se calcula una vez."""
    clave = (astuple(concreto), int(grados))
    if clave not in _CURVAS:
        _CURVAS[clave] = curva_direccion(concreto, propiedades(concreto), math.radians(grados))
    return _CURVAS[clave]


def relacion_pm(phi_pn, phi_mn, pu, mu):
    """Demanda/capacidad radial del punto (Pu, Mu) contra el diagrama de diseño de su dirección, como
    ETABS: la distancia del origen al punto entre la distancia del origen al borde del diagrama, sobre la
    misma recta. < 1 adentro, 1 en el borde y > 1 afuera: coincide con dentro_del_diagrama. El borde es
    la curva (φPn, φMn) cerrada por el eje P. Pu en kN (compresión positiva), Mu (el resultante) en kN·m.
    Si la recta corta el borde más de una vez, se toma el corte más cercano al origen (del lado seguro).
    inf si el origen queda fuera del diagrama (una sección que no resiste ni sin carga)."""
    pn = np.asarray(phi_pn, dtype=float)
    mn = np.abs(np.asarray(phi_mn, dtype=float))
    mu = abs(float(mu))
    pu = float(pu)
    if mu <= 1e-9 * max(1.0, float(mn.max())):                    # sobre el eje P: el techo o la tracción
        if pu > 0:
            return pu / pn.max() if pn.max() > 0 else math.inf
        if pu < 0:
            return pu / pn.min() if pn.min() < 0 else math.inf
        return 0.0
    # El borde cerrado: del eje P en la tracción, la curva y de vuelta al eje P en el techo
    m = np.concatenate([[0.0], mn, [0.0]])
    p = np.concatenate([[pn[0]], pn, [pn[-1]]])
    ma, pa, mb, pb = m[:-1], p[:-1], m[1:], p[1:]
    # s·(Mu, Pu) = A + t·(B − A), con s > 0 y 0 ≤ t ≤ 1
    det = -mu * (pb - pa) + pu * (mb - ma)
    con = np.abs(det) > 1e-12 * max(1.0, mu * abs(pu) + mu * mu)
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.where(con, (-ma * (pb - pa) + pa * (mb - ma)) / det, np.nan)
        t = np.where(con, (mu * pa - pu * ma) / det, np.nan)
    validos = con & (t >= -1e-9) & (t <= 1 + 1e-9) & (s > 1e-12)
    if not validos.any():
        return math.inf
    return 1.0 / float(s[validos].min())


@dataclass
class RelacionColumna:
    """El D/C de una columna: cada punto (Demanda, D/C) de las 13 combinaciones en sus extremos (y en el
    tramo, si ahí el momento es mayor)."""
    eid: int
    puntos: list = field(default_factory=list)
    error: str = ""

    @property
    def dc(self):
        return max((r for _p, r in self.puntos), default=0.0)

    @property
    def gobierna(self):
        """La Demanda del mayor D/C (o None)."""
        return max(self.puntos, key=lambda x: x[1])[0] if self.puntos else None

    def de(self, clave):
        """El mayor D/C entre los puntos de esa combinación."""
        return max((r for p, r in self.puntos if p.clave == clave), default=0.0)


def seccion_columna(modelo, eid):
    """El Concreto de la columna eid si tiene diagrama de interacción (rectangular o circular con
    refuerzo y una barra vertical); si no, None."""
    if not modelo.es_columna(eid):
        return None
    sec = modelo.secciones.get(modelo.elementos[eid].seccion)
    c = sec.concreto if sec is not None else None
    if c is None or c.forma not in ("rectangular", "circular"):
        return None
    return c


def columnas_de(modelo):
    """IDs de las columnas con diagrama de interacción (seccion_columna), ordenados."""
    return sorted(eid for eid in modelo.elementos if seccion_columna(modelo, eid) is not None)


def dc_columna_en(modelo, rc, eid, x=None, lado=None):
    """D/C P–M radial a lo largo de la columna eid con los resultados rc (un caso o una combinación):
    (x, D/C) en los puntos de sus diagramas (o en los x dados), cada punto contra el corte de la dirección
    de su momento (curva_en), con Pu = −N. None si la barra no tiene diagrama de interacción. En los
    extremos da lo mismo que relaciones_columnas (que solo mira los extremos y el mayor momento)."""
    c = seccion_columna(modelo, eid)
    if c is None:
        return None
    from calculo.rigidez import diagramas
    from modelo.analisis import geometria
    largo = geometria(modelo, eid)[2]
    f = diagramas.internas(largo, rc.res.fuerzas[eid], rc.cargas_locales.get(eid, []), x, lado)
    dc = [relacion_pm(*curva_en(c, grados_de(c, my, mz))[2:], -n, math.hypot(my, mz))
          for n, my, mz in zip(f["N"], f["My"], f["Mz"])]
    return np.asarray(f["x"], dtype=float), np.asarray(dc, dtype=float)


def relaciones_columnas(modelo, combinados):
    """{ID de columna: RelacionColumna}: el D/C P–M de cada punto Pu–Mu (demandas_columna) de las
    combinaciones dadas ({clave: ResultadoCaso}, las 13 de resistencia), contra el corte de su dirección.
    Son de primer orden: sin esbeltez ni momento mínimo (§6.6.4)."""
    from modelo.analisis import demandas_columna
    salida = {}
    for eid in columnas_de(modelo):
        c = seccion_columna(modelo, eid)
        r = RelacionColumna(eid)
        try:
            for p in demandas_columna(modelo, combinados, eid):
                _pn, _mn, phi_pn, phi_mn = curva_en(c, grados_de(c, p.my, p.mz))
                r.puntos.append((p, relacion_pm(phi_pn, phi_mn, p.p, p.m)))
        except ValueError as e:
            r.error, r.puntos = str(e), []
        salida[eid] = r
    return salida
