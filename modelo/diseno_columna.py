"""Estribos de las columnas de concreto del modelo 3D: cortante (con Ve por capacidad en pórtico especial),
confinamiento y detallado (etapa 4, diciembre de 2026).

No es cálculo: junta los resultados del análisis (modelo/analisis.py) y el diagrama de interacción
(modelo/interaccion.py) y llama a las fórmulas de calculo/diseno/columna.py y calculo/diseno/viga.py; las
comparaciones y sus textos viven aquí. ACI 318-19, páginas del PDF de docs/codigos/.

Qué se diseña: las columnas (barras verticales) con sección rectangular de concreto. Sus estribos son un dato
de la sección (modelo/concreto.py: estribo, s en la zona confinada lo y afuera, lo, ramas paralelas a h y a b);
aquí solo se revisan.

1. Caras y ℓu: en cada nodo, la mitad del peralte de la viga más alta que llega (sin viga, la cara es el
   nodo); ℓu = la distancia entre las caras. lo: la de la sección o, si es 0, la mínima de §18.7.5.1.
2. Dos direcciones (las de la sección): "z", el cortante Vz a lo largo de h (flexión My, el corte de 90° del
   diagrama), lo toman las `ramas` paralelas a h, con d = h − d' y bw = b; "y", el Vy a lo largo de b (Mz,
   0°), las `ramas_b`, con d = b − d' y bw = h.
3. Vu: el mayor |V| entre las caras con las 13 combinaciones, en cada zona. En pórtico especial, Ve
   (§18.7.6.1.1, p. 312) = (M abajo + M arriba)/ℓu, con M en cada extremo el Mpr de la columna (el mayor Mn
   del diagrama nominal con 1.25fy, φ = 1, en el rango de Pu de las 13 en los extremos) o, si es menor, lo que
   le pueden dar las vigas del nudo ("need not exceed", la misma cláusula): ΣMpr de las vigas (sección de
   viga) que llegan al nudo en esa dirección, en el sentido del sismo que da más (Mpr− de un lado y Mpr+ del
   otro), repartido por partes iguales entre las columnas del nudo (en el marco del ejemplo son iguales; en
   general se reparte por rigidez). El cortante de diseño es el mayor de Ve y el Vu del análisis. Sin ese
   tope, las columnas de 70 × 70 del marco pedían más Vs que el límite de la sección (§22.5.1.2). En una
   dirección a la que no llega ninguna viga en ninguno de sus dos nudos (fuera del plano de un marco plano), la
   columna no es parte de un pórtico en ella: no hay Ve y queda el Vu del análisis.
4. Vc de la Tabla 22.5.5.1 con Nu = la menor compresión de las 13 (la mayor tracción: del lado seguro), y
   Vc = 0 en lo si Ve es al menos la mitad del cortante de diseño y la menor Pu de las combinaciones con sismo
   es < Ag·f'c/20 (§18.7.6.2.1). Vs = ramas·Ab·fyt·d/s con fyt ≤ 60 ksi; φVn = 0.75(Vc + Vs).
5. Confinamiento (pórtico especial): Ash/s de la Tabla 18.7.5.4 en cada dirección (bc: el núcleo medido
   entre los bordes de afuera de las ramas que dan Ash), con la mayor Pu de las combinaciones con sismo.
"""
import math
from dataclasses import dataclass, field, replace

import numpy as np

from calculo.diseno import columna as fc_col
from calculo.diseno import viga as formulas
from calculo.rigidez import diagramas
from modelo import combinaciones as comb
from modelo import concreto as cc
from modelo.analisis import combinar, geometria
from modelo.comprobaciones import Lista, Valor
from modelo.interaccion import curva_en

FYT_MAXIMO_CORTANTE = 60 * cc.KSI      # Tabla 20.2.2.4(a) (p. 378)
FACTOR_MPR = 1.25                      # Mpr con 1.25fy y φ = 1 (§18.7.6.1.1)
LIBRE_MAXIMO = 6 * formulas.PULGADA    # §25.7.2.3(b)
HX_MAXIMO, HX_MAXIMO_ALTO = 14 * formulas.PULGADA, 8 * formulas.PULGADA     # §18.7.5.2(e) y (f)
PUNTOS = 11                            # puntos entre las caras para buscar el mayor cortante
NOMBRE_VE = "Ve (Mpr, §18.7.6)"
DIRECCIONES = {"z": "a lo largo de h (Vz)", "y": "a lo largo de b (Vy)"}


