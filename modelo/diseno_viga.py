"""Diseño de las vigas de concreto del modelo 3D: flexión, cortante, corte de los bastones y deflexión por
carga muerta, como la hoja de SMath del usuario (respaldo/VIGAS.sm), y la relación demanda/capacidad (D/C)
de vigas y columnas para pintarlas.

No es cálculo: junta los resultados del análisis (modelo/analisis.py) y llama a las fórmulas de
calculo/diseno/viga.py; las comparaciones (cumple o no) y sus textos viven aquí. ACI 318-19, páginas
del PDF de docs/codigos/.

Qué se diseña: las barras que no son columnas (no verticales) con una sección de **viga** de concreto
(forma "viga", modelo/concreto.py). Una rectangular de columna o una T no se diseñan aquí.

1. Caras (§9.4.2.1 y §9.4.3.1, p. 132): en cada extremo, la mitad del ancho de la columna que llega al
   nodo, en la dirección de la viga (sin columna, la cara es el nodo). ℓn = L − las dos mitades.
2. Demanda: las 13 combinaciones de resistencia (combinaciones.aplicables), por superposición, con My
   y Vz locales (h va en z local: vale con cualquier giro α), en los puntos entre las caras (con los
   bordes de las zonas de estribos y los cortes de los bastones): su envolvente (el mayor y el menor My y
   el mayor |Vz| en cada punto, con su combinación).
3. Capacidad en escalón (acero por partes, diciembre de 2026): en cada punto, las barras que hay ahí (las
   corridas y los bastones que llegan: modelo/concreto.barras_en), con dt (la capa de afuera) y d (el
   centroide), sin acero en compresión. El D/C de flexión es el mayor Mu/φMn a lo largo de la viga; Mu+ y
   Mu− son los del punto que manda. Cortante: Vc de la Tabla 22.5.5.1 (con Av ≥ Av,min, el mayor de (a) y
   (b); sin, la (c)), Vs = Av·fyt·d/s con Av = ramas × área del estribo y fyt ≤ 60 ksi (Tabla
   20.2.2.4(a)), φVn = 0.75·(Vc + Vs), en cada zona de estribos (modelo/concreto.zonas_viga) con el menor d
   y la menor As de arriba que hay en ella. Cada zona dice la **separación máxima permitida** (la menor de
   la que pide Vu, la Tabla 9.7.6.2.2, la de Av,min y, en pórtico especial, §18.6.4.4 y §18.6.4.6) y qué la
   manda; con zonas, el largo de la zona de extremos que hace falta (hasta donde |Vu| baja a φVn del
   centro).
4. Bastones (§9.7.3, p. 142–146): el **largo necesario** de cada uno: desde la cara hasta donde las
   corridas ya alcanzan, más el mayor de d y 12db (§9.7.3.3), y al menos ℓd (§25.4.2.4) desde el punto de
   mayor esfuerzo (la cara arriba; el mayor momento abajo); cuántos hacen falta; el corte en zona de
   tracción con Vu ≤ ⅔φVn (§9.7.3.5(a)); las corridas de arriba ≥ ⅓ del acero del apoyo (§9.7.3.8.4) y las
   de abajo ≥ ¼ (⅓ en una viga simple) del de abajo (§9.7.3.8.1 y §9.7.3.8.2).
5. Pórtico especial (Modelo.portico_especial): ρ ≤ 0.025 (0.02 en Grado 80) y As ≥ As,min de las corridas
   (§18.6.3.1), Mn+ en la cara ≥ Mn−/2 y en toda sección ≥ ¼ del mayor de las caras (§18.6.3.2), la zona de
   extremos ≥ 2h (§18.6.4.1(a)) con s ≤ d/4, 6 in y 6db (5db en Grado 80, §18.6.4.4) y afuera s ≤ d/2
   (§18.6.4.6). No el Ve por capacidad (§18.6.5) ni el apoyo lateral de §18.6.4.2 (decisiones del usuario).
6. Deflexión por carga muerta (como la hoja): Ma = el mayor momento positivo de la carga muerta (D)
   entre las caras, con las fuerzas del análisis de siempre; Ie de la Tabla 24.2.3.5 con Icr de las
   barras de abajo donde está Ma, a media luz (§24.2.3.7, p. 459). El modelo se vuelve a resolver con
   Ie/Ig en cada viga diseñada (las demás barras con Ig) y Δ_D se mide desde la cuerda entre los extremos
   de la viga. λΔ = ξ/(1 + 50ρ') (Ec. 24.2.4.1.1) con ξ = 2 y ρ' de las barras de arriba a media luz (en
   b·d+). λΔ·Δ_D ≤ ℓn/480 si sostiene elementos que se dañan, o ℓn/240 (Modelo.vigas_fragiles; Tabla
   24.2.2). Además, recomendada: la ΔL inmediata (D + L con su Ie, menos D) contra ℓn/360.
7. D/C: flexión = el mayor Mu/φMn a lo largo de la viga (con la capacidad de cada punto: phi_mn_en);
   cortante = Vu/φVn (con zonas, el mayor de las zonas; a lo largo de la viga, con el φVn de cada punto:
   phi_vn_en).
"""
import math
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from calculo.diseno import viga as formulas
from calculo.rigidez import diagramas
from modelo import combinaciones as comb
from modelo import concreto as cc
from modelo.analisis import ModeloAgrietado, analizar_con_inercias, combinar, desplazamientos_globales, geometria
from modelo.comprobaciones import Lista, Valor
from modelo.estructura import Combinacion

FYT_MAXIMO_CORTANTE = 60 * cc.KSI      # Tabla 20.2.2.4(a) (p. 378): fyt para el cortante, como mucho 60 ksi
XI_LARGO_PLAZO = formulas.XI[60]       # ξ = 2: carga sostenida 5 años o más (Tabla 24.2.4.1.3)
PUNTOS_DEFLEXION = 41                  # puntos a lo largo de la viga para buscar la deflexión máxima
N_FINO = 201                           # puntos de la integración de la deflexión (diagramas.deformada)
CAPAS_MAXIMAS = 2                      # la hoja del usuario pide a lo más 2 capas de barras
FACTOR_MPR = 1.25                      # Mpr: con 1.25fy y φ = 1 (ACI 318-19 §2.2, Mpr; §18.6.5.1, p. 305)
APOYO_LATERAL_LIBRE = 6 * formulas.PULGADA     # §25.7.2.3(b) (p. 501): a no más de 6 in libres de una apoyada
APOYO_LATERAL_SEPARACION = 14 * formulas.PULGADA   # §18.6.4.2 (p. 304): las apoyadas, a no más de 14 in
NOMBRE_VE = "Ve (Mpr, §18.6.5)"
MUERTA = Combinacion("Carga muerta (D)", {"D": 1.0})
MUERTA_VIVA = Combinacion("D + L (servicio)", {"D": 1.0, "L": 1.0})
PULGADA = formulas.PULGADA


@dataclass
class ZonaCortante:
    """Una zona de estribos de una viga: "extremos" (los dos tramos de la zona de extremos, uno desde cada
    cara), "centro", o "" (toda la viga, con estribos uniformes o sin estribos), con su capacidad, su Vu y la
    separación máxima que se permite en ella (s_maxima, y qué la manda)."""
    zona: str
    tramos: list                       # [(x0, x1)], m desde el nodo i
    s: float                           # separación de sus estribos (0 sin estribos)
    vc: float = 0.0
    ecuacion_vc: str = ""
    vs: float = 0.0
    phi_vn: float = 0.0
    s_requerida: float = math.inf
    s_maxima: float = math.inf         # la menor de las separaciones que se permiten (m)
    manda: str = ""                    # qué da s_maxima: "Vu", "Tabla 9.7.6.2.2 (d/2)", "§18.6.4.4 (6db)"…
    d: float = 0.0                     # el d de cortante de la zona
    area: float = 0.0                  # el As de arriba de la zona (ρw de Vc)
    vu: Valor = field(default_factory=Valor)

    def contiene(self, x, tol=1e-9):
        """Máscara de los puntos x que caen en la zona (los bordes, en las dos zonas que separan)."""
        x = np.asarray(x, dtype=float)
        return np.logical_or.reduce([(x >= a - tol) & (x <= b + tol) for a, b in self.tramos])


@dataclass
class Necesario:
    """Lo que hace falta de un grupo de bastones (arriba en i o en j, o abajo): cuántos (None si ni con dos
    capas alcanza) y su largo (desde la cara, o el total centrado abajo; 0 si no hacen falta), con lo que
    manda; cruza: las corridas no alcanzan hasta el otro lado (los bastones se juntan: más corridas)."""
    cantidad: object = 0
    largo: float = 0.0
    manda: str = ""
    cruza: bool = False
    corte: float = math.nan            # dónde ya no hacen falta (m desde el nodo i; abajo, el primero de dos)
    presentes: int = 0                 # los bastones que hay ahí (arriba, también los del otro apoyo que llegan)


