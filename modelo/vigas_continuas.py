"""Vigas continuas: varias vigas unidas por nodos cuyo acero sigue de un claro al otro (despiece continuo,
como las alineaciones de CYPE; decisión del usuario, diciembre de 2026).

Una viga continua es una cadena de barras con sección de viga (modelo/concreto.py, forma "viga"), que no son
columnas, consecutivas (cada una comparte un nodo con la siguiente), sin ramas y con el mismo b × h. Puede ser
quebrada (el techo a dos aguas del marco de ejemplo y su alero). Se guarda en Modelo.vigas_continuas
({id: [IDs de barra en orden, de un extremo al otro]}); no cambia el análisis: cada claro sigue siendo una
barra con su sección y se diseña sola (modelo/diseno_viga.py). Lo que pide la continuidad es el despiece:

- las **corridas** (abajo y arriba: cantidad y número de barra) son las mismas en todos los claros (son las
  mismas barras, que siguen a través de los nudos);
- en un **apoyo compartido**, los bastones de arriba de los dos claros son las mismas barras: la misma
  cantidad a los dos lados, cada lado con su largo desde la cara.

unir() arma la cadena y deja el acero así (unificar), con_continuidad() lleva a los vecinos un cambio hecho en
un claro y diferencias() dice dónde no se cumple (para las comprobaciones). Borrar, dividir o unir barras
actualiza las cadenas (revisar y reemplazar).
"""
import numpy as np

from modelo import concreto as cc

TOL = 1e-9
CORRIDAS = ("n", "barra", "n_sup", "barra_sup")


def _es_viga(modelo, eid):
    from modelo.diseno_viga import seccion_viga
    return eid in modelo.elementos and seccion_viga(modelo, eid) is not None


def _nodos(modelo, eid):
    el = modelo.elementos[eid]
    return el.ni, el.nj


def lado_en(modelo, eid, nid):
    """"i" o "j": el extremo de la barra que está en el nodo nid."""
    return "i" if modelo.elementos[eid].ni == nid else "j"


def ordenar(modelo, barras):
    """Las barras en orden de cadena (cada una comparte un nodo con la siguiente y ningún nodo con una tercera),
    empezando por el extremo de coordenadas menores (x, luego y, luego z); None si no forman una cadena."""
    barras = list(dict.fromkeys(barras))
    if not barras or any(e not in modelo.elementos for e in barras):
        return None
    if len(barras) == 1:
        return barras
    por_nodo = {}
    for e in barras:
        for n in _nodos(modelo, e):
            por_nodo.setdefault(n, []).append(e)
    if any(len(v) > 2 for v in por_nodo.values()):
        return None
    puntas = [n for n, v in por_nodo.items() if len(v) == 1]
    if len(puntas) != 2:
        return None                                # un ciclo, o barras sueltas
    inicio = min(puntas, key=lambda n: tuple(np.round(modelo.nodos[n].coords, 9)))
    orden, nodo, usadas = [], inicio, set()
    while True:
        siguientes = [e for e in por_nodo[nodo] if e not in usadas]
        if not siguientes:
            break
        e = siguientes[0]
        orden.append(e)
        usadas.add(e)
        ni, nj = _nodos(modelo, e)
        nodo = nj if nodo == ni else ni
    return orden if len(orden) == len(barras) else None


def cadena(modelo, barras):
    """Las barras ordenadas como viga continua, o ValueError con el porqué: al menos dos, vigas con sección de
    viga (no columnas), consecutivas y en una sola cadena, y con el mismo b × h."""
    barras = list(dict.fromkeys(barras))
    if len(barras) < 2:
        raise ValueError("Elige al menos dos vigas unidas por nodos")
    no = [e for e in barras if not _es_viga(modelo, e)]
    if no:
        raise ValueError(f"No son vigas con sección de viga: {', '.join(map(str, no))} (las columnas, las barras sin "
                         "sección o con una rectangular de columna no entran)")
    orden = ordenar(modelo, barras)
    if orden is None:
        raise ValueError("Las vigas deben ir una tras otra, unidas por nodos, en una sola cadena (sin ramas)")
    medidas = {(round(c.b, 6), round(c.h, 6)) for c in (seccion(modelo, e) for e in orden)}
    if len(medidas) > 1:
        raise ValueError("Las vigas de una viga continua deben tener el mismo b × h (las barras siguen derechas)")
    return orden