@dataclass
class ZonaColumna:
    """Una zona de estribos de la columna ("confinada", las dos puntas juntas, o "fuera") en una dirección:
    tramos, sus [(x0, x1)] desde el nodo i."""
    tramos: list
    s: float
    zona: str

    def contiene(self, x, tol=1e-9):
        x = np.asarray(x, dtype=float)
        return np.any([(x >= a - tol) & (x <= b + tol) for a, b in self.tramos], axis=0)
    vu: Valor = field(default_factory=Valor)
    vc: float = 0.0
    ecuacion_vc: str = ""
    vs: float = 0.0
    phi_vn: float = 0.0
    s_requerida: float = math.inf


@dataclass
class DireccionColumna:
    """El cortante de la columna en una dirección: "z" (Vz, a lo largo de h) o "y" (Vy, a lo largo de b)."""
    eje: str
    d: float = 0.0                 # peralte efectivo para el cortante (m)
    bw: float = 0.0
    ramas: int = 2
    av: float = 0.0                # área de todas las ramas de un estribo en esta dirección (m²)
    bc: float = 0.0                # el núcleo para Ash (m)
    vu: Valor = field(default_factory=Valor)       # el mayor del análisis entre las caras
    mpr: float = 0.0               # el de la columna (kN·m)
    extremos: tuple = ()           # (M abajo, M arriba): lo que entra en Ve (kN·m)
    texto_ve: str = ""
    ve: float = 0.0
    vc_cero: bool = False
    motivo_vc: str = ""
    zonas: list = field(default_factory=list)
    ash_por_s: float = 0.0         # requerido (m²/m)
    ash_partes: dict = field(default_factory=dict)

    @property
    def dc(self):
        return max((z.vu.valor / z.phi_vn if z.phi_vn > 0 else math.inf) for z in self.zonas) if self.zonas else 0.0


@dataclass
class DisenoColumna:
    """La revisión de los estribos de una columna."""
    eid: int
    concreto: object = None
    largo: float = 0.0
    xi: float = 0.0
    xj: float = 0.0
    lo: float = 0.0
    lo_minima: float = 0.0
    pu_min: Valor = field(default_factory=Valor)
    pu_max: Valor = field(default_factory=Valor)
    pu_min_sismo: float = 0.0
    pu_max_sismo: float = 0.0
    especial: bool = False
    direcciones: dict = field(default_factory=dict)
    apoyo: dict = field(default_factory=dict)
    biaxial: Valor = field(default_factory=Valor)     # la mayor suma de vu/φvn con las dos > 0.5 (0 si nunca)
    biaxial_cumple: bool = True
    comprobaciones: list = field(default_factory=list)
    error: str = ""
    pista: str = ""

    @property
    def lu(self):
        return self.xj - self.xi

    @property
    def dc_cortante(self):
        return max((dr.dc for dr in self.direcciones.values()), default=0.0)


def seccion_columna(modelo, eid):
    """El Concreto rectangular de la columna eid (barra vertical con material de concreto), o None."""
    if eid not in modelo.elementos or not modelo.es_columna(eid):
        return None
    el = modelo.elementos[eid]
    sec = modelo.secciones.get(el.seccion)
    mat = modelo.materiales.get(sec.material) if sec is not None else None
    if sec is None or sec.concreto is None or sec.concreto.forma != "rectangular" or mat is None or mat.fc is None:
        return None
    return sec.concreto


def columnas_de(modelo):
    """IDs de las columnas que se revisan aquí (seccion_columna), ordenados."""
    return sorted(eid for eid in modelo.elementos if seccion_columna(modelo, eid) is not None)


def _peralte_viga(modelo, eid):
    sec = modelo.secciones.get(modelo.elementos[eid].seccion)
    c = sec.concreto if sec is not None else None
    return c.h if c is not None and c.forma in ("viga", "rectangular", "T") else 0.0


