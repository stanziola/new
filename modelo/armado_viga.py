"""Buscar el acero que resiste (diciembre de 2026, pedido del usuario: "busca que resista").

Para una viga sola o una viga continua (modelo/vigas_continuas.py), con las demandas del diseño que ya está
hecho (modelo/diseno_viga.py: la envolvente de las 13 combinaciones a lo largo de cada claro), busca el armado
de **menor volumen de acero** que cumple, sin cambiar b, h, el recubrimiento, el material ni las ramas de los
estribos (cambiar b × h obliga a volver a analizar; decisión del usuario). Es cálculo puro (sin Qt): la ventana
lo corre con el anillo de carga y aplica el resultado en un paso de Deshacer.

Lo "más económico" es el menor **índice de costo** (precios supuestos, no de un proveedor): la masa de todo el
acero (corridas de nodo a nodo, bastones desde el nodo hasta su corte y estribos) más PIEZA_KG por cada barra
longitudinal (cortarla, doblarla y amarrarla) y PIEZA_ESTRIBO_KG por cada estribo. Sin eso, lo más liviano son
muchas barras #4 (y en pórtico especial, estribos a 6db = 7.6 cm).

1. Arriba: para cada número de barra (de #4 a la máxima que se pide) y cada cantidad de corridas (al menos 2,
   las mismas en toda la viga continua), los bastones que hacen falta en cada cara (en un apoyo compartido, el
   mayor de los dos lados: son las mismas barras), con a lo más 2 capas, las corridas ≥ ⅓ del apoyo
   (§9.7.3.8.4) y, en pórtico especial, As ≥ As,min con las corridas y ρ ≤ 0.025 (§18.6.3.1). Su largo, el
   necesario (diseno_viga.largos_necesarios: hasta donde alcanzan las corridas + d o 12db, y ℓd) redondeado
   hacia arriba a 5 cm; si los de los dos lados se juntan, van de cara a cara.
2. Abajo, con lo de arriba ya elegido: corridas y bastones centrados igual que arriba (corridas ≥ ¼ o ⅓ del
   acero de abajo, §9.7.3.8.1 y §9.7.3.8.2; en pórtico especial, Mn+ en la cara ≥ Mn−/2 y en toda sección
   ≥ ¼ del mayor de las caras, §18.6.3.2). Las corridas deben alcanzar en las caras (los bastones de abajo no
   llegan ahí).
3. Estribos, para los armados más baratos que cumplen la flexión (el mismo número y las mismas ramas; si hace falta una separación de menos de 5 cm, el número
   siguiente, hasta el #5): la separación máxima permitida de cada zona (diseno_viga.separacion_maxima)
   redondeada hacia abajo a 2.5 cm, en dos zonas (la de extremos ≥ la necesaria y ≥ 2h en pórtico especial,
   redondeada hacia arriba a 5 cm) o uniformes, lo que dé menos estribos.
4. Cortes en zona de tracción: si en el corte de un bastón Vu > ⅔φVn (§9.7.3.5(a)), el bastón se alarga de a
   5 cm hasta que se cumple.

Lo que no revisa: la deflexión (pide volver a resolver el modelo con Ie: la ventana vuelve a diseñar después
de aplicar, y ahí se ve) ni lo que no depende del acero (h mínima, Pu, Mz).
"""
import math
from dataclasses import dataclass, field, replace

import numpy as np

from calculo.diseno import viga as formulas
from modelo import concreto as cc
from modelo import diseno_viga as dv
from modelo import vigas_continuas as vc

BARRA_MINIMA = 4                       # la barra longitudinal más delgada que se prueba
ESTRIBO_MAXIMO = 5                     # el estribo más grueso que se prueba
RAMAS_MAXIMAS = 4                      # en pórtico especial se prueban de las ramas de la sección hasta estas
                                       # (decisión del usuario, 2026-12-10: más ramas con Ve y §18.6.4.2)