def seccion(modelo, eid):
    """El Concreto de la sección de viga de la barra."""
    return modelo.secciones[modelo.elementos[eid].seccion].concreto


def grupo_de(modelo, eid):
    """ID de la viga continua de la barra, o None."""
    return next((gid for gid, barras in modelo.vigas_continuas.items() if eid in barras), None)


def barras_de(modelo, eid):
    """Las barras de la viga continua de eid (en orden), o [eid] si no está en ninguna."""
    gid = grupo_de(modelo, eid)
    return list(modelo.vigas_continuas[gid]) if gid is not None else [eid]


def apoyos_compartidos(modelo, barras):
    """[(nodo, barra a, lado de a, barra b, lado de b)]: los apoyos interiores de una cadena (barras en orden)."""
    salida = []
    for a, b in zip(barras, barras[1:]):
        comun = set(_nodos(modelo, a)) & set(_nodos(modelo, b))
        if comun:
            n = comun.pop()
            salida.append((n, a, lado_en(modelo, a, n), b, lado_en(modelo, b, n)))
    return salida


def _bastones(c, lado):
    return c.bastones_i if lado == "i" else c.bastones_j


# ---------------------------------------------------------------- Armar y deshacer
def unir(modelo, barras):
    """Une las barras en una viga continua (las saca de las que tuvieran) y unifica su acero (unificar).
    Devuelve (ID de la viga continua, barras cuya sección cambió)."""
    orden = cadena(modelo, barras)
    separar(modelo, orden)
    gid = modelo._nuevo_id("continua")
    modelo.vigas_continuas[gid] = orden
    return gid, unificar(modelo, gid)


def separar(modelo, barras):
    """Saca las barras de sus vigas continuas (lo que queda de cada una sigue si son al menos dos seguidas).
    Devuelve las IDs de las vigas continuas que cambiaron."""
    cambiadas = []
    for gid, lista in list(modelo.vigas_continuas.items()):
        if any(e in lista for e in barras):
            modelo.vigas_continuas[gid] = [e for e in lista if e not in barras]
            cambiadas.append(gid)
    revisar(modelo)
    return cambiadas


def revisar(modelo):
    """Deja las vigas continuas válidas después de borrar o cambiar barras: quita las que ya no existen o ya no
    son vigas y parte la cadena donde dos seguidas ya no comparten un nodo (cada pedazo de dos o más barras
    sigue; el primero con el mismo ID)."""
    for gid, lista in list(modelo.vigas_continuas.items()):
        lista = [e for e in lista if _es_viga(modelo, e)]
        pedazos, actual = [], []
        for e in lista:
            if actual and not set(_nodos(modelo, actual[-1])) & set(_nodos(modelo, e)):
                pedazos.append(actual)
                actual = []
            actual.append(e)
        if actual:
            pedazos.append(actual)
        pedazos = [p for p in pedazos if len(p) >= 2 and ordenar(modelo, p) is not None]
        if not pedazos:
            del modelo.vigas_continuas[gid]
            continue
        modelo.vigas_continuas[gid] = pedazos[0]
        for p in pedazos[1:]:
            modelo.vigas_continuas[modelo._nuevo_id("continua")] = p


def reemplazar(modelo, viejas, nuevas):
    """Las barras viejas (una dividida, o dos unidas) pasan a ser las nuevas (en orden de i a j de la vieja) en
    su viga continua, en el mismo lugar de la cadena."""
    for gid, lista in modelo.vigas_continuas.items():
        if not any(e in lista for e in viejas):
            continue
        pos = min(lista.index(e) for e in viejas if e in lista)
        resto = [e for e in lista if e not in viejas]
        for intento in (list(nuevas), list(reversed(nuevas))):
            candidata = resto[:pos] + intento + resto[pos:]
            if all(set(_nodos(modelo, a)) & set(_nodos(modelo, b)) for a, b in zip(candidata, candidata[1:])
                   if a in modelo.elementos and b in modelo.elementos):
                modelo.vigas_continuas[gid] = candidata
                break
        else:
            modelo.vigas_continuas[gid] = resto[:pos] + list(nuevas) + resto[pos:]
    revisar(modelo)