def caras_columna(modelo, eid):
    """(xi, xj): las caras de los nudos medidas desde el nodo i (el de abajo): en cada nodo, la mitad del
    peralte de la viga más alta que llega (sin vigas, el nodo). Si quedan a menos de L/10, los nodos."""
    el = modelo.elementos[eid]
    _r, _t, largo = geometria(modelo, eid)

    def media(nid):
        return max((_peralte_viga(modelo, o) for o, e in modelo.elementos.items()
                    if o != eid and nid in (e.ni, e.nj) and not modelo.es_columna(o)), default=0.0) / 2

    xi, xj = media(el.ni), largo - media(el.nj)
    if xj - xi < 0.1 * largo:
        return 0.0, largo
    return xi, xj


def disenar_columnas(modelo, resultados, combinados=None):
    """{ID de barra: DisenoColumna} de las columnas rectangulares de concreto del modelo, con las 13
    combinaciones de resistencia (combinados, si ya están; si no, se suman aquí)."""
    columnas = columnas_de(modelo)
    if not columnas or not resultados:
        return {}
    aplicables = comb.aplicables(modelo)
    if combinados is None:
        combinados = {k: combinar(modelo, resultados, co) for k, co in aplicables.items()}
    nombres = {k: co.nombre for k, co in aplicables.items()}
    sismicas = {k for k, co in aplicables.items() if co.factores.get("E")}
    return {eid: _disenar(modelo, eid, combinados, nombres, sismicas) for eid in columnas}


def _disenar(modelo, eid, combinados, nombres, sismicas):
    c = seccion_columna(modelo, eid)
    d = DisenoColumna(eid, c, especial=bool(getattr(modelo, "portico_especial", False)))
    if not c.estribo:
        d.error = "La columna no tiene estribos"
        d.pista = "Define sus estribos en Definir → Secciones (con el modelo desbloqueado)"
        return d
    try:
        _r, _t, largo = geometria(modelo, eid)
        d.largo = float(largo)
        d.xi, d.xj = (float(v) for v in caras_columna(modelo, eid))
        d.lo_minima = fc_col.lo_minima(max(c.b, c.h), d.lu)
        d.lo = c.zona_extremo if c.zona_extremo > 0 else d.lo_minima
        zonas = cc.zonas_columna(c, d.xi, d.xj, d.lo)
        bordes = sorted({z[0] for z in zonas} | {z[1] for z in zonas})
        x = np.unique(np.concatenate([np.linspace(d.xi, d.xj, PUNTOS), bordes]))
        _demandas(d, combinados, nombres, sismicas, x)
        d.apoyo = cc.apoyo_columna(c)
        rec = cc.recubrimiento_columna(c)
        nucleo_b, nucleo_h = c.b - 2 * rec, c.h - 2 * rec
        for eje in ("z", "y"):
            dr = d.direcciones[eje]
            dr.ramas = c.ramas if eje == "z" else c.ramas_b
            dr.av = dr.ramas * formulas.area_barra(c.estribo)
            dr.d = (c.h if eje == "z" else c.b) - c.d
            dr.bw = c.b if eje == "z" else c.h
            dr.bc = nucleo_b if eje == "z" else nucleo_h
            _cortante(modelo, d, c, dr, zonas, x)
            dr.ash_por_s, dr.ash_partes = fc_col.ash_por_s(c.fc, c.fyt, c.b * c.h, nucleo_b * nucleo_h, dr.bc,
                                                           d.pu_max_sismo, max(d.apoyo["nl"], 3))
        _biaxial(d, combinados, nombres, x)
        d.comprobaciones = comprobaciones(d, c)
    except (ValueError, KeyError, ZeroDivisionError) as e:
        d.error = str(e) or "La columna no se pudo revisar"
    return d


