"""Diseño de las vigas de concreto del modelo 3D: flexión, cortante y deflexión por carga muerta, como
la hoja de SMath del usuario (respaldo/VIGAS.sm), y la relación demanda/capacidad (D/C) de vigas y
columnas para pintarlas.

No es cálculo: junta los resultados del análisis (modelo/analisis.py) y llama a las fórmulas de
calculo/diseno/viga.py; las comparaciones (cumple o no) y sus textos viven aquí. ACI 318-19, páginas
del PDF de docs/codigos/.

Qué se diseña: las barras que no son columnas (no verticales) con una sección de **viga** de concreto
(forma "viga", modelo/concreto.py). Una rectangular de columna o una T no se diseñan aquí.

1. Caras (§9.4.2.1 y §9.4.3.1, p. 132): en cada extremo, la mitad del ancho de la columna que llega al
   nodo, en la dirección de la viga (sin columna, la cara es el nodo). ℓn = L − las dos mitades.
2. Demanda: las 13 combinaciones de resistencia (combinaciones.aplicables), por superposición, con My
   y Vz locales (h va en z local: vale con cualquier giro α). Entre las caras: Mu+ = el mayor My, Mu− =
   el mayor −My (normalmente en una cara) y Vu = el mayor |Vz|, cada uno con su combinación.
3. Capacidad: φMn+ con las barras de abajo y φMn− con todas las de arriba (el acero de arriba se toma
   corrido), con dt (la capa de afuera) y d (el centroide), sin acero en compresión. Cortante con d−:
   Vc de la Tabla 22.5.5.1 (con Av ≥ Av,min, el mayor de (a) y (b); sin, la (c)), Vs = Av·fyt·d/s con
   Av = ramas × área del estribo y fyt ≤ 60 ksi (Tabla 20.2.2.4(a)), φVn = 0.75·(Vc + Vs). Con los
   estribos en zonas (modelo/concreto.zonas_viga: s de los extremos en zona_extremo desde cada cara, 2h
   por defecto, y s del centro), cada zona con su Vs, su φVn y su Vu (el mayor |Vz| en sus puntos: en los
   extremos, el de la cara; en el centro, el del borde de la zona), y el largo de la zona de extremos que
   hace falta (hasta donde |Vu| baja a φVn del centro), informativo.
4. Deflexión por carga muerta (como la hoja): Ma = el mayor momento positivo de la carga muerta (D)
   entre las caras, con las fuerzas del análisis de siempre; Ie de la Tabla 24.2.3.5 con Icr de las
   barras de abajo, a media luz (§24.2.3.7, p. 459). El modelo se vuelve a resolver con Ie/Ig en cada
   viga diseñada (las demás barras con Ig) y Δ_D se mide desde la cuerda entre los extremos de la viga.
   λΔ = ξ/(1 + 50ρ') (Ec. 24.2.4.1.1) con ξ = 2 y ρ' de las barras corridas de arriba (en b·d+).
   λΔ·Δ_D ≤ ℓn/480 si sostiene elementos que se dañan, o ℓn/240 (Modelo.vigas_fragiles; Tabla 24.2.2).
   Además, recomendada: la ΔL inmediata (D + L con su Ie, menos D) contra ℓn/360.
5. D/C: flexión = el mayor de Mu+/φMn+ y Mu−/φMn−; cortante = Vu/φVn (con zonas, el mayor de las zonas;
   a lo largo de la viga, con el φVn de cada punto: DisenoViga.phi_vn_en).
"""
import math
from dataclasses import dataclass, field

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
MUERTA = Combinacion("Carga muerta (D)", {"D": 1.0})
MUERTA_VIVA = Combinacion("D + L (servicio)", {"D": 1.0, "L": 1.0})