@dataclass
class DisenoViga:
    """El diseño de una viga: caras, demandas con su combinación, capacidades, deflexión y comprobaciones."""
    eid: int
    concreto: object
    largo: float = 0.0
    xi: float = 0.0                    # la cara del nodo i (m desde el nodo i)
    xj: float = 0.0                    # la cara del nodo j (m desde el nodo i)
    flexion_pos: object = None         # calculo.diseno.viga.Flexion en el punto que manda (+)
    flexion_neg: object = None         # y en el que manda (−)
    d_cortante: float = 0.0
    vc: float = 0.0
    ecuacion_vc: str = ""
    vs: float = 0.0
    phi_vn: float = 0.0
    s_requerida: float = math.inf
    mu_pos: Valor = field(default_factory=Valor)  # Mu+ del punto que manda (el mayor Mu+/φMn+)
    mu_neg: Valor = field(default_factory=Valor)  # Mu− del punto que manda
    mu_neg_i: Valor = field(default_factory=Valor)   # Mu− en la cara i
    mu_neg_j: Valor = field(default_factory=Valor)   # Mu− en la cara j
    mu_pos_max: Valor = field(default_factory=Valor)  # el mayor Mu+ de la viga
    vu: Valor = field(default_factory=Valor)
    pu: Valor = field(default_factory=Valor)      # la mayor compresión (kN; −N)
    mz: Valor = field(default_factory=Valor)      # el mayor |Mz| (flexión hacia b: no se diseña)
    ma: Valor = field(default_factory=Valor)      # Ma de la carga muerta (D)
    ma_l: float = 0.0                             # Ma de D + L
    ig: float = 0.0
    icr: float = 0.0
    mcr: float = 0.0
    ie: float = 0.0                    # con Ma de D
    ie_l: float = 0.0                  # con Ma de D + L
    delta_d: float = 0.0               # Δ inmediata por D, con Ie (m, hacia abajo, desde la cuerda)
    delta_dl: float = 0.0              # Δ inmediata por D + L, con su Ie
    lambda_d: float = 0.0
    rho_prima: float = 0.0
    condicion: str = ""                # la de la Tabla 9.3.1.1: "simple", "un_extremo", "ambos" o "voladizo"
    zonas: list = field(default_factory=list)            # [ZonaCortante]: una (uniforme) o extremos y centro
    zona_necesaria: float = 0.0        # con zonas: el largo de la zona de extremos que hace falta (m)
    zona_minima: float = 0.0           # el largo de la zona de extremos que se pide (el anterior, y 2h en SMF)
    cortes: dict = field(default_factory=dict)           # dónde terminan los bastones (cc.cortes_bastones)
    necesarios: dict = field(default_factory=dict)       # {"i", "j", "inf": Necesario}
    comprobaciones: list = field(default_factory=list)
    error: str = ""
    x: object = field(default=None, repr=False)          # los puntos entre las caras donde se evalúa
    lado: object = field(default=None, repr=False)
    my_max: object = field(default=None, repr=False)     # envolvente de las 13 en x: el mayor My
    my_min: object = field(default=None, repr=False)     # el menor My
    v_max: object = field(default=None, repr=False)      # el mayor |Vz|
    v_grav: object = field(default=None, repr=False)     # Vz de (1.2 + 0.2SDS)D + L como viga simple entre caras
    v_diseno: object = field(default=None, repr=False)   # el cortante de diseño: v_max o, en SMF, max(v_max, Ve)
    v_ve: object = field(default=None, repr=False)       # Ve(x) por capacidad (SMF), o None
    mpr: dict = field(default_factory=dict)              # {"i+", "i−", "j+", "j−": Mpr} (kN·m), en SMF
    ve_sismo: tuple = (0.0, 0.0)                         # (Mpr−i + Mpr+j)/ℓn y (Mpr+i + Mpr−j)/ℓn (kN)
    ve: Valor = field(default_factory=Valor)             # el mayor Ve(x) (en una cara)
    vc_cero: bool = False                                # Vc = 0 en la zona de extremos (§18.6.5.2)
    entre_columnas: bool = True                          # con columna en los dos nodos (si no, sin Ve)
    motivo_vc: str = ""                                  # por qué sí o por qué no
    nombres: dict = field(default_factory=dict, repr=False)   # {"max"|"min"|"v": [combinación en cada x]}
    capacidad_pos: dict = field(default_factory=dict, repr=False)  # {barras abajo: Flexion}
    capacidad_neg: dict = field(default_factory=dict, repr=False)  # {barras arriba: Flexion}

    @property
    def ln(self):
        return self.xj - self.xi

    @property
    def delta_l(self):
        """ΔL inmediata = Δ(D + L) − Δ(D), cada una con su Ie (m)."""
        return max(0.0, self.delta_dl - self.delta_d)

    @property
    def delta_largo(self):
        """λΔ·Δ_D: la deflexión diferida por la carga muerta (m), la de la hoja."""
        return self.lambda_d * self.delta_d

    @property
    def dc_flexion(self):
        if self.error:
            return math.nan
        return max(_cociente(self.mu_pos.valor, self.flexion_pos.phi_mn),
                   _cociente(self.mu_neg.valor, self.flexion_neg.phi_mn))

    @property
    def dc_cortante(self):
        if self.error:
            return math.nan
        if not self.zonas:
            return _cociente(self.vu.valor, self.phi_vn)
        return max(_cociente(z.vu.valor, z.phi_vn) for z in self.zonas)

    def barras_en(self, x):
        """(abajo, arriba) en cada x (arreglos): las barras que hay ahí; dentro de la columna, las de la cara."""
        x = np.clip(np.atleast_1d(np.asarray(x, dtype=float)), self.xi, self.xj)
        pares = [cc.barras_en(self.concreto, float(v), self.xi, self.xj, self.cortes) for v in x]
        return np.array([p[0] for p in pares], dtype=int), np.array([p[1] for p in pares], dtype=int)

    def mas_barras(self, arriba):
        """La mayor cantidad de barras de abajo (o de arriba) que hay en algún punto de la viga (con las caras)."""
        abajo, arr = self.barras_en(self.x)
        return int((arr if arriba else abajo).max())

    def phi_mn_en(self, x):
        """(φMn+, φMn−) en los puntos x (m desde el nodo i), con las barras que hay en cada uno."""
        abajo, arriba = self.barras_en(x)
        return (np.array([self.capacidad_pos[n].phi_mn for n in abajo]),
                np.array([self.capacidad_neg[n].phi_mn for n in arriba]))

    def phi_vn_en(self, x):
        """φVn en los puntos x (m desde el nodo i): el de su zona de estribos; en el borde entre dos zonas,
        el menor, y fuera de las caras (dentro de la columna), el de la cara."""
        x = np.clip(np.asarray(x, dtype=float), self.xi, self.xj)
        if not self.zonas:
            return np.full(x.shape, self.phi_vn)
        phi = np.full(x.shape, np.inf)
        for z in self.zonas:
            phi = np.where(z.contiene(x), np.minimum(phi, z.phi_vn), phi)
        return phi


def _cociente(demanda, capacidad):
    if demanda <= 0:
        return 0.0
    return demanda / capacidad if capacidad > 0 else math.inf


# ---------------------------------------------------------------- Qué y dónde
def seccion_viga(modelo, eid):
    """El Concreto de la sección de viga de la barra, o None si no es una viga que se diseña aquí."""
    if eid not in modelo.elementos or modelo.es_columna(eid):
        return None
    el = modelo.elementos[eid]
    sec = modelo.secciones.get(el.seccion)
    mat = modelo.materiales.get(sec.material) if sec is not None else None
    if sec is None or sec.concreto is None or sec.concreto.forma != "viga" or mat is None or mat.fc is None:
        return None
    return sec.concreto


def vigas_de(modelo):
    """IDs de las barras que se diseñan como vigas (seccion_viga), ordenados."""
    return sorted(eid for eid in modelo.elementos if seccion_viga(modelo, eid) is not None)


def _horizontal(modelo, eid):
    """La dirección horizontal de la barra (unitaria), o None si es vertical."""
    r, _t, _l = geometria(modelo, eid)
    eje = np.array(r[0], dtype=float)
    eje[2] = 0.0
    n = float(np.linalg.norm(eje))
    return eje / n if n > 1e-9 else None


def _ancho_columna(modelo, eid_col, n):
    """Ancho de la columna eid_col en la dirección horizontal n (m), de su sección y su giro α."""
    from modelo.losas import ancho_en_planta
    return ancho_en_planta(modelo, eid_col, n)


def caras(modelo, eid):
    """(xi, xj): las caras de los apoyos medidas desde el nodo i. xi es la mitad del ancho de la columna
    que llega al nodo i en la dirección de la viga (la mayor, si llegan dos: la de abajo y la de arriba) y
    xj = L − lo mismo en el nodo j. Sin columna, la cara es el nodo. Si las columnas son tan anchas que
    las caras quedan a menos de L/10 una de otra, se toman los nodos."""
    el = modelo.elementos[eid]
    _r, _t, largo = geometria(modelo, eid)
    n = _horizontal(modelo, eid)

    def media(nid):
        if n is None:
            return 0.0
        anchos = [_ancho_columna(modelo, otra, n) for otra, e in modelo.elementos.items()
                  if otra != eid and nid in (e.ni, e.nj) and modelo.es_columna(otra)]
        return max(anchos, default=0.0) / 2

    xi, xj = media(el.ni), largo - media(el.nj)
    if xj - xi < 0.1 * largo:
        return 0.0, largo
    return xi, xj


def condicion_apoyo(modelo, eid):
    """La condición de la Tabla 9.3.1.1: un extremo es continuo si otra viga sigue en línea desde ese
    nodo; libre si en él no hay nada más (ni otra barra ni apoyo): entonces es un voladizo."""
    el = modelo.elementos[eid]
    r, _t, _l = geometria(modelo, eid)

    def extremo(nid):
        otras = [o for o, e in modelo.elementos.items() if o != eid and nid in (e.ni, e.nj)]
        if not otras and not any(modelo.nodos[nid].apoyo):
            return "libre"
        for o in otras:
            if not modelo.es_columna(o) and abs(abs(float(geometria(modelo, o)[0][0] @ r[0])) - 1) < 1e-6:
                return "continuo"
        return "discontinuo"

    a, b = extremo(el.ni), extremo(el.nj)
    if "libre" in (a, b):
        return "voladizo"
    return {0: "simple", 1: "un_extremo", 2: "ambos"}[(a == "continuo") + (b == "continuo")]


def _puntos(largo, cargas, xi, xj, bordes=()):
    """(x, lado) entre las caras: las caras, los puntos de los diagramas que caen entre ellas (con los dos
    lados de cada carga puntual), más los bordes entre zonas de estribos y los cortes de los bastones."""
    base, lado = diagramas.secciones(largo, cargas)
    todos = sorted(set(zip(base.tolist(), lado.tolist())) | {(float(b), 1) for b in bordes})
    base = np.array([x for x, _ in todos])
    lado = np.array([s for _, s in todos])
    dentro = (base > xi) & (base < xj)
    return (np.concatenate([[xi], base[dentro], [xj]]),
            np.concatenate([[1], lado[dentro], [1]]).astype(int))


def _lugar(i, n):
    return "cara i" if i == 0 else ("cara j" if i == n - 1 else "en el tramo")


def _lugar_en(d, i):
    """Dónde está el punto i de la viga: en una cara o a cuánto de la cara más cercana."""
    n = len(d.x)
    if i in (0, n - 1):
        return _lugar(i, n)
    x = float(d.x[i])
    return f"a {x - d.xi:.2f} m de la cara i" if x - d.xi <= d.xj - x else f"a {d.xj - x:.2f} m de la cara j"


def _zonas(c, xi, xj):
    """Las ZonaCortante de la viga (extremos y centro, o una sola) y los bordes entre ellas."""
    tramos = cc.zonas_viga(c, xi, xj)
    zonas = {}
    for x0, x1, s, zona in tramos:
        zonas.setdefault(zona, ZonaCortante(zona, [], s)).tramos.append((float(x0), float(x1)))
    return list(zonas.values()), [float(x1) for _x0, x1, _s, _z in tramos[:-1]]