REDONDEO_LARGO = 0.05                  # m: largos de bastones y de la zona de extremos, hacia arriba
REDONDEO_S = 0.025                     # m: separación de estribos, hacia abajo
S_MINIMA = 0.05                        # m: con menos, se prueba el estribo siguiente
S_MAXIMA = 0.60                        # m: la mayor separación que se propone (la Tabla 9.7.6.2.2 da menos)
TOL = 1e-9
DENSIDAD_ACERO = 7850.0                # kg/m³
PIEZA_KG = 2.0                         # índice de costo: una barra longitudinal más "pesa" 2 kg (mano de obra)
PIEZA_ESTRIBO_KG = 0.5                 # y un estribo más, 0.5 kg
CANDIDATOS_ESTRIBOS = 8                # cuántos armados que cumplen la flexión se completan con sus estribos
CANDIDATOS_APOYO = 80                  # y, si ninguno da apoyo lateral a las barras (§18.6.4.2), hasta estos
PENALIDAD_APOYO = 1e6                  # kg: un armado sin el apoyo lateral de §18.6.4.2 va después de todos


@dataclass
class Armado:
    """El resultado de la búsqueda para una viga continua (o una viga sola)."""
    barras: list
    datos: dict = field(default_factory=dict)      # {eid: datos de viga (cc.CAMPOS_VIGA y sus aceros)}
    texto: str = ""
    error: str = ""
    avisos: list = field(default_factory=list)     # lo que sigue sin cumplir (p. ej. las ramas a lo ancho)
    costo: float = 0.0                             # el índice de costo (kg equivalentes)


def _arriba(x, paso):
    return math.ceil(x / paso - 1e-9) * paso


def _abajo(x, paso):
    return math.floor(x / paso + 1e-9) * paso


# ---------------------------------------------------------------- Evaluar una sección con las demandas ya hechas
SERVICIO = ("ma", "ma_l", "ig", "icr", "mcr", "ie", "ie_l", "delta_d", "delta_dl", "lambda_d", "rho_prima")
NO_SE_BUSCAN = ("Geometría", "Deflexión", "Viga continua")   # no dependen del acero, o los arregla la búsqueda


def reevaluar(modelo, d0, c):
    """Un DisenoViga de la sección c con las demandas de d0 (su envolvente de las 13; en los puntos nuevos de c,
    los cortes de sus bastones y los bordes de sus zonas, interpolada) y la deflexión de d0 (no se vuelve a
    resolver el modelo)."""
    d = dv.DisenoViga(d0.eid, c, largo=d0.largo, xi=d0.xi, xj=d0.xj, condicion=d0.condicion,
                      entre_columnas=d0.entre_columnas)
    for campo in SERVICIO:
        setattr(d, campo, getattr(d0, campo))
    d.zonas, bordes = dv._zonas(c, d.xi, d.xj)
    d.cortes = cc.cortes_bastones(c, d.xi, d.xj)
    x0 = np.asarray(d0.x, dtype=float)
    nuevos = [b for b in bordes + cc.bordes_acero(c, d.xi, d.xj) if not np.any(np.abs(x0 - b) < 1e-9)]
    x = np.concatenate([x0, nuevos])
    orden = np.argsort(x, kind="stable")
    d.x, d.lado = x[orden], np.concatenate([np.asarray(d0.lado), np.ones(len(nuevos), dtype=int)])[orden]
    d.my_max = np.concatenate([d0.my_max, np.interp(nuevos, x0, d0.my_max)])[orden]
    d.my_min = np.concatenate([d0.my_min, np.interp(nuevos, x0, d0.my_min)])[orden]
    d.v_max = np.concatenate([d0.v_max, np.interp(nuevos, x0, d0.v_max)])[orden]
    if d0.v_grav is not None:
        d.v_grav = np.concatenate([d0.v_grav, np.interp(nuevos, x0, d0.v_grav)])[orden]
    cercano = [int(np.argmin(np.abs(x0 - b))) for b in nuevos]
    d.nombres = {k: [(list(v) + [v[i] for i in cercano])[j] for j in orden] for k, v in d0.nombres.items()}
    d.vu, d.pu, d.mz = d0.vu, d0.pu, d0.mz
    dv._capacidad(modelo, d, c)
    dv._cortante(modelo, d, c)
    return d