# ---------------------------------------------------------------- El acero de la continuidad
def unificar(modelo, gid):
    """Deja el acero de la viga continua gid como lo pide la continuidad: en cada cara, las corridas del claro
    que más área tiene ahí, en todos los claros; en cada apoyo compartido, la mayor cantidad de bastones de los
    dos lados (cada lado con su largo). Crea o busca una sección por barra. Devuelve las barras que cambiaron.
    ValueError si el acero resultante no cabe en alguna (no cambia nada)."""
    barras = modelo.vigas_continuas[gid]
    secciones = {e: seccion(modelo, e) for e in barras}
    abajo = max(secciones.values(), key=lambda c: (c.nx * cc.area_barra(c.barra), c.barra))
    arriba = max(secciones.values(), key=lambda c: (c.n_sup * cc.area_barra(c.barra_sup), c.barra_sup))
    datos = {e: {**cc.datos_viga(c), "n": abajo.nx, "barra": abajo.barra, "n_sup": arriba.n_sup,
                 "barra_sup": arriba.barra_sup} for e, c in secciones.items()}
    for _n, a, lado_a, b, lado_b in apoyos_compartidos(modelo, barras):
        k = max(_bastones(secciones[a], lado_a), _bastones(secciones[b], lado_b))
        datos[a][f"bastones_{lado_a}"] = datos[b][f"bastones_{lado_b}"] = k
    return aplicar(modelo, datos)


def aplicar(modelo, datos):
    """Pone en cada barra {eid: datos de viga} una sección de viga con esos datos (la que ya existe o una nueva,
    con el material de su sección). Primero valida todas: si una no sirve, ValueError y no cambia nada.
    Devuelve las barras cuya sección cambió."""
    for e, d in datos.items():
        sec = modelo.secciones[modelo.elementos[e].seccion]
        try:
            cc.buscar_seccion_viga(modelo, sec.material, **d)
        except ValueError as err:
            raise ValueError(f"Elemento {e}: {err}") from err
    cambiadas = []
    for e, d in datos.items():
        sec = modelo.secciones[modelo.elementos[e].seccion]
        sid, _nueva = cc.buscar_o_crear_seccion_viga(modelo, sec.material, **d)
        if sid != modelo.elementos[e].seccion:
            modelo.asignar_seccion(e, sid)
            cambiadas.append(e)
    return cambiadas


def con_continuidad(modelo, cambios):
    """{eid: datos de viga} con los cambios hechos en unos claros llevados a sus vigas continuas: las corridas
    a todos los claros de la cadena y los bastones de un apoyo compartido al claro vecino (su largo queda)."""
    salida = dict(cambios)
    for eid, d in cambios.items():
        gid = grupo_de(modelo, eid)
        if gid is None:
            continue
        barras = modelo.vigas_continuas[gid]
        for otra in barras:
            if otra == eid:
                continue
            base = salida.get(otra) or cc.datos_viga(seccion(modelo, otra))
            salida[otra] = {**base, **{k: d[k] for k in CORRIDAS}}
        for _n, a, lado_a, b, lado_b in apoyos_compartidos(modelo, barras):
            for yo, mi_lado, vecino, su_lado in ((a, lado_a, b, lado_b), (b, lado_b, a, lado_a)):
                if yo == eid:
                    salida[vecino][f"bastones_{su_lado}"] = d[f"bastones_{mi_lado}"]
    return salida


def diferencias(modelo, eid):
    """La continuidad de la viga continua de eid, en sus corridas y en sus apoyos: [(texto, cumple, detalle)]
    (vacía si no está en ninguna)."""
    gid = grupo_de(modelo, eid)
    if gid is None:
        return []
    barras = modelo.vigas_continuas[gid]
    yo = seccion(modelo, eid)
    salida = []
    distintas = [e for e in barras if e != eid and (seccion(modelo, e).nx, seccion(modelo, e).barra,
                                                    seccion(modelo, e).n_sup, seccion(modelo, e).barra_sup)
                 != (yo.nx, yo.barra, yo.n_sup, yo.barra_sup)]
    salida.append(("Corridas iguales en toda la viga continua", not distintas,
                   "las de abajo y las de arriba siguen por todos los claros" + (
                       f"; distintas en el elemento {', '.join(map(str, distintas))}" if distintas else "")))
    for n, a, lado_a, b, lado_b in apoyos_compartidos(modelo, barras):
        if eid not in (a, b):
            continue
        ka, kb = _bastones(seccion(modelo, a), lado_a), _bastones(seccion(modelo, b), lado_b)
        salida.append((f"Bastones del nodo {n} iguales a los dos lados", ka == kb,
                       f"elemento {a}: {ka}, elemento {b}: {kb} (son las mismas barras, que cruzan el nudo)"))
    return salida