def _zona_necesaria(x, cortantes, xi, xj, phi_centro):
    """El largo de la zona de extremos que hace falta (m): desde cada cara hacia el centro, hasta donde
    |Vu| baja a φVn del centro (interpolado entre puntos), el mayor de los dos lados y de las combinaciones."""
    medio = (xi + xj) / 2
    necesaria = 0.0
    for v in cortantes:
        for cara, sel in ((xi, x <= medio), (xj, x >= medio)):
            xs, vs = x[sel], v[sel]
            if cara == xj:
                xs, vs = xs[::-1], vs[::-1]                     # desde la cara j hacia el centro
            pasan = np.nonzero(vs > phi_centro)[0]
            if not len(pasan):
                continue
            k = int(pasan[-1])
            xc = xs[k]
            if k + 1 < len(xs) and vs[k] > vs[k + 1]:
                xc = xs[k] + (vs[k] - phi_centro) / (vs[k] - vs[k + 1]) * (xs[k + 1] - xs[k])
            necesaria = max(necesaria, abs(float(xc) - cara))
    return necesaria


# ---------------------------------------------------------------- Capacidad y largos (también para la búsqueda)
@lru_cache(maxsize=8192)
def _flexion(area, d, fc, fy, b, dt):
    """formulas.flexion guardada: la búsqueda del armado (modelo/armado_viga.py) pide miles de veces las mismas
    (β1 pasa por pint y tarda). Los mismos números dan el mismo resultado: no cambia nada."""
    return formulas.flexion(area, d, fc, fy, b, dt=dt)


def capacidades(c):
    """({barras abajo: Flexion}, {barras arriba: Flexion}) de todas las cantidades que tiene la viga en algún
    tramo (corridas, con los bastones de abajo, y con los de i, j o los dos arriba)."""
    pos, neg = {}, {}
    for n in {c.nx, c.nx + c.bastones_inf}:
        s = cc.en_tramo(c, n, c.n_sup)
        dt, dd = cc.peraltes_viga(s)
        pos[n] = _flexion(cc.area_inferior(s), dd, c.fc, c.fy, c.b, dt)
    for n in {c.n_sup, c.n_sup + c.bastones_i, c.n_sup + c.bastones_j, c.n_sup + c.bastones_i + c.bastones_j}:
        s = cc.en_tramo(c, c.nx, n)
        dt, dd = cc.peraltes_viga(s, arriba=True)
        neg[n] = _flexion(cc.area_superior(s), dd, c.fc, c.fy, c.b, dt)
    return pos, neg


def flexion_con(c, cuantas, arriba):
    """La Flexion de la viga con `cuantas` barras de arriba (o de abajo) en tracción."""
    s = cc.en_tramo(c, c.nx, cuantas) if arriba else cc.en_tramo(c, cuantas, c.n_sup)
    dt, dd = cc.peraltes_viga(s, arriba)
    area = cc.area_superior(s) if arriba else cc.area_inferior(s)
    return _flexion(area, dd, c.fc, c.fy, c.b, dt)


def longitud_desarrollo(c, arriba, cuantas):
    """ℓd (m) de las barras de arriba (o de abajo) de la viga con `cuantas` en esa cara (§25.4.2.4):
    cb = el menor del recubrimiento al centro de la barra y la mitad de la separación entre centros en la
    capa de afuera; ψt = 1.3 arriba si debajo quedan más de 12 in de concreto. Ktr = 40·Atr/(s·n) con los
    estribos a la mayor de sus separaciones y n las barras de la capa de afuera (sin estribos, Ktr = 0)."""
    numero = c.barra_sup if arriba else c.barra
    db = formulas.diametro_barra(numero)
    borde = cc.d_superior(c) if arriba else c.d
    por_capa = max(1, cc.capas_viga(cc.en_tramo(c, cuantas, cuantas), arriba)[0])
    m = max(1, min(cuantas, por_capa))
    paso = (c.b - 2 * borde) / (m - 1) if m > 1 else math.inf
    cb = min(borde, paso / 2)
    superior = arriba and c.h - borde > 12 * PULGADA
    ktr = 0.0
    if c.estribo:
        s = max(c.s_estribo, c.s_centro or 0.0)
        ktr = formulas.indice_transversal(c.ramas * formulas.area_barra(c.estribo), s, m)
    return formulas.longitud_desarrollo(db, c.fy, c.fc, cb, superior=superior, ktr=ktr)


def _cruce(x0, x1, v0, v1, limite):
    """x donde la recta de (x0, v0) a (x1, v1) vale limite (v0 > limite ≥ v1)."""
    return x0 + (v0 - limite) / (v0 - v1) * (x1 - x0) if v0 != v1 else x1


def _cantidad_necesaria(c, demanda, arriba, base):
    """Cuántas barras de más (sobre `base`) hacen falta para que φMn ≥ demanda con a lo más CAPAS_MAXIMAS
    capas, o None si no alcanza."""
    if demanda <= 0:
        return 0
    por_capa = cc.capas_viga(c, arriba)[0]
    for k in range(0, CAPAS_MAXIMAS * por_capa - base + 1):
        try:
            if flexion_con(c, base + k, arriba).phi_mn >= demanda * (1 - 1e-9):
                return k
        except ValueError:
            return None
    return None


def largos_necesarios(c, x, my_max, my_min, xi, xj):
    """{"i", "j", "inf": Necesario} de la viga c con la envolvente my_max, my_min en los puntos x (entre las
    caras, en orden): cuántos bastones hacen falta en cada lugar y su largo (§9.7.3.3 y §25.4.2.4)."""
    x = np.asarray(x, dtype=float)
    salida = {}
    # ---- Arriba: desde cada cara hasta donde las corridas alcanzan
    phi_corr = flexion_con(c, c.n_sup, True).phi_mn
    neg = -np.asarray(my_min, dtype=float)
    ln = xj - xi
    for lado, orden in (("i", range(len(x))), ("j", range(len(x) - 1, -1, -1))):
        orden = list(orden)
        otro = "j" if lado == "i" else "i"
        k_actual = c.bastones_i if lado == "i" else c.bastones_j
        presentes = k_actual + ((c.bastones_j if lado == "i" else c.bastones_i)
                                if cc.llega_al_otro(c, otro, xi, xj) else 0)
        cara = xi if lado == "i" else xj
        demanda_cara = float(neg[orden[0]])
        k = _cantidad_necesaria(c, demanda_cara, True, c.n_sup)
        cuantas = c.n_sup + max(presentes, k or 0)
        dt, dd = cc.peraltes_viga(cc.en_tramo(c, c.nx, cuantas), True)
        ext = formulas.extension_corte(dd, formulas.diametro_barra(c.barra_sup))
        ld = longitud_desarrollo(c, True, cuantas)
        corte, cruza = cara, False
        if neg[orden[0]] > phi_corr * (1 + 1e-9):
            ultimo = orden[0]
            for a, b in zip(orden, orden[1:]):
                if neg[b] <= phi_corr:
                    corte = _cruce(x[a], x[b], neg[a], neg[b], phi_corr)
                    break
                ultimo = b
            else:
                corte, cruza = float(x[ultimo]), True
        distancia = abs(corte - cara)
        if distancia <= 0:                       # las corridas alcanzan: los bastones que haya no se necesitan
            salida[lado] = Necesario(0, 0.0, "las corridas alcanzan en la cara: no hacen falta", presentes=presentes)
            continue
        largo, manda = (distancia + ext, f"hasta donde alcanzan las corridas ({distancia:.2f} m) + "
                                         f"{'d' if dd >= 12 * formulas.diametro_barra(c.barra_sup) else '12db'} "
                                         f"({ext:.2f} m), §9.7.3.3")
        if ld > largo:
            largo, manda = ld, f"ℓd = {ld:.2f} m desde la cara (§25.4.2.4)"
        if cruza:
            largo, manda = ln, ("las corridas no alcanzan en todo el claro: el bastón llega a la otra cara (su anclaje "
                                "en el nudo no se revisa) o hacen falta más corridas")
        salida[lado] = Necesario(k, largo, manda, cruza, corte, presentes)
    # ---- Abajo: el tramo donde las corridas no alcanzan, centrado
    phi_corr = flexion_con(c, c.nx, False).phi_mn
    pos = np.asarray(my_max, dtype=float)
    demanda = float(pos.max()) if len(pos) else 0.0
    k = _cantidad_necesaria(c, demanda, False, c.nx)
    exceso = np.nonzero(pos > phi_corr * (1 + 1e-9))[0]
    medio = (xi + xj) / 2
    if not len(exceso):                          # las corridas alcanzan: los bastones que haya no se necesitan
        salida["inf"] = Necesario(0, 0.0, "las corridas alcanzan: no hacen falta", presentes=c.bastones_inf)
        return salida
    cuantas = c.nx + max(c.bastones_inf, k or 0)
    dt, dd = cc.peraltes_viga(cc.en_tramo(c, cuantas, c.n_sup))
    ext = formulas.extension_corte(dd, formulas.diametro_barra(c.barra))
    ld = longitud_desarrollo(c, False, cuantas)
    xm = float(x[int(np.argmax(pos))])
    medio_ld = abs(xm - medio) + ld
    a, b = int(exceso[0]), int(exceso[-1])
    xa = _cruce(x[a], x[a - 1], pos[a], pos[a - 1], phi_corr) if a > 0 else float(x[a])
    xb = _cruce(x[b], x[b + 1], pos[b], pos[b + 1], phi_corr) if b + 1 < len(x) else float(x[b])
    cruza = a == 0 or b == len(x) - 1
    medio_corte = max(medio - (xa - ext), (xb + ext) - medio)
    corte = xa
    if medio_ld >= medio_corte:
        largo, manda = 2 * medio_ld, f"ℓd = {ld:.2f} m a cada lado del mayor momento (§25.4.2.4)"
    else:
        largo, manda = 2 * medio_corte, (f"donde no alcanzan las corridas + "
                                         f"{'d' if dd >= 12 * formulas.diametro_barra(c.barra) else '12db'} "
                                         f"({ext:.2f} m) a cada lado, §9.7.3.3")
    if cruza or largo > xj - xi + 1e-9:
        cruza = True
        manda = "las corridas de abajo no alcanzan cerca de las caras: hacen falta más corridas"
    salida["inf"] = Necesario(k, min(largo, xj - xi), manda, cruza, corte, c.bastones_inf)
    return salida