def _demandas(d, combinados, nombres, sismicas, x):
    """Vu de cada dirección en los puntos x (el mayor |V| de las 13, con su combinación, guardado por punto) y
    el rango de Pu (−N) en las caras, el de todas y el de las combinaciones con sismo."""
    d.direcciones = {eje: DireccionColumna(eje) for eje in ("z", "y")}
    d._v = {eje: (np.zeros(len(x)), [""] * len(x)) for eje in ("z", "y")}
    pu_todas, pu_sismo = [], []
    for clave, rc in combinados.items():
        f = diagramas.internas(d.largo, rc.res.fuerzas[d.eid], rc.cargas_locales.get(d.eid, []), x)
        nombre = nombres.get(clave, rc.nombre)
        for eje, comp in (("z", "Vz"), ("y", "Vy")):
            v = np.abs(np.asarray(f[comp], dtype=float))
            mayor, quien = d._v[eje]
            for i in np.nonzero(v > mayor)[0]:
                quien[i] = nombre
            np.maximum(mayor, v, out=mayor)
        n = np.asarray(f["N"], dtype=float)
        for pu in (-float(n[0]), -float(n[-1])):
            pu_todas.append((pu, nombre))
            if clave in sismicas:
                pu_sismo.append(pu)
    menor, mayor = min(pu_todas), max(pu_todas)
    d.pu_min = Valor(menor[0], combinacion=menor[1])
    d.pu_max = Valor(mayor[0], combinacion=mayor[1])
    pu_sismo = pu_sismo or [p for p, _n in pu_todas]
    d.pu_min_sismo, d.pu_max_sismo = min(pu_sismo), max(pu_sismo)
    for eje, (v, quien) in d._v.items():
        i = int(np.argmax(v))
        d.direcciones[eje].vu = Valor(float(v[i]), lugar=f"x = {x[i]:.2f} m", combinacion=quien[i])


def mpr_vigas(modelo, eid, nid, direccion):
    """(ΣMpr de las vigas del nudo nid en la dirección horizontal `direccion`, cuántas columnas llegan al nudo),
    o None si no llega ninguna viga con sección de viga en esa dirección. ΣMpr es el mayor de los dos sentidos
    del sismo: Mpr− (arriba, 1.25fy, modelo/diseno_viga.mpr) de las vigas de un lado del nudo más Mpr+ de las
    del otro."""
    from modelo.diseno_viga import _horizontal, caras, mpr, seccion_viga
    lados = {1: [], -1: []}
    for otra, e in modelo.elementos.items():
        if otra == eid or nid not in (e.ni, e.nj) or modelo.es_columna(otra):
            continue
        cv = seccion_viga(modelo, otra)
        n = _horizontal(modelo, otra) if cv is not None else None
        if n is None:
            continue
        coseno = float(n @ direccion)
        if abs(abs(coseno) - 1) > 1e-3:
            continue                                     # en la otra dirección
        lado = "i" if e.ni == nid else "j"
        lados[(1 if coseno > 0 else -1) * (1 if lado == "i" else -1)].append((cv, lado, caras(modelo, otra)))
    if not lados[1] and not lados[-1]:
        return None
    # con las caras de cada viga: en su cara cuentan también los bastones del otro apoyo que llegan a ella
    uno = (sum(mpr(cv, l, True, *xs) for cv, l, xs in lados[1])
           + sum(mpr(cv, l, False, *xs) for cv, l, xs in lados[-1]))
    otro = (sum(mpr(cv, l, False, *xs) for cv, l, xs in lados[1])
            + sum(mpr(cv, l, True, *xs) for cv, l, xs in lados[-1]))
    columnas = sum(1 for k, e in modelo.elementos.items() if nid in (e.ni, e.nj) and modelo.es_columna(k))
    return max(uno, otro), max(1, columnas)


def mpr_columna(c, grados, pu_min, pu_max):
    """Mpr (kN·m): el mayor Mn del diagrama nominal con 1.25fy (φ = 1) en la dirección dada (grados del corte:
    0 hacia b, 90 hacia h) con P entre pu_min y pu_max (kN, compresión positiva): §18.7.6.1.1, "asociados al
    rango de Pu". Se toman los puntos de la curva que caen en el rango y los dos bordes, interpolados."""
    pn, mn, _fp, _fm = curva_en(replace(c, fy=FACTOR_MPR * c.fy), grados)
    pn, mn = np.asarray(pn, dtype=float), np.abs(np.asarray(mn, dtype=float))
    orden = np.argsort(pn)
    pn, mn = pn[orden], mn[orden]
    bordes = np.interp([pu_min, pu_max], pn, mn, left=0.0, right=0.0)
    dentro = mn[(pn >= pu_min) & (pn <= pu_max)]
    return float(max(bordes.max(), dentro.max(initial=0.0)))