def fallas(modelo, d0, c, solo_flexion=False):
    """Las comprobaciones de la sección c (con las demandas de d0) que no cumplen, sin las que no dependen del
    acero (NO_SE_BUSCAN) ni las recomendadas. solo_flexion: sin las de los estribos (los cortes en tracción y
    las de §18.6.4), que se arreglan después."""
    d = reevaluar(modelo, d0, c)
    malas = []
    for x in dv.comprobaciones(modelo, d):
        if x.cumple is not False or x.tipo == "recomendada" or x.grupo in NO_SE_BUSCAN:
            continue
        if solo_flexion and (x.grupo.startswith("Cortante") or x.nombre.startswith("Corte ")
                             or "18.6.4" in x.clausula):
            continue
        malas.append(x)
    return malas


# ---------------------------------------------------------------- La búsqueda
def buscar_armado(modelo, disenos, barras, barra_maxima=8):
    """[Armado]: el armado de cada viga continua (o viga sola) que tocan las barras elegidas. disenos: los
    DisenoViga del modelo (disenar_vigas)."""
    grupos, vistos = [], set()
    for eid in barras:
        if eid in vistos or eid not in disenos:
            continue
        grupo = vc.barras_de(modelo, eid)
        vistos.update(grupo)
        grupos.append(grupo)
    salida = []
    for grupo in grupos:
        a = Armado(grupo)
        malas = [e for e in grupo if e not in disenos or disenos[e].error]
        if malas:
            a.error = f"el elemento {malas[0]} no se pudo diseñar: " + (disenos[malas[0]].error if malas[0] in disenos
                                                                        else "no es una viga")
        else:
            try:
                _armar(modelo, [disenos[e] for e in grupo], a, barra_maxima)
            except ValueError as e:
                a.error = str(e)
        salida.append(a)
    return salida


CANDIDATOS_ARRIBA = 6                  # los armados de arriba más livianos con los que se prueba el de abajo
CANDIDATOS_ARRIBA_ESPECIAL = 16        # en pórtico especial, más: §18.6.4.2 pide barras de arriba y de abajo que casen