# ---------------------------------------------------------------- Diseño
def disenar_vigas(modelo, resultados, combinados=None):
    """{ID de barra: DisenoViga} de todas las vigas del modelo (vigas_de).

    resultados: {ID de caso: ResultadoCaso}, los de analizar. combinados: {clave: ResultadoCaso} de las 13
    combinaciones de resistencia (si ya están; si no, se suman aquí). Las deflexiones vuelven a resolver
    el modelo dos veces (con el Ie de D y con el de D + L de cada viga)."""
    vigas = vigas_de(modelo)
    if not vigas or not resultados:
        return {}
    if combinados is None:
        combinados = {k: combinar(modelo, resultados, co) for k, co in comb.aplicables(modelo).items()}
    nombres = {k: co.nombre for k, co in comb.aplicables(modelo).items()}
    muerta, muerta_viva = combinar(modelo, resultados, MUERTA), combinar(modelo, resultados, MUERTA_VIVA)
    disenos = {}
    for eid in vigas:
        disenos[eid] = _disenar(modelo, eid, resultados, combinados, nombres, muerta, muerta_viva)
    _deflexiones(modelo, {eid: d for eid, d in disenos.items() if not d.error})
    for d in disenos.values():
        if not d.error:
            d.comprobaciones = comprobaciones(modelo, d)
    return disenos


def _disenar(modelo, eid, resultados, combinados, nombres, muerta, muerta_viva):
    c = seccion_viga(modelo, eid)
    d = DisenoViga(eid, c)
    try:
        sec = modelo.secciones[modelo.elementos[eid].seccion]
        mat = modelo.materiales[sec.material]
        _r, _t, d.largo = geometria(modelo, eid)
        d.xi, d.xj = caras(modelo, eid)
        d.condicion = condicion_apoyo(modelo, eid)
        d.entre_columnas = entre_columnas(modelo, eid)
        todas = [carga for rc in resultados.values() for carga in rc.cargas_locales.get(eid, [])]
        d.zonas, bordes = _zonas(c, d.xi, d.xj)
        d.cortes = cc.cortes_bastones(c, d.xi, d.xj)
        d.x, d.lado = _puntos(d.largo, todas, d.xi, d.xj, bordes + cc.bordes_acero(c, d.xi, d.xj))
        _demandas(d, combinados, nombres)
        d.v_grav = _cortante_gravedad(modelo, d, resultados)
        _capacidad(modelo, d, c)
        _cortante(modelo, d, c)
        # ---- Servicio: Ma de D y de D + L, e Ie (a media luz, §24.2.3.7)
        n = len(d.x)
        x_ma = (d.xi + d.xj) / 2
        for rc, campo in ((muerta, "ma"), (muerta_viva, "ma_l")):
            f = diagramas.internas(d.largo, rc.res.fuerzas[eid], rc.cargas_locales.get(eid, []), d.x, d.lado)
            my = np.asarray(f["My"], dtype=float)
            i = int(my.argmax())
            if campo == "ma":
                d.ma = Valor(max(0.0, float(my[i])), lugar=_lugar(i, n), combinacion=MUERTA.nombre)
                x_ma = float(d.x[i])
            else:
                d.ma_l = max(0.0, float(my[i]))
        abajo, arriba = (int(v[0]) for v in d.barras_en([x_ma]))
        _a, arriba_medio = (int(v[0]) for v in d.barras_en([(d.xi + d.xj) / 2]))
        s_ma = cc.en_tramo(c, abajo, arriba)
        d_p = cc.peraltes_viga(s_ma)[1]
        d.ig = c.b * c.h ** 3 / 12
        _fr, d.mcr = formulas.momento_agrietamiento(c.fc, d.ig, c.h / 2)
        _kd, d.icr = formulas.inercia_agrietada(cc.area_inferior(s_ma), d_p, formulas.ES / mat.e, c.b)
        d.ie = formulas.inercia_efectiva(d.ma.valor, d.mcr, d.ig, d.icr)
        d.ie_l = formulas.inercia_efectiva(d.ma_l, d.mcr, d.ig, d.icr)
        d.rho_prima = arriba_medio * formulas.area_barra(c.barra_sup) / (c.b * d_p)
        d.lambda_d = formulas.lambda_delta(XI_LARGO_PLAZO, d.rho_prima)
    except (ValueError, KeyError, ZeroDivisionError) as e:
        d.error = str(e) or "La viga no se pudo diseñar"
    return d


def _demandas(d, combinados, nombres):
    """La envolvente de las 13 en los puntos de la viga (el mayor y el menor My y el mayor |Vz|, con su
    combinación), y la mayor compresión y el mayor |Mz|."""
    n = len(d.x)
    d.my_max, d.my_min, d.v_max = np.full(n, -np.inf), np.full(n, np.inf), np.zeros(n)
    d.nombres = {"max": [""] * n, "min": [""] * n, "v": [""] * n}
    for clave, rc in combinados.items():
        f = diagramas.internas(d.largo, rc.res.fuerzas[d.eid], rc.cargas_locales.get(d.eid, []), d.x, d.lado)
        my, vz, mz, pu = (np.asarray(f[k], dtype=float) for k in ("My", "Vz", "Mz", "N"))
        nombre = nombres.get(clave, rc.nombre)
        for arreglo, valores, clave_n, mayor in ((d.my_max, my, "max", True), (d.my_min, my, "min", False),
                                                  (d.v_max, np.abs(vz), "v", True)):
            mejor = valores > arreglo if mayor else valores < arreglo
            for i in np.nonzero(mejor)[0]:
                d.nombres[clave_n][i] = nombre
            arreglo[mejor] = valores[mejor]
        for valor, idx, campo in ((-pu.min(), int(pu.argmin()), "pu"), (np.abs(mz).max(), int(np.abs(mz).argmax()), "mz")):
            if float(valor) > getattr(d, campo).valor:
                setattr(d, campo, Valor(float(valor), lugar=_lugar(idx, n), combinacion=nombre))
    i = int(np.argmax(d.v_max))
    d.vu = Valor(float(d.v_max[i]), lugar=_lugar(i, n), combinacion=d.nombres["v"][i])
    i = int(np.argmax(d.my_max))
    if d.my_max[i] > 0:
        d.mu_pos_max = Valor(float(d.my_max[i]), lugar=_lugar_en(d, i), combinacion=d.nombres["max"][i])
    for idx, campo in ((0, "mu_neg_i"), (n - 1, "mu_neg_j")):
        if d.my_min[idx] < 0:
            setattr(d, campo, Valor(float(-d.my_min[idx]), lugar=_lugar(idx, n), combinacion=d.nombres["min"][idx]))


def _cortante_gravedad(modelo, d, resultados):
    """El cortante de (1.2 + 0.2SDS)D + 1.0L (R18.6.5; sin nieve) en los puntos de la viga, como viga simple
    entre las caras: Vss(x) = Vz(x) − (My(xj) − My(xi))/ℓn. Es el equilibrio del tramo entre caras (dM/dx = V):
    se quitan los momentos de los apoyos (que en Ve los ponen los Mpr) y quedan las cargas de la viga, también
    las parciales de la losa."""
    sds = float(getattr(modelo, "sds", 0.0) or 0.0)
    rc = combinar(modelo, resultados, Combinacion("Gravedad sísmica", {"D": 1.2 + 0.2 * sds, "L": 1.0}))
    f = diagramas.internas(d.largo, rc.res.fuerzas[d.eid], rc.cargas_locales.get(d.eid, []), d.x, d.lado)
    vz, my = np.asarray(f["Vz"], dtype=float), np.asarray(f["My"], dtype=float)
    return vz - (my[-1] - my[0]) / max(d.xj - d.xi, 1e-9)


def entre_columnas(modelo, eid):
    """Si a los dos nodos de la viga llega una columna: solo ahí se forman las rótulas en las dos caras del
    mecanismo de §18.6.5.1. Un voladizo (alero) o una viga que llega a un nodo sin columna (la cumbrera del
    techo) no tiene ese mecanismo: se diseña con el Vu del análisis."""
    el = modelo.elementos[eid]
    return all(any(otra != eid and nid in (e.ni, e.nj) and modelo.es_columna(otra)
                   for otra, e in modelo.elementos.items()) for nid in (el.ni, el.nj))


def mpr(c, lado, arriba, xi=None, xj=None):
    """Mpr (kN·m) en la cara lado ("i" o "j") de la viga c: con 1.25fy y φ = 1 (§18.6.5.1), con las barras
    que llegan a esa cara (arriba, las corridas y los bastones del apoyo y, con las caras xi y xj, también
    los del otro apoyo que llegan hasta ella, cc.en_cara; abajo, las corridas)."""
    s = cc.en_cara(c, lado, xi, xj)
    dt, dd = cc.peraltes_viga(s, arriba)
    area = cc.area_superior(s) if arriba else cc.area_inferior(s)
    return _flexion(area, dd, c.fc, FACTOR_MPR * c.fy, c.b, dt).mn


def _ve(modelo, d, c):
    """Ve(x) (§18.6.5.1): en la viga entre caras, Mpr de signo contrario en las dos caras (los dos sentidos
    del sismo) más el cortante de gravedad como viga simple; d.v_diseno = max(Vu de las 13, Ve). Fuera de
    pórtico especial, d.v_diseno = d.v_max."""
    d.v_ve, d.mpr, d.ve_sismo, d.ve = None, {}, (0.0, 0.0), Valor()
    if (not getattr(modelo, "portico_especial", False) or d.v_grav is None or d.ln <= 0
            or not d.entre_columnas):
        d.v_diseno = np.asarray(d.v_max, dtype=float)
        return
    d.mpr = {f"{lado}{signo}": mpr(c, lado, arriba, d.xi, d.xj)
             for lado in ("i", "j") for signo, arriba in (("+", False), ("−", True))}
    ve1 = (d.mpr["i−"] + d.mpr["j+"]) / d.ln
    ve2 = (d.mpr["i+"] + d.mpr["j−"]) / d.ln
    d.ve_sismo = (ve1, ve2)
    vg = np.asarray(d.v_grav, dtype=float)
    d.v_ve = np.maximum(np.abs(vg + ve1), np.abs(vg - ve2))
    d.v_diseno = np.maximum(np.asarray(d.v_max, dtype=float), d.v_ve)
    i = int(np.argmax(d.v_ve))
    d.ve = Valor(float(d.v_ve[i]), lugar=_lugar_en(d, i) if len(d.x) > 2 else _lugar(i, len(d.x)),
                 combinacion=NOMBRE_VE)