@dataclass
class ZonaCortante:
    """Una zona de estribos de una viga: "extremos" (los dos tramos de la zona de extremos, uno desde cada
    cara), "centro", o "" (toda la viga, con estribos uniformes o sin estribos), con su capacidad y su Vu."""
    zona: str
    tramos: list                       # [(x0, x1)], m desde el nodo i
    s: float                           # separación de sus estribos (0 sin estribos)
    vc: float = 0.0
    ecuacion_vc: str = ""
    vs: float = 0.0
    phi_vn: float = 0.0
    s_requerida: float = math.inf
    vu: Valor = field(default_factory=Valor)

    def contiene(self, x, tol=1e-9):
        """Máscara de los puntos x que caen en la zona (los bordes, en las dos zonas que separan)."""
        x = np.asarray(x, dtype=float)
        return np.logical_or.reduce([(x >= a - tol) & (x <= b + tol) for a, b in self.tramos])


@dataclass
class DisenoViga:
    """El diseño de una viga: caras, demandas con su combinación, capacidades, deflexión y comprobaciones."""
    eid: int
    concreto: object
    largo: float = 0.0
    xi: float = 0.0                    # la cara del nodo i (m desde el nodo i)
    xj: float = 0.0                    # la cara del nodo j (m desde el nodo i)
    flexion_pos: object = None         # calculo.diseno.viga.Flexion
    flexion_neg: object = None
    d_cortante: float = 0.0
    vc: float = 0.0
    ecuacion_vc: str = ""
    vs: float = 0.0
    phi_vn: float = 0.0
    s_requerida: float = math.inf
    mu_pos: Valor = field(default_factory=Valor)
    mu_neg: Valor = field(default_factory=Valor)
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
    condicion: str = ""                # la de la Tabla 9.3.1.1: "simple", "un_extremo", "ambos" o "voladizo"
    zonas: list = field(default_factory=list)            # [ZonaCortante]: una (uniforme) o extremos y centro
    zona_necesaria: float = 0.0        # con zonas: el largo de la zona de extremos que hace falta (m)
    comprobaciones: list = field(default_factory=list)
    error: str = ""
    x: object = field(default=None, repr=False)          # los puntos entre las caras donde se evalúa
    lado: object = field(default=None, repr=False)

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
    if modelo.es_columna(eid):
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
    """(x, lado) entre las caras: las caras y los puntos de los diagramas que caen entre ellas (con los dos
    lados de cada carga puntual), más los bordes entre zonas de estribos."""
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
        todas = [carga for rc in resultados.values() for carga in rc.cargas_locales.get(eid, [])]
        d.zonas, bordes = _zonas(c, d.xi, d.xj)
        d.x, d.lado = _puntos(d.largo, todas, d.xi, d.xj, bordes)
        # ---- Demanda: las 13 combinaciones
        n = len(d.x)
        mascaras = [z.contiene(d.x) for z in d.zonas]
        cortantes = []
        for clave, rc in combinados.items():
            f = diagramas.internas(d.largo, rc.res.fuerzas[eid], rc.cargas_locales.get(eid, []), d.x, d.lado)
            my, vz, mz, pu = (np.asarray(f[k], dtype=float) for k in ("My", "Vz", "Mz", "N"))
            nombre = nombres.get(clave, rc.nombre)
            for valor, idx, campo in ((my.max(), int(my.argmax()), "mu_pos"), (-my.min(), int(my.argmin()), "mu_neg"),
                                      (np.abs(vz).max(), int(np.abs(vz).argmax()), "vu"),
                                      (-pu.min(), int(pu.argmin()), "pu"),
                                      (np.abs(mz).max(), int(np.abs(mz).argmax()), "mz")):
                if float(valor) > getattr(d, campo).valor:
                    setattr(d, campo, Valor(float(valor), lugar=_lugar(idx, n), combinacion=nombre))
            absoluto = np.abs(vz)
            cortantes.append(absoluto)
            for z, mascara in zip(d.zonas, mascaras):
                idx = int(np.argmax(np.where(mascara, absoluto, -1.0)))
                if float(absoluto[idx]) > z.vu.valor:
                    z.vu = Valor(float(absoluto[idx]), lugar=_lugar_en(d, idx), combinacion=nombre)
        # ---- Capacidad
        dt_p, d_p = cc.peraltes_viga(c)
        dt_n, d_n = cc.peraltes_viga(c, arriba=True)
        d.flexion_pos = formulas.flexion(cc.area_inferior(c), d_p, c.fc, c.fy, c.b, dt=dt_p)
        d.flexion_neg = formulas.flexion(cc.area_superior(c), d_n, c.fc, c.fy, c.b, dt=dt_n)
        d.d_cortante = d_n
        fyt = min(c.fyt, FYT_MAXIMO_CORTANTE)
        av = c.ramas * formulas.area_barra(c.estribo) if c.estribo else 0.0
        for z in d.zonas:                    # cada zona con su s: Vc (Av,min depende de s), Vs y φVn
            con_min = bool(c.estribo) and av / z.s >= formulas.av_minimo_por_s(c.fc, fyt, c.b) - 1e-12
            z.vc, z.ecuacion_vc = formulas.vc(c.fc, c.b, d_n, cc.area_superior(c), con_min)
            z.vs = formulas.vs(av, fyt, d_n, z.s) if c.estribo else 0.0
            z.phi_vn = formulas.PHI_CORTANTE * (z.vc + z.vs)
            z.s_requerida = (formulas.s_requerida(av, fyt, d_n, formulas.vs_requerido(z.vu.valor, z.vc))
                             if av else math.inf)
        primera = d.zonas[0]                 # los extremos (o toda la viga): los de la cara
        d.vc, d.ecuacion_vc, d.vs, d.phi_vn = primera.vc, primera.ecuacion_vc, primera.vs, primera.phi_vn
        d.s_requerida = (formulas.s_requerida(av, fyt, d_n, formulas.vs_requerido(d.vu.valor, d.vc))
                         if av else math.inf)
        if len(d.zonas) > 1:
            d.zona_necesaria = _zona_necesaria(np.asarray(d.x, dtype=float), cortantes, d.xi, d.xj,
                                               d.zonas[1].phi_vn)
        # ---- Servicio: Ma de D y de D + L, e Ie (a media luz, §24.2.3.7)
        for rc, campo in ((muerta, "ma"), (muerta_viva, "ma_l")):
            f = diagramas.internas(d.largo, rc.res.fuerzas[eid], rc.cargas_locales.get(eid, []), d.x, d.lado)
            my = np.asarray(f["My"], dtype=float)
            i = int(my.argmax())
            if campo == "ma":
                d.ma = Valor(max(0.0, float(my[i])), lugar=_lugar(i, n), combinacion=MUERTA.nombre)
            else:
                d.ma_l = max(0.0, float(my[i]))
        d.ig = c.b * c.h ** 3 / 12
        _fr, d.mcr = formulas.momento_agrietamiento(c.fc, d.ig, c.h / 2)
        _kd, d.icr = formulas.inercia_agrietada(cc.area_inferior(c), d_p, formulas.ES / mat.e, c.b)
        d.ie = formulas.inercia_efectiva(d.ma.valor, d.mcr, d.ig, d.icr)
        d.ie_l = formulas.inercia_efectiva(d.ma_l, d.mcr, d.ig, d.icr)
        rho_prima = cc.corridas(c) * formulas.area_barra(c.barra_sup) / (c.b * d_p)
        d.lambda_d = formulas.lambda_delta(XI_LARGO_PLAZO, rho_prima)
    except (ValueError, KeyError, ZeroDivisionError) as e:
        d.error = str(e) or "La viga no se pudo diseñar"
    return d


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
    """La lista de Comprobacion de la viga, en el orden de la hoja: geometría, flexión, cortante y
    deflexión."""
    c = d.concreto
    fc, fy = c.fc, c.fy
    lista = Lista()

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

    # ---- Flexión
    g = "Flexión"
    for signo, flex, mu, area, arriba in (("+", d.flexion_pos, d.mu_pos, cc.area_inferior(c), False),
                                          ("−", d.flexion_neg, d.mu_neg, cc.area_superior(c), True)):
        lado = "Negativo" if arriba else "Positivo"
        dt, dd = cc.peraltes_viga(c, arriba)
        lista.agregar(g, f"φMn{signo} ≥ Mu{signo}", flex.phi_mn, "≥", mu.valor, "momento", "9.5.1.1",
                      f"φ = {flex.phi:.2f}, a = {flex.a * 100:.2f} cm, c = {flex.c * 100:.2f} cm; " + mu.detalle())
        lista.agregar(g, f"{lado}: controlada por tracción εt", flex.et, "≥", flex.ety + 0.003, "", "9.3.3.1",
                      f"εt en la capa de afuera (dt = {dt * 100:.2f} cm) ≥ εty + 0.003 (Tabla 21.2.2)")
        asmin = formulas.as_minimo(fc, fy, c.b, dd)
        asreq = formulas.as_requerido(mu.valor, dd, fc, fy, c.b) or 0.0
        limite = min(asmin, 4 / 3 * asreq) if asreq else asmin
        lista.agregar(g, f"{lado}: As ≥ As,min", area, "≥", limite, "area", "9.6.1.2",
                      "el mayor de 3√f'c/fy·bw·d y 200/fy·bw·d, o 4/3 del requerido (§9.6.1.3)")
        por_capa, capas = cc.capas_viga(c, arriba)
        lista.agregar(g, f"{lado}: capas de barras", capas, "≤", CAPAS_MAXIMAS, "", "25.2.2",
                      f"{por_capa} barras por capa con separación libre ≥ el mayor de 1 in y db (§25.2.1); la hoja "
                      "pide a lo más 2 capas", tipo="recomendada", texto_cita="§25.2.1 y §25.2.2 (p. 469)")

    # ---- Cortante: en la cara o, con los estribos en zonas, en cada zona (extremos y centro)
    dv = d.d_cortante
    fyt = min(c.fyt, FYT_MAXIMO_CORTANTE)
    tope = (f" fyt = {c.fyt / cc.KSI:.0f} ksi se toma como 60 ksi (Tabla 20.2.2.4(a))."
            if c.estribo and c.fyt > FYT_MAXIMO_CORTANTE * (1 + 1e-9) else "")
    texto_vc = {"a": "(a) 2λ√f'c·bw·d", "b": "(b) 8λρw^(1/3)√f'c·bw·d", "c": "(c) 8λsλρw^(1/3)√f'c·bw·d, sin Av,min"}
    av = c.ramas * formulas.area_barra(c.estribo) if c.estribo else 0.0
    zonas = d.zonas or [ZonaCortante("", [(d.xi, d.xj)], c.s_estribo if c.estribo else 0.0, d.vc, d.ecuacion_vc,
                                     d.vs, d.phi_vn, d.s_requerida, d.vu)]
    z_ext = cc.zona_extremo(c)
    texto_zona = {"extremos": f"en los extremos ({z_ext:.2f} m desde cada cara, s = {c.s_estribo * 100:.1f} cm)",
                  "centro": f"en el centro (s = {c.s_centro * 100:.1f} cm)"}
    especial = (" En pórtico especial, 2h es la zona de aros (§18.6.4.1(a)); ahí también mandan el cortante por "
                "capacidad Ve, con Mpr (§18.6.5.1), los aros a d/4, 6 in y 6db (§18.6.4.4) y, afuera, s ≤ d/2 "
                "(§18.6.4.6), que el programa todavía no revisa (etapa 5).") if getattr(modelo, "portico_especial",
                                                                                     False) else ""
    for zona in zonas:
        g = {"extremos": "Cortante en los extremos", "centro": "Cortante en el centro"}.get(zona.zona, "Cortante")
        donde = "(en el borde de la zona)" if zona.zona == "centro" else "(en la cara)"
        previo = f"Zona {texto_zona[zona.zona]}. " if zona.zona else ""
        s_req = ("no hace falta Vs" if math.isinf(zona.s_requerida)
                 else f"s requerida = {zona.s_requerida * 100:.2f} cm")
        lista.agregar(g, f"φ(Vc + Vs) ≥ Vu {donde}", zona.phi_vn, "≥", zona.vu.valor, "fuerza", "22.5.5.1",
                      f"{previo}Vc = {zona.vc:.1f} kN con {texto_vc[zona.ecuacion_vc]}, Vs = {zona.vs:.1f} kN; "
                      f"φ = 0.75; {s_req}.{tope} " + zona.vu.detalle(),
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
                          f"{'2h, por defecto' if not c.zona_extremo else 'la dada'}." + especial,
                          tipo="informativa", cumple=z_ext >= d.zona_necesaria - 1e-9,
                          texto_cita="§18.6.4.1(a), §18.6.4.4, §18.6.4.6 y §18.6.5.1 (p. 304 y 305)")
    if len(zonas) == 1 and cc.tiene_zonas(c):
        lista.agregar("Cortante", "Zonas de estribos: no caben", 2 * z_ext, "≤", d.ln, "seccion", "18.6.4.1",
                      "las dos zonas de extremos ocupan todo ℓn: toda la viga va con la separación de los extremos",
                      tipo="informativa", cumple=None, texto_cita="§18.6.4.1(a) (p. 304)")

    # ---- Deflexión
    g = "Deflexión"
    divisor = 480 if modelo.vigas_fragiles else 240
    rho_prima = cc.corridas(c) * formulas.area_barra(c.barra_sup) / (c.b * cc.peralte_positivo(c))
    lista.agregar(g, f"λΔ·ΔD ≤ ℓn/{divisor}", d.delta_largo, "≤", d.ln / divisor, "desplazamiento", "24.2.2",
                  f"Ma = {d.ma.valor:.2f} kN·m (carga muerta), Ie = {d.ie / d.ig:.3f}·Ig, ΔD inmediata = "
                  f"{d.delta_d * 1000:.2f} mm; λΔ = {d.lambda_d:.4f} (ξ = {XI_LARGO_PLAZO:g}, ρ' = {rho_prima:.5f} con "
                  f"{cc.corridas(c)} barras corridas arriba); ℓn/{divisor}: "
                  f"{'sostiene' if modelo.vigas_fragiles else 'no sostiene'} elementos que se dañan",
                  texto_cita="Tabla 24.2.2, §24.2.3.7 y Ec. 24.2.4.1.1 (p. 458 a 460)")
    lista.agregar(g, "ΔL inmediata ≤ ℓn/360", d.delta_l, "≤", d.ln / 360, "desplazamiento", "24.2.2",
                  f"Δ(D + L) − Δ(D), cada una con su Ie (Ie(D + L) = {d.ie_l / d.ig:.3f}·Ig). La fila de ℓ/480 de la "
                  "tabla suma esta ΔL a la diferida; la hoja revisa solo la de la carga muerta",
                  tipo="recomendada", texto_cita="Tabla 24.2.2 (p. 458)")
    return lista