def _armar(modelo, disenos, a, barra_maxima):
    especial = bool(getattr(modelo, "portico_especial", False))
    grupo = [d.eid for d in disenos]
    por_eid = {d.eid: d for d in disenos}
    pares = {}                                  # (eid, lado) -> (eid vecino, su lado) en los apoyos compartidos
    for _n, e1, l1, e2, l2 in vc.apoyos_compartidos(modelo, grupo):
        pares[(e1, l1)], pares[(e2, l2)] = (e2, l2), (e1, l1)
    base = {d.eid: d.concreto for d in disenos}
    barras = range(BARRA_MINIMA, max(BARRA_MINIMA, barra_maxima) + 1)

    # ---- 1. Arriba: los más livianos que pasan los filtros rápidos
    arribas = []
    for nb in barras:
        for kc in range(2, 41):
            r = _probar_arriba(modelo, por_eid, base, pares, nb, kc, especial)
            if r == "no cabe":
                break
            if r is not None:
                arribas.append(r)
    if not arribas:
        raise ValueError(f"arriba ningún armado de #{BARRA_MINIMA} a #{barra_maxima} cumple con a lo más 2 capas: "
                         "agranda b × h o permite barras más gruesas")
    arribas.sort(key=lambda r: r[0])

    # ---- 2. Abajo, con cada uno de esos; después, el más liviano que pasa todas las de flexión
    candidatos = []
    for _vol, arriba in arribas[:CANDIDATOS_ARRIBA_ESPECIAL if especial else CANDIDATOS_ARRIBA]:
        for nb in barras:
            for kc in range(2, 41):
                r = _probar_abajo(modelo, por_eid, arriba, nb, kc, especial)
                if r == "no cabe":
                    break
                if r is not None:
                    candidatos.append(r)
    candidatos.sort(key=lambda r: r[0])
    if especial:                # primero los que pueden dar apoyo lateral a sus barras (§18.6.4.2) con sus ramas
        candidatos.sort(key=lambda r: not all(apoyo_lateral_posible(r[1][e]) for e in grupo))

    # ---- 3. Estribos y 4. cortes en tracción, en los más baratos que cumplen la flexión; el de menor costo total
    mejor, probados, error = None, 0, None
    for costo, s in candidatos:
        sin_apoyo = mejor is not None and mejor[0] >= PENALIDAD_APOYO
        if mejor is not None and ((costo >= mejor[0] or probados >= CANDIDATOS_ESTRIBOS) and not sin_apoyo
                                  or probados >= CANDIDATOS_APOYO):
            break
        if any(fallas(modelo, por_eid[e], s[e], solo_flexion=True) for e in grupo):
            continue
        probados += 1
        try:
            s = {e: _cortes_en_traccion(modelo, por_eid[e], _estribos(modelo, por_eid[e], s[e], especial))
                 for e in grupo}
        except ValueError as e:
            error = error or e
            continue
        total = sum(_volumen(por_eid[e], s[e]) + _costo_estribos(por_eid[e], s[e]) for e in grupo)
        if especial and not all(apoyo_lateral_cumple(s[e]) for e in grupo):
            total += PENALIDAD_APOYO           # §18.6.4.2 sin cumplir: solo si ninguno lo logra
        if mejor is None or total < mejor[0]:
            mejor = (total, s)
    if mejor is None:
        if error is not None:
            raise error
        raise ValueError(f"ningún armado de #{BARRA_MINIMA} a #{barra_maxima} cumple la flexión con a lo más 2 capas"
                         " (o no cabe en la altura): agranda b × h o permite barras más gruesas")
    a.costo, secciones = mejor
    a.costo = a.costo - PENALIDAD_APOYO if a.costo >= PENALIDAD_APOYO else a.costo
    a.datos = {e: cc.datos_viga(secciones[e]) for e in grupo}
    a.avisos = [f"elemento {e}: {x.nombre}" for e in grupo for x in fallas(modelo, por_eid[e], secciones[e])]
    a.texto = "; ".join(f"{e}: {cc.texto_viga(**a.datos[e])}" for e in grupo)


def _seccion(c, **cambios):
    return replace(c, **cambios)


def _cabe(c, arriba):
    """True si la cara (arriba o abajo) con todas sus barras cabe en a lo más CAPAS_MAXIMAS capas."""
    por_capa, capas = cc.capas_viga(cc.mayor(c), arriba)
    return por_capa >= 2 and capas <= dv.CAPAS_MAXIMAS


def _volumen(d, c):
    """Índice de costo del acero longitudinal de la viga (kg): la masa de las corridas de nodo a nodo y de cada
    bastón desde el nodo hasta su corte (los de abajo, su largo), más PIEZA_KG por barra."""
    li, lj, linf = cc.largos_bastones(c, d.xi, d.xj)
    a_sup, a_inf = formulas.area_barra(c.barra_sup), formulas.area_barra(c.barra)
    v = (c.n_sup * a_sup + c.nx * a_inf) * d.largo
    v += c.bastones_i * a_sup * (d.xi + li) + c.bastones_j * a_sup * (d.largo - d.xj + lj)
    v += c.bastones_inf * a_inf * linf
    piezas = c.n_sup + c.nx + c.bastones_i + c.bastones_j + c.bastones_inf
    return v * DENSIDAD_ACERO + PIEZA_KG * piezas