def _nombre_v(d, i):
    """La combinación del cortante de diseño en el punto i: la de las 13 o Ve."""
    if d.v_ve is not None and d.v_ve[i] >= d.v_max[i] - 1e-9:
        return NOMBRE_VE
    return d.nombres["v"][i]


def _capacidad(modelo, d, c):
    """Las capacidades en escalón, el punto que manda en + y en −, y los bastones necesarios."""
    d.capacidad_pos, d.capacidad_neg = capacidades(c)
    phi_pos, phi_neg = d.phi_mn_en(d.x)
    abajo, arriba = d.barras_en(d.x)
    n = len(d.x)
    for valores, phi, campo, flex, cuantas, clave in ((np.maximum(d.my_max, 0.0), phi_pos, "mu_pos", "flexion_pos",
                                                       abajo, "max"),
                                                      (np.maximum(-d.my_min, 0.0), phi_neg, "mu_neg", "flexion_neg",
                                                       arriba, "min")):
        razon = valores / phi
        i = int(np.argmax(razon))
        capacidad = d.capacidad_pos if campo == "mu_pos" else d.capacidad_neg
        if valores[i] > 0:
            setattr(d, campo, Valor(float(valores[i]), lugar=_lugar_en(d, i) if n > 2 else _lugar(i, n),
                                    combinacion=d.nombres[clave][i]))
            setattr(d, flex, capacidad[int(cuantas[i])])
        else:
            setattr(d, flex, capacidad[max(capacidad)])
    d.necesarios = largos_necesarios(c, d.x, d.my_max, d.my_min, d.xi, d.xj)


def _cortante(modelo, d, c):
    """Cada zona de estribos con su Vc, Vs, φVn, su Vu, la separación que pide y la que se permite."""
    fyt = min(c.fyt, FYT_MAXIMO_CORTANTE)
    av = c.ramas * formulas.area_barra(c.estribo) if c.estribo else 0.0
    _abajo, arriba = d.barras_en(d.x)
    especial = bool(getattr(modelo, "portico_especial", False))
    _ve(modelo, d, c)
    v = d.v_diseno
    x = np.asarray(d.x, dtype=float)
    # §18.6.5.2: Vc = 0 en los 2h de cada cara si el sismo da la mitad o más del cortante ahí y Pu < Ag·f'c/20
    d.vc_cero, d.motivo_vc = False, ""
    if d.v_ve is not None:
        en_2h = (x <= d.xi + 2 * c.h + 1e-9) | (x >= d.xj - 2 * c.h - 1e-9)
        sismo, maximo = max(d.ve_sismo), float(v[en_2h].max())
        limite_p = c.b * c.h * c.fc / 20
        a, b = sismo >= 0.5 * maximo - 1e-9, d.pu.valor < limite_p
        d.vc_cero = a and b
        d.motivo_vc = (f"el cortante sísmico {sismo:.1f} kN es {'≥' if a else '<'} la mitad del mayor en 2h "
                       f"({maximo:.1f} kN) y Pu = {d.pu.valor:.1f} kN {'<' if b else '≥'} Ag·f'c/20 = "
                       f"{limite_p:.1f} kN")
    i = int(np.argmax(v))
    d.vu = Valor(float(v[i]), lugar=_lugar(i, len(v)), combinacion=_nombre_v(d, i))
    for z in d.zonas:
        mascara = z.contiene(d.x)
        idx = int(np.argmax(np.where(mascara, v, -1.0)))
        z.vu = Valor(float(v[idx]), lugar=_lugar_en(d, idx), combinacion=_nombre_v(d, idx))
        # El d y la As de arriba de la zona: los menores de los tramos que tiene (con o sin bastones)
        presentes = sorted({int(a) for a in arriba[mascara]}) or [c.n_sup]
        z.d = min(cc.peraltes_viga(cc.en_tramo(c, c.nx, k), True)[1] for k in presentes)
        z.area = formulas.area_barra(c.barra_sup, min(presentes))
        con_min = bool(c.estribo) and av / z.s >= formulas.av_minimo_por_s(c.fc, fyt, c.b) - 1e-12
        z.vc, z.ecuacion_vc = formulas.vc(c.fc, c.b, z.d, z.area, con_min)
        if d.vc_cero and z.zona in ("extremos", ""):     # sin zonas: en toda la viga (del lado seguro)
            z.vc, z.ecuacion_vc = 0.0, "cero"
        z.vs = formulas.vs(av, fyt, z.d, z.s) if c.estribo else 0.0
        z.phi_vn = formulas.PHI_CORTANTE * (z.vc + z.vs)
        z.s_requerida = (formulas.s_requerida(av, fyt, z.d, formulas.vs_requerido(z.vu.valor, z.vc))
                         if av else math.inf)
        z.s_maxima, z.manda = separacion_maxima(c, z, av, fyt, especial)
    primera = d.zonas[0]                 # los extremos (o toda la viga): los de la cara
    d.vc, d.ecuacion_vc, d.vs, d.phi_vn, d.d_cortante = primera.vc, primera.ecuacion_vc, primera.vs, primera.phi_vn, primera.d
    d.s_requerida = (formulas.s_requerida(av, fyt, primera.d, formulas.vs_requerido(d.vu.valor, d.vc))
                     if av else math.inf)
    if len(d.zonas) > 1:
        d.zona_necesaria = _zona_necesaria(x, [v], d.xi, d.xj, d.zonas[1].phi_vn)
    d.zona_minima = max(d.zona_necesaria, 2 * c.h if especial else 0.0)


def separacion_maxima(c, z, av, fyt, especial):
    """(s, qué la manda): la mayor separación de estribos que se permite en la zona z: la que pide Vu, la de la
    Tabla 9.7.6.2.2, la de Av,min (si hace falta) y, en pórtico especial, la de §18.6.4.4 en los extremos (o
    en toda la viga con estribos uniformes, que incluye los 2h de las caras) y d/2 de §18.6.4.6 en el centro."""
    if not av:
        return math.inf, "sin estribos"
    vs_req = formulas.vs_requerido(z.vu.valor, z.vc)
    opciones = [(z.s_requerida, "Vu (s requerida)")]
    largo, _ancho = formulas.s_maxima(vs_req, c.fc, c.b, z.d)
    alto = vs_req > 4 * math.sqrt(c.fc / cc.PSI) * cc.PSI * c.b * z.d
    opciones.append((largo, "Tabla 9.7.6.2.2 (" + ("d/4 o 12 in" if alto else "d/2 o 24 in") + ")"))
    if formulas.necesita_av_min(z.vu.valor, c.fc, c.b, z.d):
        opciones.append((av / formulas.av_minimo_por_s(c.fc, fyt, c.b), "Av,min (Tabla 9.6.3.4)"))
    if especial:
        if z.zona in ("extremos", ""):
            db = formulas.diametro_barra(min(c.barra, c.barra_sup))
            veces = 5 if c.fy > 60 * cc.KSI * (1 + 1e-6) else 6
            opciones += [(z.d / 4, "§18.6.4.4 (d/4)"), (6 * PULGADA, "§18.6.4.4 (6 in)"),
                         (veces * db, f"§18.6.4.4 ({veces}db)")]
        else:
            opciones.append((z.d / 2, "§18.6.4.6 (d/2)"))
    return min(opciones, key=lambda o: o[0])


def _deflexiones(modelo, disenos):
    """Δ_D y Δ_D+L de cada viga (en su DisenoViga): el modelo resuelto con Ie/Ig en cada viga (un análisis
    por nivel: D con el Ie de Ma(D), D + L con el de Ma(D + L)) y la deflexión medida desde la cuerda entre
    los extremos de la viga, en Z global (hacia abajo positiva)."""
    if not disenos:
        return
    casos = [cid for cid, caso in modelo.casos.items() if caso.tipo in ("D", "L")]
    for combinacion, campo_ie, campo_delta in ((MUERTA, "ie", "delta_d"), (MUERTA_VIVA, "ie_l", "delta_dl")):
        inercias = {eid: getattr(d, campo_ie) / d.ig for eid, d in disenos.items()}
        res = analizar_con_inercias(modelo, inercias, casos=casos)
        vista = ModeloAgrietado(modelo, inercias)
        rc = combinar(modelo, res, combinacion)
        for eid, d in disenos.items():
            x = np.linspace(0.0, d.largo, PUNTOS_DEFLEXION)
            dz = np.asarray(desplazamientos_globales(vista, rc, eid, x, n_fino=N_FINO)["Dz"], dtype=float)
            cuerda = dz[0] + (dz[-1] - dz[0]) * x / d.largo
            setattr(d, campo_delta, max(0.0, float((cuerda - dz).max())))