# ---------------------------------------------------------------- D/C
def relacion_viga(modelo, d, rc):
    """(D/C de flexión, D/C de cortante) de la viga con los resultados rc (un caso o una combinación),
    entre sus caras."""
    if d.error:
        return math.nan, math.nan
    f = diagramas.internas(d.largo, rc.res.fuerzas[d.eid], rc.cargas_locales.get(d.eid, []), d.x, d.lado)
    my, vz = np.asarray(f["My"], dtype=float), np.asarray(f["Vz"], dtype=float)
    return (max(_cociente(float(my.max()), d.flexion_pos.phi_mn), _cociente(float(-my.min()), d.flexion_neg.phi_mn)),
            float((np.abs(vz) / d.phi_vn_en(d.x)).max()))


def curva_dc(d, componente, valores, x=None):
    """D/C a lo largo de la viga para los valores de un diagrama: "My" (Mu/φMn+ donde My > 0 y
    −Mu/φMn− donde no) o "Vz" (|Vu|/φVn, con el φVn de la zona de estribos de cada x; sin x, el de la
    cara). None con otro componente o si la viga no se diseñó."""
    if d.error:
        return None
    v = np.asarray(valores, dtype=float)
    if componente == "My":
        return np.where(v >= 0, v / d.flexion_pos.phi_mn, -v / d.flexion_neg.phi_mn)
    if componente == "Vz":
        return np.abs(v) / (d.phi_vn if x is None else d.phi_vn_en(x))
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