def _costo_estribos(d, c):
    """Índice de costo de los estribos de la viga (kg): su masa (el perímetro del estribo cerrado, sus dos
    ganchos de 6db y los ganchos de las ramas de más, a lo alto) más PIEZA_ESTRIBO_KG por estribo."""
    if not c.estribo:
        return 0.0
    db = formulas.diametro_barra(c.estribo)
    ancho, alto = c.b - 2 * c.recubrimiento - db, c.h - 2 * c.recubrimiento - db
    largo = 2 * (ancho + alto) + 2 * 6 * db + max(c.ramas - 2, 0) * (alto + 2 * 6 * db)
    n = _cantidad_estribos(c, d.xj - d.xi)
    return n * (largo * formulas.area_barra(c.estribo) * DENSIDAD_ACERO + PIEZA_ESTRIBO_KG)


def _probar_arriba(modelo, por_eid, base, pares, nb, kc, especial):
    """(costo, {eid: Concreto}) con kc corridas #nb arriba en toda la viga continua y los bastones que hacen
    falta; None si no cumple; "no cabe" si ya ni las corridas caben (no sirve probar más)."""
    secciones, ks = {}, {}
    for e, d in por_eid.items():
        c = _seccion(base[e], n_sup=kc, barra_sup=nb, bastones_i=0, bastones_j=0, largo_i=0.0, largo_j=0.0)
        if not _cabe(c, True):
            return "no cabe"
        if especial and not _especial_corridas(c, True):
            return None
        for lado, demanda in (("i", -d.my_min[0]), ("j", -d.my_min[-1])):
            k = dv._cantidad_necesaria(c, float(demanda), True, kc)
            if k is None or k > 2 * kc:          # §9.7.3.8.4: las corridas, al menos un tercio
                return None
            ks[(e, lado)] = k
        secciones[e] = c
    for (e, lado), (e2, l2) in pares.items():    # en un apoyo compartido, las mismas barras a los dos lados
        ks[(e, lado)] = ks[(e2, l2)] = max(ks[(e, lado)], ks[(e2, l2)])
    volumen = 0.0
    for e, d in por_eid.items():
        c = _seccion(secciones[e], bastones_i=ks[(e, "i")], bastones_j=ks[(e, "j")])
        if not _cabe(c, True):
            return None
        if especial:
            s_cara = cc.mayor(c)
            dd = cc.peraltes_viga(s_cara, True)[1]
            if cc.area_superior(s_cara) / (c.b * dd) > (0.02 if c.fy > 60 * cc.KSI * (1 + 1e-6) else 0.025):
                return None
        c = _largos_arriba(d, c, pares, e)
        if c is None:
            return None
        secciones[e] = c
        volumen += _volumen(d, c)
    return volumen, secciones


def _largos_arriba(d, c, pares, e):
    """La sección c con el largo necesario de sus bastones de arriba (redondeado); si se juntan, de cara a cara."""
    nec = dv.largos_necesarios(c, d.x, d.my_max, d.my_min, d.xi, d.xj)
    ln = d.xj - d.xi
    li = _arriba(nec["i"].largo, REDONDEO_LARGO) if c.bastones_i else 0.0
    lj = _arriba(nec["j"].largo, REDONDEO_LARGO) if c.bastones_j else 0.0
    cruza = (nec["i"].cruza and c.bastones_i) or (nec["j"].cruza and c.bastones_j)
    if (c.bastones_i and c.bastones_j and li + lj >= ln - TOL) or cruza:
        # Se juntan: el lado con más barras (o los dos, si los dos son apoyos compartidos) va de cara a cara
        total = _arriba(ln, REDONDEO_LARGO)
        compartido = {lado: (e, lado) in pares for lado in ("i", "j")}
        if c.bastones_i >= c.bastones_j:
            fuerte, debil = "i", "j"
        else:
            fuerte, debil = "j", "i"
        k_fuerte = max(c.bastones_i, c.bastones_j)
        cambios = {f"bastones_{fuerte}": k_fuerte, f"largo_{fuerte}": total}
        if compartido[debil] and getattr(c, f"bastones_{debil}"):
            cambios[f"largo_{debil}"] = total
        else:
            cambios[f"bastones_{debil}"], cambios[f"largo_{debil}"] = 0, 0.0
        if not c.bastones_i and not c.bastones_j:      # las corridas no alcanzan en el medio y no hay bastones
            return None
        return _seccion(c, **cambios)
    return _seccion(c, largo_i=li, largo_j=lj)