# ---------------------------------------------------------------- Comprobaciones
def comprobaciones(modelo, d):
    """La lista de Comprobacion de la viga, en el orden de la hoja: geometría, flexión, bastones, cortante,
    pórtico especial, continuidad y deflexión."""
    c = d.concreto
    fc, fy = c.fc, c.fy
    lista = Lista()
    especial = bool(getattr(modelo, "portico_especial", False))

    # ---- Geometría
    g = "Geometría"
    texto = {"simple": "ℓn/16", "un_extremo": "ℓn/18.5", "ambos": "ℓn/21", "voladizo": "ℓn/8"}[d.condicion]
    h_min = formulas.h_minima(d.ln, d.condicion, fy)
    lista.agregar(g, "Altura h ≥ h mínima", c.h, "≥", h_min, "seccion", "9.3.1.1",
                  f"{texto} ({d.condicion.replace('_', ' ')}) con ℓn = {d.ln:.2f} m (la tabla dice ℓ; el programa usa "
                  "ℓn, como la hoja). Informativa: el programa calcula la deflexión (§9.3.2)",
                  tipo="informativa", cumple=c.h >= h_min - 1e-9, texto_cita="Tabla 9.3.1.1 (p. 131)")
    lista.agregar(g, "Compresión Pu < 0.10·f'c·Ag", d.pu.valor, "≤", 0.10 * fc * c.b * c.h, "fuerza", "9.5.2.1",
                  "con más, Mn sale de la interacción (§22.4), que aquí no se hace. " + d.pu.detalle())
    if d.mz.valor > 0.01 * max(d.mu_pos.valor, d.mu_neg.valor, 1e-9):
        lista.agregar(g, "Mz (flexión hacia b): no se diseña", d.mz.valor, "", None, "momento", "9.5.1.1",
                      "la viga se diseña con My (h en z local); un Mz grande pide girar la sección o una "
                      "revisión biaxial. " + d.mz.detalle(), tipo="informativa", cumple=None)

    # ---- Flexión: en el punto que manda (la capacidad de las barras que hay ahí) y por cara
    g = "Flexión"
    por_partes = cc.tiene_bastones(c)
    for signo, flex, mu, arriba in (("+", d.flexion_pos, d.mu_pos, False), ("−", d.flexion_neg, d.mu_neg, True)):
        lado = "Negativo" if arriba else "Positivo"
        detalle = f"φ = {flex.phi:.2f}, a = {flex.a * 100:.2f} cm, c = {flex.c * 100:.2f} cm; " + mu.detalle()
        if por_partes:
            detalle = ("en el punto con el mayor Mu/φMn (cada punto con las barras que hay ahí: corridas y "
                       "bastones); " + detalle)
        lista.agregar(g, f"φMn{signo} ≥ Mu{signo}", flex.phi_mn, "≥", mu.valor, "momento", "9.5.1.1", detalle)
        # εt con la mayor cantidad de barras de esa cara (la que menos deforma)
        cuantas = d.mas_barras(arriba)
        mas = (d.capacidad_neg if arriba else d.capacidad_pos)[cuantas]
        dt, _dd = cc.peraltes_viga(cc.en_tramo(c, c.nx, cuantas) if arriba else cc.en_tramo(c, cuantas, c.n_sup),
                                   arriba)
        lista.agregar(g, f"{lado}: controlada por tracción εt", mas.et, "≥", mas.ety + 0.003, "", "9.3.3.1",
                      f"con {cuantas} barras; εt en la capa de afuera (dt = {dt * 100:.2f} cm) ≥ εty + 0.003 "
                      "(Tabla 21.2.2)")
        # As,min con las corridas (donde solo están ellas)
        corr = c.n_sup if arriba else c.nx
        s_corr = cc.en_tramo(c, c.nx, corr) if arriba else cc.en_tramo(c, corr, c.n_sup)
        dd = cc.peraltes_viga(s_corr, arriba)[1]
        area = cc.area_superior(s_corr) if arriba else cc.area_inferior(s_corr)
        asmin = formulas.as_minimo(fc, fy, c.b, dd)
        solo = _solo_corridas(d, arriba)
        mu_corr = float(solo.max()) if len(solo) else 0.0
        asreq = formulas.as_requerido(mu_corr, dd, fc, fy, c.b) or 0.0
        limite = min(asmin, 4 / 3 * asreq) if asreq and not especial else asmin
        if mu_corr <= 0 and not especial:
            lista.agregar(g, f"{lado}: As ≥ As,min", area, "≥", asmin, "area", "9.6.1.2",
                          f"no hace falta: donde solo están las {corr} corridas esa cara no queda en tracción con "
                          "ninguna de las 13 (§9.6.1.1)", tipo="informativa", cumple=True)
        else:
            lista.agregar(g, f"{lado}: As ≥ As,min", area, "≥", limite, "area", "9.6.1.2",
                          f"con las {corr} corridas: el mayor de 3√f'c/fy·bw·d y 200/fy·bw·d" + (
                              ", o 4/3 del requerido (§9.6.1.3)" if not especial else
                              " (en pórtico especial, en toda sección, §18.6.3.1)"))
        por_capa, capas = cc.capas_viga(cc.en_tramo(c, cuantas, cuantas), arriba)
        lista.agregar(g, f"{lado}: capas de barras", capas, "≤", CAPAS_MAXIMAS, "", "25.2.2",
                      f"{por_capa} barras por capa con separación libre ≥ el mayor de 1 in y db (§25.2.1); la hoja "
                      "pide a lo más 2 capas", tipo="recomendada", texto_cita="§25.2.1 y §25.2.2 (p. 469)")

    # ---- Bastones y cortes (§9.7.3)
    _comprobar_bastones(modelo, d, c, lista)

    # ---- Cortante: en la cara o, con los estribos en zonas, en cada zona (extremos y centro)
    fyt = min(c.fyt, FYT_MAXIMO_CORTANTE)
    tope = (f" fyt = {c.fyt / cc.KSI:.0f} ksi se toma como 60 ksi (Tabla 20.2.2.4(a))."
            if c.estribo and c.fyt > FYT_MAXIMO_CORTANTE * (1 + 1e-9) else "")
    texto_vc = {"a": "(a) 2λ√f'c·bw·d", "b": "(b) 8λρw^(1/3)√f'c·bw·d", "c": "(c) 8λsλρw^(1/3)√f'c·bw·d, sin Av,min",
                "cero": "Vc = 0 por §18.6.5.2"}
    av = c.ramas * formulas.area_barra(c.estribo) if c.estribo else 0.0
    zonas = d.zonas
    z_ext = cc.zona_extremo(c)
    texto_zona = {"extremos": f"en los extremos ({z_ext:.2f} m desde cada cara, s = {c.s_estribo * 100:.1f} cm)",
                  "centro": f"en el centro (s = {c.s_centro * 100:.1f} cm)"}
    for zona in zonas:
        dv = zona.d
        g = {"extremos": "Cortante en los extremos", "centro": "Cortante en el centro"}.get(zona.zona, "Cortante")
        donde = "(en el borde de la zona)" if zona.zona == "centro" else "(en la cara)"
        previo = f"Zona {texto_zona[zona.zona]}. " if zona.zona else ""
        s_req = ("no hace falta Vs" if math.isinf(zona.s_requerida)
                 else f"s requerida = {zona.s_requerida * 100:.2f} cm")
        lista.agregar(g, f"φ(Vc + Vs) ≥ Vu {donde}", zona.phi_vn, "≥", zona.vu.valor, "fuerza", "22.5.5.1",
                      f"{previo}Vc = {zona.vc:.1f} kN con {texto_vc[zona.ecuacion_vc]}, Vs = {zona.vs:.1f} kN, "
                      f"d = {dv * 100:.1f} cm; φ = 0.75; {s_req}.{tope} " + zona.vu.detalle(),
                      texto_cita="§22.5.5.1, Tabla 22.5.5.1 y §22.5.8.5.3 (p. 406 y 412)")
        vs_req = formulas.vs_requerido(zona.vu.valor, zona.vc)
        if zona is zonas[0]:
            lista.agregar(g, "Vs requerido ≤ 8√f'c·bw·d", vs_req, "≤", formulas.vn_maximo(fc, c.b, dv, 0.0), "fuerza",
                          "22.5.1.2", "si no, la sección es chica para el cortante")
        av_min = formulas.av_minimo_por_s(fc, fyt, c.b) * zona.s
        if formulas.necesita_av_min(zona.vu.valor, fc, c.b, dv):
            lista.agregar(g, "Av ≥ Av,min", av, "≥", av_min, "area", "9.6.3.1",
                          "hace falta: Vu > φλ√f'c·bw·d. Av,min = el mayor de 0.75√f'c·bw·s/fyt y 50·bw·s/fyt "
                          "(Tabla 9.6.3.4)" + ("" if c.estribo else "; la sección no tiene estribos"),
                          texto_cita="§9.6.3.1 y Tabla 9.6.3.4 (p. 138 y 140)")
        else:
            lista.agregar(g, "Av ≥ Av,min", av, "≥", av_min, "area", "9.6.3.1",
                          "no hace falta: Vu ≤ φλ√f'c·bw·d", tipo="informativa", cumple=True,
                          texto_cita="§9.6.3.1 y Tabla 9.6.3.4 (p. 138 y 140)")
        if c.estribo:
            largo, ancho = formulas.s_maxima(vs_req, fc, c.b, dv)
            alto = vs_req > 4 * math.sqrt(fc / cc.PSI) * cc.PSI * c.b * dv
            fila = "Vs > 4√f'c·bw·d: d/4 y 12 in" if alto else "Vs ≤ 4√f'c·bw·d: d/2 y 24 in"
            lista.agregar(g, "Separación entre estribos ≤ s máx", zona.s, "≤", largo, "seccion", "9.7.6.2.2",
                          fila, texto_cita="Tabla 9.7.6.2.2 (p. 149)")
            lista.agregar(g, "Separación ≤ la máxima permitida", zona.s, "≤", zona.s_maxima, "seccion", "9.7.6.2.2",
                          f"la menor de la que pide Vu, la Tabla 9.7.6.2.2, la de Av,min"
                          f"{' y las de pórtico especial' if especial else ''}: manda {zona.manda}",
                          tipo="informativa", cumple=zona.s <= zona.s_maxima * (1 + 1e-6),
                          texto_cita="§22.5.8.5.3, Tablas 9.6.3.4 y 9.7.6.2.2" + (" y §18.6.4" if especial else ""))
            ramas = cc.ramas_viga(c)
            separacion = max(b - a for a, b in zip(ramas, ramas[1:]))
            fila = "Vs > 4√f'c·bw·d: el menor de d/2 y 12 in" if alto else "Vs ≤ 4√f'c·bw·d: el menor de d y 24 in"
            lista.agregar(g, "Distancia entre ramas a lo ancho ≤ máx", separacion, "≤", ancho, "seccion",
                          "9.7.6.2.2", f"{c.ramas} ramas; de centro a centro, entre las ramas de un mismo estribo "
                          f"(no depende de s); {fila}",
                          texto_cita="Tabla 9.7.6.2.2 (p. 149)")
        if zona.zona == "extremos":
            lista.agregar(g, "Distancia de extremos ≥ la necesaria", z_ext, "≥", d.zona_necesaria, "seccion",
                          "18.6.4.1", f"desde cada cara, hasta donde |Vu| baja a φVn del centro = "
                          f"{zonas[1].phi_vn:.1f} kN (con las 13 combinaciones); "
                          f"{'2h, por defecto' if not c.zona_extremo else 'la dada'}.",
                          tipo="informativa", cumple=z_ext >= d.zona_necesaria - 1e-9,
                          texto_cita="§18.6.4.1(a) (p. 304)")
    if len(zonas) == 1 and cc.tiene_zonas(c):
        lista.agregar("Cortante", "Zonas de estribos: no caben", 2 * z_ext, "≤", d.ln, "seccion", "18.6.4.1",
                      "las dos zonas de extremos no dejan centro, o le dejan menos que su separación (no cabría un "
                      "estribo): toda la viga va con la separación de los extremos",
                      tipo="informativa", cumple=None, texto_cita="§18.6.4.1(a) (p. 304)")

    # ---- Pórtico especial (§18.6.3 y §18.6.4)
    if especial:
        _comprobar_especial(d, c, lista)

    # ---- Viga continua
    from modelo.vigas_continuas import diferencias
    for nombre, cumple, detalle in diferencias(modelo, d.eid):
        lista.agregar("Viga continua", nombre, 1.0 if cumple else 0.0, "", None, "", "9.7.3.1",
                      detalle, tipo="obligatoria", cumple=cumple, texto_cita="despiece continuo (decisión del usuario)")

    # ---- Deflexión
    g = "Deflexión"
    divisor = 480 if modelo.vigas_fragiles else 240
    lista.agregar(g, f"λΔ·ΔD ≤ ℓn/{divisor}", d.delta_largo, "≤", d.ln / divisor, "desplazamiento", "24.2.2",
                  f"Ma = {d.ma.valor:.2f} kN·m (carga muerta), Ie = {d.ie / d.ig:.3f}·Ig, ΔD inmediata = "
                  f"{d.delta_d * 1000:.2f} mm; λΔ = {d.lambda_d:.4f} (ξ = {XI_LARGO_PLAZO:g}, ρ' = {d.rho_prima:.5f} "
                  f"con las barras de arriba a media luz); ℓn/{divisor}: "
                  f"{'sostiene' if modelo.vigas_fragiles else 'no sostiene'} elementos que se dañan",
                  texto_cita="Tabla 24.2.2, §24.2.3.7 y Ec. 24.2.4.1.1 (p. 458 a 460)")
    lista.agregar(g, "ΔL inmediata ≤ ℓn/360", d.delta_l, "≤", d.ln / 360, "desplazamiento", "24.2.2",
                  f"Δ(D + L) − Δ(D), cada una con su Ie (Ie(D + L) = {d.ie_l / d.ig:.3f}·Ig). La fila de ℓ/480 de la "
                  "tabla suma esta ΔL a la diferida; la hoja revisa solo la de la carga muerta",
                  tipo="recomendada", texto_cita="Tabla 24.2.2 (p. 458)")
    return lista