def _cortante(modelo, d, c, dr, zonas, x):
    """Ve, Vc (con Nu y si se anula en lo), Vs y φVn de cada zona de estribos en la dirección dr."""
    fyt = min(c.fyt, FYT_MAXIMO_CORTANTE)
    v, quien = d._v[dr.eje]
    if d.especial and d.lu > 0:
        dr.mpr = mpr_columna(c, 90 if dr.eje == "z" else 0, d.pu_min.valor, d.pu_max.valor)
        r, _t, _l = geometria(modelo, d.eid)
        direccion = np.array(r[2] if dr.eje == "z" else r[1], dtype=float)
        el = modelo.elementos[d.eid]
        extremos, partes = [], []
        de_los_nudos = [mpr_vigas(modelo, d.eid, nid, direccion) for nid in (el.ni, el.nj)]
        if all(v is None for v in de_los_nudos):
            dr.texto_ve = ("en esta dirección no llega ninguna viga a sus nudos: la columna no es parte de un pórtico "
                           "en ella y se diseña con el Vu del análisis")
            de_los_nudos = []
        for vigas, donde in zip(de_los_nudos, ("abajo", "arriba")):
            if vigas is None:
                extremos.append(dr.mpr)
                partes.append(f"{donde}, Mpr de la columna {dr.mpr:.1f} (sin vigas en esa dirección)")
                continue
            suma, columnas = vigas
            de_vigas = suma / columnas
            extremos.append(min(dr.mpr, de_vigas))
            if de_vigas < dr.mpr:
                partes.append(f"{donde} manda ΣMpr de las vigas" + (f"/{columnas} = {suma:.1f}/{columnas}"
                                                                    if columnas > 1 else "") + f" = {de_vigas:.1f}")
            else:
                partes.append(f"{donde} manda el Mpr de la columna")
        dr.extremos = tuple(float(m) for m in extremos)
        dr.ve = float(sum(dr.extremos) / d.lu)
        dr.texto_ve = dr.texto_ve or (f"Ve = (M abajo + M arriba)/ℓu = ({dr.extremos[0]:.1f} + {dr.extremos[1]:.1f})"
                                      f"/{d.lu:.2f} = {dr.ve:.1f} kN (kN·m y m); " + "; ".join(partes))
    diseno = max(dr.ve, dr.vu.valor)
    ag = c.b * c.h
    if dr.ve > 0:
        a, b = dr.ve >= 0.5 * diseno - 1e-9, d.pu_min_sismo < ag * c.fc / 20
        dr.vc_cero = a and b
        dr.motivo_vc = (f"Ve = {dr.ve:.1f} kN es {'≥' if a else '<'} la mitad del cortante de diseño "
                        f"({diseno:.1f} kN) y la menor Pu con sismo, {d.pu_min_sismo:.1f} kN, es "
                        f"{'<' if b else '≥'} Ag·f'c/20 = {ag * c.fc / 20:.1f} kN")
    area_cara = formulas.area_barra(c.barra, c.nx if dr.eje == "z" else c.ny)
    dr.zonas = []
    agrupadas = {}
    for x0, x1, s, zona in zonas:
        agrupadas.setdefault((zona, s), []).append((x0, x1))
    for (zona, s), tramos in agrupadas.items():
        z = ZonaColumna(tramos, s, zona)
        dentro = z.contiene(x)
        i = int(np.argmax(np.where(dentro, v, -1.0)))
        if dr.ve >= v[i] - 1e-9 and dr.ve > 0:
            z.vu = Valor(dr.ve, lugar=zona, combinacion=NOMBRE_VE)
        else:
            z.vu = Valor(float(v[i]), lugar=f"x = {x[i]:.2f} m", combinacion=quien[i])
        con_min = dr.av / s >= formulas.av_minimo_por_s(c.fc, fyt, dr.bw) - 1e-12
        z.vc, z.ecuacion_vc = formulas.vc(c.fc, dr.bw, dr.d, area_cara, con_min, nu=d.pu_min.valor, ag=ag)
        if dr.vc_cero and zona == "confinada":
            z.vc, z.ecuacion_vc = 0.0, "cero"
        z.vs = formulas.vs(dr.av, fyt, dr.d, s)
        z.phi_vn = formulas.PHI_CORTANTE * (z.vc + z.vs)
        z.s_requerida = formulas.s_requerida(dr.av, fyt, dr.d, formulas.vs_requerido(z.vu.valor, z.vc))
        dr.zonas.append(z)