def _especial_corridas(c, arriba):
    """§18.6.3.1: en toda sección, As ≥ As,min con las corridas de esa cara."""
    s = cc.en_tramo(c, c.nx, c.n_sup)
    dd = cc.peraltes_viga(s, arriba)[1]
    area = cc.area_superior(s) if arriba else cc.area_inferior(s)
    return area >= formulas.as_minimo(c.fc, c.fy, c.b, dd) * (1 - 1e-9)


def _probar_abajo(modelo, por_eid, arriba, nb, kc, especial):
    """(costo, {eid: Concreto}) con kc corridas #nb abajo en toda la viga continua y los bastones centrados que
    hacen falta en cada claro; None si no cumple; "no cabe" si ni las corridas caben."""
    secciones, volumen = {}, 0.0
    for e, d in por_eid.items():
        c = _seccion(arriba[e], nx=kc, barra=nb, bastones_inf=0, largo_inf=0.0)
        c = _seccion(c, d=c.recubrimiento + cc._d_estribo(c.estribo) + formulas.diametro_barra(nb) / 2)
        if not _cabe(c, False):
            return "no cabe"
        if especial and not _especial_corridas(c, False):
            return None
        nec = dv.largos_necesarios(c, d.x, d.my_max, d.my_min, d.xi, d.xj)["inf"]
        if nec.cantidad is None or nec.cruza:
            return None
        k = nec.cantidad
        if k:
            fraccion = 3 if d.condicion == "simple" else 4         # §9.7.3.8.1 y §9.7.3.8.2
            if kc * fraccion < kc + k:
                return None
            c = _seccion(c, bastones_inf=k, largo_inf=1.0)        # el largo, con la cantidad ya puesta
            nec = dv.largos_necesarios(c, d.x, d.my_max, d.my_min, d.xi, d.xj)["inf"]
            largo = min(_arriba(nec.largo, REDONDEO_LARGO), d.xj - d.xi)
            c = _seccion(c, largo_inf=largo)
        if not _cabe(c, False):
            return None
        try:
            cc._validar_viga(_SoloMaterial(), 0, c)
        except ValueError:
            return None
        if especial and not _especial_momentos(c, d.xi, d.xj):
            return None
        secciones[e] = c
        volumen += _volumen(d, c)
    return volumen, secciones


class _SoloMaterial:
    """Un modelo de mentira para _validar_viga (que solo mira que el material sea de concreto)."""
    class _M:
        fc = 1.0
    materiales = {0: _M()}


def _especial_momentos(c, xi, xj):
    """§18.6.3.2: en cada cara, Mn+ (las corridas de abajo) ≥ Mn−/2; en toda sección, el menor Mn de las
    corridas ≥ ¼ del mayor de las caras. En cada cara, las barras de arriba que llegan a ella
    (cc.arriba_en_cara: también los bastones del otro apoyo que la alcanzan)."""
    pos, neg = dv.capacidades(c)
    mn_pos = pos[c.nx].mn
    caras = [neg[cc.arriba_en_cara(c, lado, xi, xj)].mn for lado in ("i", "j")]
    if any(mn_pos < m / 2 * (1 - 1e-9) for m in caras):
        return False
    return min(mn_pos, neg[c.n_sup].mn) >= max(mn_pos, *caras) / 4 * (1 - 1e-9)