def _solo_corridas(d, arriba):
    """La demanda (Mu ≥ 0) en los puntos donde en esa cara solo están las corridas."""
    abajo, arr = d.barras_en(d.x)
    c = d.concreto
    if arriba:
        return np.maximum(-d.my_min, 0.0)[arr == c.n_sup]
    return np.maximum(d.my_max, 0.0)[abajo == c.nx]


def _v_en(d, x):
    """El cortante de diseño en x (el mayor |Vu| de las 13 o, en pórtico especial, Ve si es mayor),
    interpolado entre los puntos de la viga."""
    return float(np.interp(x, np.asarray(d.x, dtype=float), d.v_diseno if d.v_diseno is not None else d.v_max))


def _comprobar_bastones(modelo, d, c, lista):
    """Largo de cada bastón contra el necesario, el corte en zona de tracción (§9.7.3.5(a)) y lo que debe
    seguir corrido (§9.7.3.8)."""
    g = "Bastones y cortes"
    li, lj, linf = cc.largos_bastones(c, d.xi, d.xj)
    for clave, k, largo, nombre in (("i", c.bastones_i, li, "arriba en i"), ("j", c.bastones_j, lj, "arriba en j"),
                                    ("inf", c.bastones_inf, linf, "abajo")):
        nec = d.necesarios.get(clave, Necesario())
        if k:
            cita = "§9.7.3.3 y §25.4.2.4 (p. 143 y 475)"
            lista.agregar(g, f"Bastones {nombre}: largo ≥ el necesario", largo, "≥", nec.largo, "longitud",
                          "9.7.3.3", f"{k} #{c.barra if clave == 'inf' else c.barra_sup}"
                          f"{' centrados entre las caras' if clave == 'inf' else ' desde la cara'}; manda: {nec.manda}"
                          + (" (largo 0: ℓn/3)" if clave != "inf" and not (c.largo_i if clave == 'i' else c.largo_j)
                             else ""), texto_cita=cita)
        if nec.cantidad is None or (nec.cantidad and nec.cantidad > nec.presentes):
            falta = ("ni con dos capas alcanza: más corridas o barras más gruesas" if nec.cantidad is None
                     else f"hacen falta {nec.cantidad} (hay {nec.presentes})")
            lista.agregar(g, f"Bastones {nombre}: cantidad", nec.presentes, "≥",
                          nec.cantidad if nec.cantidad is not None else nec.presentes + 1,
                          "", "9.5.1.1", f"para φMn ≥ Mu en {'el centro' if clave == 'inf' else 'la cara'}: {falta}",
                          tipo="informativa", cumple=False)
        llegan = clave != "inf" and (cc.llega_al_otro(c, "i", d.xi, d.xj) or cc.llega_al_otro(c, "j", d.xi, d.xj))
        if nec.cruza and not llegan:
            lista.agregar(g, f"Corridas {'de abajo' if clave == 'inf' else 'de arriba'}: alcanzan fuera de los "
                          "bastones", 0.0, "", None, "", "9.5.1.1", nec.manda, tipo="informativa", cumple=False)
    # El corte en zona de tracción: Vu ≤ (2/3)φVn (§9.7.3.5(a))
    for clave, nombre in (("i", "arriba en i"), ("j", "arriba en j"), ("inf", "abajo")):
        if clave not in d.cortes:
            continue
        for x in (d.cortes[clave] if clave == "inf" else (d.cortes[clave],)):
            if not d.xi + 1e-9 < x < d.xj - 1e-9:
                continue
            m_max = float(np.interp(x, d.x, d.my_max))
            m_min = float(np.interp(x, d.x, d.my_min))
            traccion = m_max > 1e-9 if clave == "inf" else m_min < -1e-9
            if not traccion:
                continue
            vu, phi_vn = _v_en(d, x), float(d.phi_vn_en(np.array([x]))[0])
            lista.agregar(g, f"Corte {nombre} en tracción: Vu ≤ ⅔φVn", vu, "≤", 2 / 3 * phi_vn, "fuerza", "9.7.3.5",
                          f"el bastón termina a {min(x - d.xi, d.xj - x):.2f} m de la cara más cercana, donde esa "
                          "cara de la viga está en tracción con alguna de las 13; si no, se cumple "
                          "§9.7.3.5(b) o (c), que el programa no revisa", texto_cita="§9.7.3.5(a) (p. 144)")
    # Lo que sigue corrido
    for lado, k in (("i", c.bastones_i), ("j", c.bastones_j)):
        if k:
            lista.agregar(g, f"Corridas de arriba ≥ ⅓ del acero del apoyo {lado}", c.n_sup, "≥", (c.n_sup + k) / 3, "",
                          "9.7.3.8.4", f"{c.n_sup} de {c.n_sup + k} #{c.barra_sup}: al menos un tercio sigue más allá "
                          "del punto de inflexión (las corridas siguen en todo el claro)",
                          texto_cita="§9.7.3.8.4 (p. 146)")
    if c.bastones_inf:
        fraccion, cita = ((1 / 3, "§9.7.3.8.1 (p. 144)") if d.condicion == "simple" else (1 / 4, "§9.7.3.8.2 (p. 144)"))
        lista.agregar(g, f"Corridas de abajo ≥ {'⅓' if fraccion > 0.3 else '¼'} del acero de abajo", c.nx, "≥",
                      fraccion * (c.nx + c.bastones_inf), "", "9.7.3.8.2",
                      f"{c.nx} de {c.nx + c.bastones_inf} #{c.barra} entran en los apoyos", texto_cita=cita)