def _phi_vn_en(dr, x):
    """φVn de la dirección en cada punto x (el de su zona)."""
    salida = np.zeros(len(x))
    for z in dr.zonas:
        dentro = z.contiene(x)
        salida[dentro] = np.where(salida[dentro] > 0, np.minimum(salida[dentro], z.phi_vn), z.phi_vn)
    return salida


def _biaxial(d, combinados, nombres, x):
    """§22.5.1.11: en cada combinación y punto, si vu/φvn pasa de 0.5 en las dos direcciones, la suma ≤ 1.5
    (con el Vu del análisis de esa combinación en las dos a la vez)."""
    phi_z, phi_y = _phi_vn_en(d.direcciones["z"], x), _phi_vn_en(d.direcciones["y"], x)
    peor, cumple = Valor(0.0), True
    for clave, rc in combinados.items():
        f = diagramas.internas(d.largo, rc.res.fuerzas[d.eid], rc.cargas_locales.get(d.eid, []), x)
        rz = np.abs(np.asarray(f["Vz"], dtype=float)) / np.maximum(phi_z, 1e-12)
        ry = np.abs(np.asarray(f["Vy"], dtype=float)) / np.maximum(phi_y, 1e-12)
        for i in np.nonzero((rz > 0.5) & (ry > 0.5))[0]:
            ok, suma = fc_col.interaccion_biaxial(float(ry[i]), float(rz[i]))
            cumple = cumple and ok
            if suma > peor.valor:
                peor = Valor(suma, lugar=f"x = {x[i]:.2f} m", combinacion=nombres.get(clave, rc.nombre))
    d.biaxial, d.biaxial_cumple = peor, cumple


def separacion_maxima(d, c, dr, z):
    """{qué: s (m)}: todo lo que limita la separación de los estribos en la zona z de la dirección dr: la que
    pide el cortante, §25.7.2.1, la Tabla 10.7.6.5.2 y, en pórtico especial, §18.7.5.3 en lo y §18.7.5.5
    afuera."""
    db = formulas.diametro_barra(c.barra)
    fyt = min(c.fyt, FYT_MAXIMO_CORTANTE)
    topes = {"cortante": z.s_requerida}
    topes.update(fc_col.s_maxima_amarres(db, formulas.diametro_barra(c.estribo), min(c.b, c.h)))
    vs_req = formulas.vs_requerido(z.vu.valor, z.vc)
    topes["Tabla 10.7.6.5.2"] = formulas.s_maxima(vs_req, c.fc, dr.bw, dr.d)[0]
    if z.vu.valor > 0.5 * formulas.PHI_CORTANTE * z.vc:
        topes["Av,min"] = dr.av / formulas.av_minimo_por_s(c.fc, fyt, dr.bw)
    if d.especial:
        if z.zona == "confinada":
            topes.update(fc_col.s_maxima_confinada(min(c.b, c.h), db, c.fy, d.apoyo["hx"]))
            if dr.ash_por_s > 0:
                topes["Ash"] = dr.av / dr.ash_por_s
        else:
            topes.update(fc_col.s_maxima_fuera(db, c.fy))
    return topes


def necesario(d, c):
    """{zona: (s máxima, qué la manda)} con las dos direcciones juntas (la menor)."""
    salida = {}
    for dr in d.direcciones.values():
        for z in dr.zonas:
            topes = separacion_maxima(d, c, dr, z)
            clave = min(topes, key=topes.get)
            if z.zona not in salida or topes[clave] < salida[z.zona][0]:
                salida[z.zona] = (topes[clave], f"{clave} ({DIRECCIONES[dr.eje]})")
    return salida