# ---------------------------------------------------------------- Estribos
def _estribos(modelo, d, c, especial):
    """La sección c con sus estribos: del número que tenía (o el que toca) hasta ESTRIBO_MAXIMO y, en pórtico
    especial, de sus ramas hasta RAMAS_MAXIMAS; en cada uno, la separación permitida en dos zonas o uniforme.
    Se queda con el de menor costo de estribos y, en pórtico especial, entre los que dan apoyo lateral a las
    barras (§18.6.4.2); si ninguno, el más barato que resiste."""
    numero = c.estribo or (4 if max(c.barra, c.barra_sup) > 10 else 3)
    ramas0 = c.ramas if c.estribo else 2
    ln = d.xj - d.xi
    opciones = []
    for ramas in (range(ramas0, max(ramas0, RAMAS_MAXIMAS) + 1) if especial else (ramas0,)):
        for estribo in range(numero, ESTRIBO_MAXIMO + 1):
            base = _seccion(c, estribo=estribo, ramas=ramas,
                            d=c.recubrimiento + cc._d_estribo(estribo) + formulas.diametro_barra(c.barra) / 2)
            hechas = [o for o in (_uniforme(modelo, d, base), _en_zonas(modelo, d, base, especial)) if o is not None]
            if not hechas:
                continue
            mejor = hechas[int(np.argmin([_cantidad_estribos(o, ln) for o in hechas]))]
            opciones.append(mejor)
            break                              # con estas ramas, el número más delgado que alcanza
    if not opciones:
        raise ValueError(f"el elemento {d.eid} no alcanza a cortante ni con estribos #{ESTRIBO_MAXIMO} a "
                         f"{S_MINIMA * 100:.0f} cm (o Vs pasa de 8√f'c·bw·d): agranda b × h o pon más ramas")
    if especial:
        con_apoyo = [o for o in opciones if apoyo_lateral_cumple(o)]
        opciones = con_apoyo or opciones
    return min(opciones, key=lambda o: _costo_estribos(d, o))


def apoyo_lateral_posible(c):
    """Si con alguna cantidad de ramas (hasta RAMAS_MAXIMAS) las barras de afuera de c tienen el apoyo lateral de
    §18.6.4.2: los ganchos van sobre las barras de abajo, así que arriba tienen que caer barras en los mismos
    lugares (cada gancho abraza una de arriba y una de abajo)."""
    estribo = c.estribo or 4
    return any(apoyo_lateral_cumple(_seccion(c, estribo=estribo, ramas=r)) for r in range(2, RAMAS_MAXIMAS + 1))


def apoyo_lateral_cumple(c):
    """Si las barras de afuera, abajo y arriba, tienen el apoyo lateral de §18.6.4.2 con las ramas de c."""
    for arriba in (False, True):
        seguidas, libre, separacion, _ = dv.apoyo_lateral(c, arriba)
        if seguidas or libre > dv.APOYO_LATERAL_LIBRE + TOL or separacion > dv.APOYO_LATERAL_SEPARACION + TOL:
            return False
    return True


def _separacion(modelo, d, c, zona):
    """La separación permitida (redondeada hacia abajo) de la zona ("", "extremos" o "centro") de la sección c,
    o None si no alcanza (Vs > 8√f'c·bw·d o menos de S_MINIMA). Se itera porque Vc depende de s (Av,min)."""
    s = None
    for _ in range(6):
        prueba = reevaluar(modelo, d, c)
        z = next((z for z in prueba.zonas if z.zona == zona), None)
        if z is None:
            return None
        if formulas.vs_requerido(z.vu.valor, z.vc) > formulas.vn_maximo(c.fc, c.b, z.d, 0.0) * (1 + 1e-9):
            return None
        nueva = _abajo(min(z.s_maxima, S_MAXIMA), REDONDEO_S)
        if nueva < S_MINIMA - TOL:
            return None
        if s is not None and abs(nueva - s) < TOL:
            return s
        s = nueva
        c = _seccion(c, **({"s_centro": s} if zona == "centro" else {"s_estribo": s}))
    return s