def _comprobar_especial(d, c, lista):
    """Lo de pórtico especial que depende del acero y de los estribos (§18.6.3 y §18.6.4)."""
    g = "Pórtico especial (§18.6)"
    limite = 0.02 if c.fy > 60 * cc.KSI * (1 + 1e-6) else 0.025
    for arriba, nombre in ((True, "arriba"), (False, "abajo")):
        cuantas = d.mas_barras(arriba)
        s = cc.en_tramo(c, c.nx, cuantas) if arriba else cc.en_tramo(c, cuantas, c.n_sup)
        dd = cc.peraltes_viga(s, arriba)[1]
        rho = (cc.area_superior(s) if arriba else cc.area_inferior(s)) / (c.b * dd)
        lista.agregar(g, f"ρ {nombre} ≤ {limite}", rho, "≤", limite, "", "18.6.3.1",
                      f"con {cuantas} barras (la mayor cantidad), d = {dd * 100:.1f} cm")
    # §18.6.3.2: en cada cara, Mn+ ≥ Mn−/2; en toda sección, Mn ≥ ¼ del mayor de las caras
    mn_pos_cara = d.capacidad_pos[c.nx].mn
    arriba_cara = {lado: cc.arriba_en_cara(c, lado, d.xi, d.xj) for lado in ("i", "j")}
    caras = {lado: d.capacidad_neg[n].mn for lado, n in arriba_cara.items()}
    for lado, mn_neg in caras.items():
        lista.agregar(g, f"Cara {lado}: Mn+ ≥ Mn−/2", mn_pos_cara, "≥", mn_neg / 2, "momento", "18.6.3.2",
                      f"Mn+ con las {c.nx} corridas de abajo (las que llegan a la cara), Mn− con "
                      f"{arriba_cara[lado]} arriba")
    mayor = max(mn_pos_cara, *caras.values())
    menor = min(d.capacidad_pos[c.nx].mn, d.capacidad_neg[c.n_sup].mn)
    lista.agregar(g, "En toda sección: Mn ≥ ¼ del mayor de las caras", menor, "≥", mayor / 4, "momento", "18.6.3.2",
                  "el menor de Mn+ y Mn− con las corridas, contra el mayor Mn de las caras")
    # §18.6.5: el cortante por capacidad (ya está en el Vu de cada zona de cortante)
    if not d.entre_columnas:
        lista.agregar(g, "Cortante por capacidad Ve: no aplica", 0.0, "", None, "", "18.6.5.1",
                      "a uno de sus nodos no llega una columna (un alero o la cumbrera): no hay rótulas en las dos "
                      "caras; se diseña con el Vu de las 13", tipo="informativa", cumple=None,
                      texto_cita="§18.6.5.1 (p. 305)")
    if d.mpr:
        lista.agregar(g, "Cortante por capacidad Ve", d.ve.valor, "", None, "fuerza", "18.6.5.1",
                      f"Mpr (1.25fy, φ = 1): cara i {d.mpr['i+']:.1f} (+) / {d.mpr['i−']:.1f} (−), cara j "
                      f"{d.mpr['j+']:.1f} (+) / {d.mpr['j−']:.1f} (−) kN·m; (Mpr−i + Mpr+j)/ℓn = {d.ve_sismo[0]:.1f} "
                      f"y (Mpr+i + Mpr−j)/ℓn = {d.ve_sismo[1]:.1f} kN, más el cortante de (1.2 + 0.2SDS)D + L como "
                      f"viga simple. Es el Vu de las zonas donde supera al de las 13. " + d.ve.detalle(),
                      tipo="informativa", cumple=None, texto_cita="§18.6.5.1 (p. 305)")
        lista.agregar(g, "Vc = 0 en 2h" if d.vc_cero else "Vc en 2h (no se anula)", 1.0 if d.vc_cero else 0.0, "",
                      None, "", "18.6.5.2", d.motivo_vc + (
                          "; sin zonas de estribos, Vc = 0 en toda la viga (del lado seguro)"
                          if d.vc_cero and not cc.tiene_zonas(c) else ""),
                      tipo="informativa", cumple=None, texto_cita="§18.6.5.2 (p. 305–306)")
    if not c.estribo:
        lista.agregar(g, "Estribos (aros en 2h)", 0.0, "", None, "", "18.6.4.1", "la viga no tiene estribos",
                      tipo="obligatoria", cumple=False)
        return
    for arriba in (False, True):
        sin_apoyo, libre, separacion, detalle = apoyo_lateral(c, arriba)
        nombre = "arriba" if arriba else "abajo"
        lista.agregar(g, f"Barras {nombre} con apoyo lateral", 0.0 if sin_apoyo else 1.0, "", None, "", "18.6.4.2",
                      detalle, tipo="obligatoria", cumple=not sin_apoyo and libre <= APOYO_LATERAL_LIBRE + 1e-9
                      and separacion <= APOYO_LATERAL_SEPARACION + 1e-9,
                      texto_cita="§18.6.4.2 (p. 304) y §25.7.2.3 (p. 501)")
    z_ext = cc.zona_extremo(c)
    if cc.tiene_zonas(c):
        lista.agregar(g, "Zona de extremos ≥ 2h", z_ext, "≥", 2 * c.h, "seccion", "18.6.4.1",
                      "aros en 2h desde la cara de la columna, a los dos lados (§18.6.4.1(a))")
    primera = d.zonas[0]
    db = formulas.diametro_barra(min(c.barra, c.barra_sup))
    veces = 5 if c.fy > 60 * cc.KSI * (1 + 1e-6) else 6
    tope = min(primera.d / 4, 6 * PULGADA, veces * db)
    lista.agregar(g, "Aros en 2h: s ≤ d/4, 6 in y " + f"{veces}db", c.s_estribo, "≤", tope, "seccion", "18.6.4.4",
                  f"d/4 = {primera.d / 4 * 100:.1f} cm, 6 in = 15.2 cm, {veces}db = {veces * db * 100:.1f} cm (la barra "
                  "longitudinal más delgada); el primero a no más de 2 in de la cara")
    if cc.tiene_zonas(c) and len(d.zonas) > 1:
        centro = d.zonas[1]
        lista.agregar(g, "Fuera de 2h: s ≤ d/2", c.s_centro, "≤", centro.d / 2, "seccion", "18.6.4.6",
                      "estribos con ganchos sísmicos en el resto de la viga")


def apoyo_lateral(c, arriba):
    """§18.6.4.2 con §25.7.2.3: en la capa de afuera (abajo o arriba), las barras que tienen una rama del
    estribo (las esquinas y los ganchos, cc.ramas_viga, a menos de un diámetro de la barra). Devuelve
    (dos seguidas sin apoyo: bool, la mayor distancia libre de una sin apoyo a una apoyada (m), la mayor
    separación entre apoyadas (m), el detalle)."""
    numero = c.barra_sup if arriba else c.barra
    db = formulas.diametro_barra(numero)
    borde = c.recubrimiento + cc._d_estribo(c.estribo) + db / 2
    z_afuera = c.h - borde if arriba else borde
    xs = sorted({round(y, 6) for y, z, _n in cc.barras_viga(c) if abs(z - z_afuera) < 1e-6})
    ramas = cc.ramas_viga(c)
    apoyada = [any(abs(x - r) <= db for r in ramas) or k in (0, len(xs) - 1) for k, x in enumerate(xs)]
    seguidas = any(not a and not b for a, b in zip(apoyada, apoyada[1:]))
    libre, separacion = 0.0, 0.0
    puestas = [x for x, a in zip(xs, apoyada) if a]
    for x, a in zip(xs, apoyada):
        if not a:
            libre = max(libre, min(abs(x - y) for y in puestas) - db)
    separacion = max((b - a for a, b in zip(puestas, puestas[1:])), default=0.0)
    detalle = (f"{len(xs)} barras #{numero} en la capa de afuera, {sum(apoyada)} con una rama ({c.ramas} ramas): "
               f"{'hay dos seguidas sin apoyo' if seguidas else 'una de por medio, al menos'}; la mayor distancia "
               f"libre de una sin apoyo a una apoyada, {libre * 100:.1f} cm (≤ 6 in = 15.2 cm); entre apoyadas, "
               f"{separacion * 100:.1f} cm (≤ 14 in = 35.6 cm)")
    return seguidas, libre, separacion, detalle


# ---------------------------------------------------------------- D/C
def relacion_viga(modelo, d, rc):
    """(D/C de flexión, D/C de cortante) de la viga con los resultados rc (un caso o una combinación),
    entre sus caras, con la capacidad de cada punto."""
    if d.error:
        return math.nan, math.nan
    f = diagramas.internas(d.largo, rc.res.fuerzas[d.eid], rc.cargas_locales.get(d.eid, []), d.x, d.lado)
    my, vz = np.asarray(f["My"], dtype=float), np.asarray(f["Vz"], dtype=float)
    return float(curva_dc(d, "My", my, d.x).max()), float(curva_dc(d, "Vz", vz, d.x).max())


def curva_dc(d, componente, valores, x=None):
    """D/C a lo largo de la viga para los valores de un diagrama: "My" (Mu/φMn+ donde My > 0 y −Mu/φMn−
    donde no, con las barras que hay en cada x; sin x, las del punto que manda) o "Vz" (|Vu|/φVn, con el φVn
    de la zona de estribos de cada x; sin x, el de la cara). None con otro componente o si la viga no se
    diseñó."""
    if d.error:
        return None
    v = np.asarray(valores, dtype=float)
    if componente == "My":
        if x is None:
            pos, neg = d.flexion_pos.phi_mn, d.flexion_neg.phi_mn
        else:
            pos, neg = d.phi_mn_en(np.broadcast_to(np.asarray(x, dtype=float), v.shape).ravel())
            pos, neg = pos.reshape(v.shape), neg.reshape(v.shape)
        return np.where(v >= 0, v / pos, -v / neg)
    if componente == "Vz":
        v = np.abs(v)
        if d.v_ve is not None and x is not None:         # en pórtico especial, el cortante de diseño es ≥ Ve
            v = np.maximum(v, np.interp(np.asarray(x, dtype=float), np.asarray(d.x, dtype=float), d.v_ve))
        return v / (d.phi_vn if x is None else d.phi_vn_en(x))
    return None


def dc_a_lo_largo(d, componente, resultados):
    """(x, D/C) de la viga entre sus caras, en los mismos puntos del diseño (d.x, con las caras): con los
    resultados de un caso o una combinación, o el mayor de varios (la envolvente de diseño: las 13). Su
    máximo con las 13 es el D/C de flexión ("My") o de cortante ("Vz") del diseño. None si la viga no se
    diseñó o con otro componente."""
    if d.error or componente not in ("My", "Vz"):
        return None
    dc = None
    for rc in resultados:
        f = diagramas.internas(d.largo, rc.res.fuerzas[d.eid], rc.cargas_locales.get(d.eid, []), d.x, d.lado)
        valores = curva_dc(d, componente, f[componente], d.x)
        dc = valores if dc is None else np.maximum(dc, valores)
    return np.asarray(d.x, dtype=float), dc


def relaciones(vigas, columnas, que, clave=None, modelo=None, rc=None):
    """{ID de barra: D/C} para pintar las barras: que = "flexion" (vigas por flexión y columnas por P–M)
    o "cortante" (solo vigas). Con clave y rc (una combinación de resistencia a la vista: su clave en
    combinaciones.aplicables y sus resultados), el D/C de esa combinación; sin ellas, el de diseño (la
    envolvente de las 13)."""
    salida = {}
    for eid, d in vigas.items():
        if d.error:
            continue
        if rc is not None:
            flexion, cortante = relacion_viga(modelo, d, rc)
        else:
            flexion, cortante = d.dc_flexion, d.dc_cortante
        salida[eid] = flexion if que == "flexion" else cortante
    if que == "flexion":
        for eid, r in columnas.items():
            if not r.error:
                salida[eid] = r.dc if clave is None else r.de(clave)
    return salida


def curvas_dc(vigas, columnas, que, modelo, resultados, puntos_columna=9):
    """{ID de barra: (x, D/C)} a lo largo de cada barra, para pintarlas en degradado (pedido del usuario,
    2026-12-10): que = "flexion" (vigas por flexión, Mu/φMn con las barras de cada punto, y columnas por P–M
    radial) o "cortante" (vigas, Vu/φVn). resultados: los ResultadoCaso que se miran (una combinación, o las 13
    de la envolvente de diseño: en cada punto, el mayor). Una viga, en los puntos de su diseño entre las caras
    (dentro del nudo, quien dibuja usa el de la cara); una columna, en puntos_columna puntos parejos (su momento
    varía en línea recta: no lleva cargas transversales). Su máximo es el D/C de relaciones."""
    from modelo.interaccion import dc_columna_en
    componente = "My" if que == "flexion" else "Vz"
    salida = {}
    for eid, d in vigas.items():
        curva = None if d.error else dc_a_lo_largo(d, componente, resultados)
        if curva is None:
            continue
        x, dc = curva
        finitos = np.isfinite(dc)
        if finitos.any():
            salida[eid] = (x[finitos], dc[finitos])
    if que == "flexion":
        for eid, r in columnas.items():
            if r.error:
                continue
            x = np.linspace(0.0, geometria(modelo, eid)[2], puntos_columna)
            dc = None
            for rc in resultados:
                curva = dc_columna_en(modelo, rc, eid, x)
                if curva is None:
                    break
                dc = curva[1] if dc is None else np.maximum(dc, curva[1])
            if dc is not None:
                salida[eid] = (x, dc)
    return salida