def comprobaciones(d, c):
    """La lista de comprobaciones de los estribos de la columna."""
    lista = Lista()
    db = formulas.diametro_barra(c.barra)
    g = "Estribos (§25.7.2)"
    minimo = fc_col.estribo_minimo(c.barra)
    lista.agregar(g, "Diámetro del estribo", c.estribo, "≥", minimo, "barra", "25.7.2.2",
                  f"#3 con barras hasta la #10 y #4 con la #11 o mayores (las barras son #{c.barra})")
    topes = fc_col.s_maxima_amarres(db, formulas.diametro_barra(c.estribo), min(c.b, c.h))
    tope = min(topes.values())
    for zona in sorted({z.zona for z in d.direcciones["z"].zonas}, key=lambda t: t != "confinada"):
        s = next(z.s for z in d.direcciones["z"].zonas if z.zona == zona)
        lista.agregar(g, f"Separación {_nombre_zona(zona)} ≤ 16db, 48db y la menor dimensión", s, "≤", tope,
                      "seccion", "25.7.2.1", ", ".join(f"{k} = {v * 100:.1f} cm" for k, v in topes.items()))
    lista.agregar(g, "Esquinas y una barra de por medio con apoyo", 0.0 if d.apoyo["seguidas"] else 1.0, "", None,
                  "si_no",
                  "25.7.2.3", d.apoyo["texto"], cumple=not d.apoyo["seguidas"])
    lista.agregar(g, "Sin apoyo: ≤ 6 in libres de una apoyada", d.apoyo["libre"], "≤", LIBRE_MAXIMO, "seccion",
                  "25.7.2.3", "la mayor distancia libre de una barra sin rama a la apoyada de cada lado, a lo largo "
                  "del estribo")
    g = "Cortante"
    for dr in d.direcciones.values():
        texto = DIRECCIONES[dr.eje]
        for z in dr.zonas:
            lista.agregar(g, f"φVn ≥ Vu {_nombre_zona(z.zona)}, {texto}", z.phi_vn, "≥", z.vu.valor, "fuerza", "10.5.1.1",
                          f"Vc = {z.vc:.1f} kN ({_vc_texto(z)}), Vs = {z.vs:.1f} kN con {dr.ramas} ramas #{c.estribo} "
                          f"a {z.s * 100:.1f} cm y d = {dr.d * 100:.1f} cm; Vu: " + z.vu.detalle())
            vs_req = formulas.vs_requerido(z.vu.valor, z.vc)
            limite = formulas.vn_maximo(c.fc, dr.bw, dr.d, 0.0)
            lista.agregar(g, f"Vs ≤ 8√f'c·bw·d {_nombre_zona(z.zona)}, {texto}", vs_req, "≤", limite, "fuerza",
                          "22.5.1.2", "el Vs que hace falta, Vu/φ − Vc")
            topes = separacion_maxima(d, c, dr, z)
            lista.agregar(g, f"s ≤ Tabla 10.7.6.5.2 {_nombre_zona(z.zona)}, {texto}", z.s, "≤",
                          topes["Tabla 10.7.6.5.2"], "seccion", "10.7.6.5.2", "d/2 y 24 in, o d/4 y 12 in si "
                          "Vs > 4√f'c·bw·d")
            if "Av,min" in topes:
                lista.agregar(g, f"Av ≥ Av,min {_nombre_zona(z.zona)}, {texto}", z.s, "≤", topes["Av,min"], "seccion",
                              "10.6.2.2", "hace falta donde Vu > 0.5φVc (§10.6.2.1); como separación máxima")
    lista.agregar(g, "Cortante biaxial: vu/φvn en las dos ≤ 1.5", d.biaxial.valor, "≤", 1.5, "", "22.5.1.11",
                  ("ninguna combinación pasa de 0.5 en las dos direcciones a la vez" if d.biaxial.valor == 0
                   else "la mayor suma: " + d.biaxial.detalle()), cumple=d.biaxial_cumple,
                  texto_cita="§22.5.1.10 y §22.5.1.11 (p. 404–405)")
    if d.especial:
        _comprobar_especial(d, c, lista)
    return lista