def _uniforme(modelo, d, c):
    c = _seccion(c, s_estribo=max(c.s_estribo, 0.10), s_centro=0.0, zona_extremo=0.0)
    s = _separacion(modelo, d, c, "")
    return None if s is None else _seccion(c, s_estribo=s, s_centro=0.0, zona_extremo=0.0)


def _en_zonas(modelo, d, c, especial):
    """Dos zonas: s de los extremos (con el Vu de la cara), la zona de extremos ≥ la necesaria (y ≥ 2h en
    pórtico especial) y s del centro (con el Vu del borde de la zona)."""
    ln = d.xj - d.xi
    zona = _arriba(2 * c.h if especial else max(c.h, 0.10), REDONDEO_LARGO)
    s_ext = _separacion(modelo, d, _seccion(c, s_estribo=0.10, s_centro=0.0, zona_extremo=0.0), "")  # la de la cara
    if s_ext is None:
        return None
    for _ in range(8):
        if 2 * zona >= ln - TOL:
            return None
        prueba = _seccion(c, s_estribo=s_ext, s_centro=max(s_ext + REDONDEO_S, 0.30), zona_extremo=zona)
        s_c = _separacion(modelo, d, prueba, "centro")
        if s_c is None or s_c <= s_ext + TOL or ln - 2 * zona < s_c - TOL:     # sin lugar para un estribo
            return None
        prueba = _seccion(prueba, s_centro=s_c)
        evaluada = reevaluar(modelo, d, prueba)
        necesaria = _arriba(evaluada.zona_minima, REDONDEO_LARGO)
        if necesaria <= zona + TOL:
            # y la s de los extremos, ahora con su zona (el Vu de la cara no cambia)
            s_e = _separacion(modelo, d, prueba, "extremos")
            if s_e is None:
                return None
            return _seccion(prueba, s_estribo=min(s_e, s_c))
        zona = necesaria
    return None


def _cantidad_estribos(c, ln):
    """Cuántos estribos lleva la viga entre sus caras, más o menos (para elegir uniforme o en zonas)."""
    if not cc.tiene_zonas(c):
        return math.ceil(ln / c.s_estribo) + 1
    z = cc.zona_extremo(c)
    return 2 * math.ceil(z / c.s_estribo) + math.ceil(max(ln - 2 * z, 0.0) / c.s_centro) + 1


# ---------------------------------------------------------------- Cortes en zona de tracción
def _cortes_en_traccion(modelo, d, c):
    """Alarga de a REDONDEO_LARGO los bastones que terminan en zona de tracción con Vu > ⅔φVn (§9.7.3.5(a))."""
    ln = d.xj - d.xi
    for _ in range(3 * int(ln / REDONDEO_LARGO) + 6):          # los tres grupos pueden crecer hasta ℓn
        prueba = reevaluar(modelo, d, c)
        cambio = False
        for clave in ("i", "j", "inf"):
            if clave not in prueba.cortes:
                continue
            for x in (prueba.cortes[clave] if clave == "inf" else (prueba.cortes[clave],)):
                if not d.xi + TOL < x < d.xj - TOL:
                    continue
                m = float(np.interp(x, prueba.x, prueba.my_max if clave == "inf" else -prueba.my_min))
                if m <= 1e-9:
                    continue
                vu = float(np.interp(x, prueba.x, prueba.v_diseno))
                if vu <= 2 / 3 * float(prueba.phi_vn_en(np.array([x]))[0]) * (1 + 1e-9):
                    continue
                if clave == "inf":
                    c = _seccion(c, largo_inf=min(c.largo_inf + 2 * REDONDEO_LARGO, ln))
                else:
                    li, lj, _ = cc.largos_bastones(c, d.xi, d.xj)
                    actual = li if clave == "i" else lj
                    c = _seccion(c, **{f"largo_{clave}": min(actual + REDONDEO_LARGO, _arriba(ln, REDONDEO_LARGO))})
                cambio = True
                break
            if cambio:
                break
        if not cambio:
            return c
    return c