def _comprobar_especial(d, c, lista):
    g = "Pórtico especial (§18.7)"
    db = formulas.diametro_barra(c.barra)
    lista.agregar(g, "Zona confinada lo ≥ h, ℓu/6 y 18 in", d.lo, "≥", d.lo_minima, "seccion", "18.7.5.1",
                  f"h = {max(c.b, c.h) * 100:.1f} cm, ℓu/6 = {d.lu / 6 * 100:.1f} cm, 18 in = 45.7 cm"
                  + ("" if c.zona_extremo > 0 else "; lo de la sección es 0: la mínima"))
    alta = d.pu_max_sismo > 0.3 * c.b * c.h * c.fc or c.fc > fc_col.FC_ALTO
    if alta:
        lista.agregar(g, "Pu > 0.3Ag·f'c: todas las barras con apoyo", 1.0 if d.apoyo["todas"] else 0.0, "", None, "",
                      "18.7.5.2", d.apoyo["texto"], cumple=d.apoyo["todas"], texto_cita="§18.7.5.2(f) (p. 310)")
    lista.agregar(g, f"hx ≤ {8 if alta else 14} in", d.apoyo["hx"], "≤", HX_MAXIMO_ALTO if alta else HX_MAXIMO,
                  "seccion", "18.7.5.2", d.apoyo["texto"], texto_cita="§18.7.5.2(e) y (f) (p. 310)")
    confinada = fc_col.s_maxima_confinada(min(c.b, c.h), db, c.fy, d.apoyo["hx"])
    lista.agregar(g, "s en lo ≤ b/4, 6db y so", c.s_estribo, "≤", min(confinada.values()), "seccion", "18.7.5.3",
                  ", ".join(f"{k} = {v * 100:.1f} cm" for k, v in confinada.items())
                  + f" (so = 4 + (14 − hx)/3 in, con hx = {d.apoyo['hx'] / formulas.PULGADA:.1f} in)",
                  texto_cita="§18.7.5.3 (p. 310–311)")
    for dr in d.direcciones.values():
        partes = ", ".join(f"({k}) {v * 1e4:.2f} cm²/m" for k, v in dr.ash_partes.items())
        lista.agregar(g, f"Ash/s ≥ Tabla 18.7.5.4, ramas paralelas a {'h' if dr.eje == 'z' else 'b'}",
                      dr.av / c.s_estribo * 1e4, "≥", dr.ash_por_s * 1e4, "", "18.7.5.4",
                      f"{dr.ramas} ramas #{c.estribo} a {c.s_estribo * 100:.1f} cm, en cm²/m; bc = {dr.bc * 100:.1f} cm; "
                      f"{partes}; Pu = {d.pu_max_sismo:.1f} kN (la mayor con sismo)")
    afuera = [z for z in d.direcciones["z"].zonas if z.zona == "fuera"]
    if afuera:
        tope = fc_col.s_maxima_fuera(db, c.fy)
        lista.agregar(g, "s fuera de lo ≤ 6 in y 6db", afuera[0].s, "≤", min(tope.values()), "seccion", "18.7.5.5",
                      ", ".join(f"{k} = {v * 100:.1f} cm" for k, v in tope.items()))
    for dr in d.direcciones.values():
        lista.agregar(g, f"Ve por capacidad, {DIRECCIONES[dr.eje]}", dr.ve, "", None, "fuerza", "18.7.6.1.1",
                      f"Mpr = {dr.mpr:.1f} kN·m (diagrama nominal con 1.25fy, φ = 1, el mayor con Pu entre "
                      f"{d.pu_min.valor:.1f} y {d.pu_max.valor:.1f} kN); Ve = 2·Mpr/ℓu con ℓu = {d.lu:.2f} m; Vu del "
                      f"análisis {dr.vu.valor:.1f} kN. " + dr.texto_ve,
                      tipo="informativa", cumple=None)
        lista.agregar(g, f"{'Vc = 0' if dr.vc_cero else 'Vc no se anula'} en lo, {DIRECCIONES[dr.eje]}",
                      1.0 if dr.vc_cero else 0.0, "", None, "", "18.7.6.2.1", dr.motivo_vc,
                      tipo="informativa", cumple=None)


def _nombre_zona(zona):
    return {"confinada": "en lo", "fuera": "fuera de lo"}.get(zona, zona)


def _vc_texto(z):
    return "§18.7.6.2.1: se anula en lo" if z.ecuacion_vc == "cero" else f"Tabla 22.5.5.1 ({z.ecuacion_vc}) con Nu"
