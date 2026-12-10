"""Edición del modelo como en ETABS (menú Editar): mover, replicar, extruir, dividir y unir barras y paños.

Todo es Python puro y trabaja sobre un Modelo (no usa Qt ni VTK). Cada función cambia el modelo que recibe y,
si algo no se puede, lanza ValueError con un texto claro. La ventana prueba cada edición en una copia antes
de aplicarla (un paso de Deshacer), así que una edición a medias nunca queda en el modelo.

- mover: los nodos elegidos (y los de las barras elegidas) se desplazan Δ; las barras que no se eligieron se
  estiran y siguen unidas a los nodos que no se movieron.
- replicar: copias de nodos y barras (con su sección, α, apoyos y cargas si se pide) a cada desplazamiento;
  se unen a los nodos que ya están en ese lugar.
- extruir: de cada nodo sale una barra (o una cadena de n barras) en la dirección Δ.
- dividir: una barra en n partes, en una distancia, en los nodos que caen sobre ella, en sus cruces con
  otras barras o en los ejes y niveles. Sus cargas se reparten (la uniforme en cada parte; la puntual y el
  momento, a la parte donde caen; la trapezoidal, partida con sus valores interpolados) y los paños que se
  apoyaban en ella pasan a las partes.
- unir: dos barras en línea, consecutivas, iguales (material, sección y α), con un nodo en común que no tiene
  otra barra, apoyo ni cargas: una sola barra, con las cargas de las dos.
- dividir y unir paños: un paño por claro (cuando sus vigas están partidas en los mismos puntos), o dos
  paños vecinos de la misma losa con las mismas cargas en uno.
"""
import numpy as np

from calculo.tolerancias import TOL_LONGITUD


# ---------------------------------------------------------------- Ayudas
def _punto(modelo, nid):
    return np.array(modelo.nodos[nid].coords, dtype=float)


def _largo(modelo, eid):
    el = modelo.elementos[eid]
    return float(np.linalg.norm(_punto(modelo, el.nj) - _punto(modelo, el.ni)))


def _nodo_o_nuevo(modelo, p):
    """El nodo que ya está en p o uno nuevo. Devuelve (ID, nuevo)."""
    nid = modelo.nodo_en(*p)
    if nid is not None:
        return nid, False
    return modelo.agregar_nodo(*(float(c) for c in p)), True


def _barra_o_nueva(modelo, ni, nj, el):
    """La barra entre ni y nj si ya está, o una nueva con el material, la sección y α de el (y sus
    liberaciones, si las tiene). Devuelve (ID, nueva)."""
    existente = modelo.elemento_entre(ni, nj)
    if existente is not None:
        return existente, False
    eid = modelo.agregar_elemento(ni, nj, el.material, el.seccion, el.alfa)
    if getattr(el, "liberaciones", None):
        modelo.elementos[eid].liberaciones = list(el.liberaciones)
    return eid, True


def _copiar_carga_barra(modelo, c, eid, **cambios):
    """Una carga de barra como c, en la barra eid, con los cambios dados (a, b, valor, valor2, tipo)."""
    datos = dict(tipo=c.tipo, valor=c.valor, direccion=c.direccion, a=c.a, valor2=c.valor2, b=c.b)
    datos.update(cambios)
    if datos["tipo"] == "trapezoidal":
        return modelo.agregar_carga_barra(eid, "trapezoidal", datos["valor"], datos["direccion"], datos["a"], c.caso,
                                          valor2=datos["valor2"], b=datos["b"])
    return modelo.agregar_carga_barra(eid, datos["tipo"], datos["valor"], datos["direccion"], datos["a"], c.caso)


def _reemplazar_en_panos(modelo, viejas, nuevas):
    """Los paños que se apoyaban en las barras `viejas` pasan a apoyarse en `nuevas` (en su lugar, en orden)."""
    for losa in getattr(modelo, "losas", {}).values():
        for pano in losa.panos.values():
            for lado in ("apoyo_a", "apoyo_b"):
                lista = getattr(pano, lado)
                if any(e in lista for e in viejas):
                    salida = []
                    for e in lista:
                        if e in viejas:
                            salida.extend(n for n in nuevas if n not in salida)
                        elif e not in salida:
                            salida.append(e)
                    setattr(pano, lado, salida)


def _reemplazar_en_continuas(modelo, viejas, nuevas):
    """Las vigas continuas que tenían las barras `viejas` pasan a tener `nuevas` en su lugar (modelo/vigas_continuas.py)."""
    if getattr(modelo, "vigas_continuas", None):
        from modelo.vigas_continuas import reemplazar
        reemplazar(modelo, viejas, nuevas)


def revisar_losas(modelo):
    """ValueError si alguna losa ya no se puede armar (después de mover, dividir o unir)."""
    from modelo import losas as ml
    for losa in getattr(modelo, "losas", {}).values():
        if losa.panos:
            ml.geometrias(modelo, losa)
            ml.franjas(modelo, losa)


# ---------------------------------------------------------------- Mover
def mover(modelo, nodos, delta):
    """Desplaza los nodos (IDs) en delta (m). Las barras conectadas se estiran y siguen unidas. Si una barra
    se da vuelta (cambia su nodo inicial), sus cargas se pasan al nuevo sentido. ValueError si un nodo cae
    sobre otro, si una barra queda de largo cero o si una losa deja de servir."""
    delta = np.asarray(delta, dtype=float)
    nodos = set(nodos)
    if not nodos or np.linalg.norm(delta) < TOL_LONGITUD:
        raise ValueError("Nada que mover")
    mover_a(modelo, {nid: _punto(modelo, nid) + delta for nid in nodos})


def seguir_ejes(modelo, cambios):
    """Definir → Ejes y niveles con «Mover los nodos con los ejes»: cambios = {k: [(viejo, nuevo), ...]} para
    k = 0 (ejes en X: x), 1 (ejes en Y: y) y 2 (niveles: z). Cada nodo que estaba en un valor viejo pasa al
    nuevo en esa coordenada. Devuelve cuántos nodos se movieron."""
    posiciones = {}
    for nid in modelo.nodos:
        p = _punto(modelo, nid)
        q = p.copy()
        for k, pares in cambios.items():
            for viejo, nuevo in pares:
                if abs(p[k] - viejo) < TOL_LONGITUD and abs(nuevo - viejo) >= TOL_LONGITUD:
                    q[k] = nuevo
                    break
        if np.linalg.norm(q - p) >= TOL_LONGITUD:
            posiciones[nid] = q
    if posiciones:
        mover_a(modelo, posiciones)
    return len(posiciones)


def mover_a(modelo, nuevos):
    """Pone cada nodo en su posición nueva ({ID: punto}), con las mismas revisiones que mover."""
    nodos = set(nuevos)
    nuevos = {nid: np.asarray(p, dtype=float) for nid, p in nuevos.items()}
    quietos = [(nid, _punto(modelo, nid)) for nid in modelo.nodos if nid not in nodos]
    puestos = list(nuevos.items())
    for i, (nid, p) in enumerate(puestos):
        for otro, q in puestos[i + 1:]:
            if np.linalg.norm(p - q) < TOL_LONGITUD:
                raise ValueError(f"Los nodos {nid} y {otro} quedarían en el mismo lugar")
    for nid, p in nuevos.items():
        for otro, q in quietos:
            if np.linalg.norm(p - q) < TOL_LONGITUD:
                raise ValueError(f"El nodo {nid} caería sobre el nodo {otro}")
    afectadas = {eid for eid, el in modelo.elementos.items() if el.ni in nodos or el.nj in nodos}
    antes = {eid: (modelo.elementos[eid].ni, modelo.elementos[eid].nj, _largo(modelo, eid)) for eid in afectadas}
    for eid in afectadas:
        el = modelo.elementos[eid]
        pi = nuevos.get(el.ni, _punto(modelo, el.ni))
        pj = nuevos.get(el.nj, _punto(modelo, el.nj))
        if np.linalg.norm(pj - pi) < TOL_LONGITUD:
            raise ValueError(f"La barra {eid} quedaría de largo cero")
    for nid, p in nuevos.items():
        n = modelo.nodos[nid]
        n.x, n.y, n.z = (float(c) for c in p)
    for eid in afectadas:
        el = modelo.elementos[eid]
        el.ni, el.nj = modelo._ordenar(el.ni, el.nj)
        ni0, nj0, largo0 = antes[eid]
        if (el.ni, el.nj) != (ni0, nj0):
            _dar_vuelta_cargas(modelo, eid, largo0)
        else:
            _escalar_cargas(modelo, eid, largo0)
    revisar_losas(modelo)


def _escalar_cargas(modelo, eid, largo0):
    """La barra cambió de largo: las cargas en un punto quedan a la misma fracción del largo."""
    largo = _largo(modelo, eid)
    if abs(largo - largo0) < TOL_LONGITUD:
        return
    k = largo / largo0
    for cid in modelo.cargas_en("barra", eid):
        c = modelo.cargas[cid]
        c.a *= k
        c.b *= k


def _dar_vuelta_cargas(modelo, eid, largo0):
    """La barra quedó al revés (su nodo inicial ahora es el otro): a → L − a, y en la trapezoidal se cambian
    los extremos. Una carga en ejes locales x (a lo largo) cambia de signo; en y o z locales no se puede saber
    sin rehacer la terna: se rechaza."""
    largo = _largo(modelo, eid)
    k = largo / largo0
    for cid in modelo.cargas_en("barra", eid):
        c = modelo.cargas[cid]
        if c.direccion in ("y", "z"):
            raise ValueError(f"La barra {eid} se daría vuelta y tiene cargas en ejes locales y o z: muévela en dos "
                             "pasos o pasa sus cargas a ejes globales")
        if c.direccion == "x":
            c.valor, c.valor2 = -c.valor, -c.valor2
        if c.tipo == "trapezoidal":
            c.a, c.b, c.valor, c.valor2 = (largo0 - c.b) * k, (largo0 - c.a) * k, c.valor2, c.valor
        elif c.tipo != "uniforme":
            c.a = (largo0 - c.a) * k


# ---------------------------------------------------------------- Replicar y extruir
def replicar(modelo, nodos, barras, desplazamientos, con_apoyos=False, con_cargas=False):
    """Copia los nodos y las barras (con sus nodos) a cada desplazamiento de la lista (m). Las copias se unen
    a los nodos y las barras que ya estén en ese lugar. Con con_apoyos, los nodos copiados llevan el apoyo
    del original; con con_cargas, las cargas de los nodos y las barras (en sus mismos casos). Devuelve las
    listas (nodos nuevos, barras nuevas)."""
    barras = [e for e in barras if e in modelo.elementos]
    todos = set(nodos) | {n for e in barras for n in (modelo.elementos[e].ni, modelo.elementos[e].nj)}
    if not todos:
        raise ValueError("Elige nodos o barras para replicar")
    nuevos_n, nuevas_b = [], []
    for delta in desplazamientos:
        delta = np.asarray(delta, dtype=float)
        if np.linalg.norm(delta) < TOL_LONGITUD:
            continue
        mapa = {}
        for nid in sorted(todos):
            copia, nuevo = _nodo_o_nuevo(modelo, _punto(modelo, nid) + delta)
            mapa[nid] = copia
            if nuevo:
                nuevos_n.append(copia)
            if con_apoyos and any(modelo.nodos[nid].apoyo):
                modelo.nodos[copia].apoyo = list(modelo.nodos[nid].apoyo)
            if con_cargas and nid in nodos:
                for cid in modelo.cargas_en("nodo", nid):
                    c = modelo.cargas[cid]
                    modelo.agregar_carga_nodal(copia, list(c.fuerzas), c.caso)
        for eid in barras:
            el = modelo.elementos[eid]
            copia, nueva = _barra_o_nueva(modelo, mapa[el.ni], mapa[el.nj], el)
            if nueva:
                nuevas_b.append(copia)
                if con_cargas:
                    for cid in modelo.cargas_en("barra", eid):
                        _copiar_carga_barra(modelo, modelo.cargas[cid], copia)
    if not nuevos_n and not nuevas_b:
        raise ValueError("Las copias caen sobre lo que ya existe: no se agregó nada")
    return nuevos_n, nuevas_b


def extruir(modelo, nodos, delta, n=1, material=None, seccion=None):
    """De cada nodo sale una cadena de n barras, cada una de largo |delta| en la dirección de delta (como
    Extrude Joints to Frames de ETABS), con esa sección y su material. Reusa los nodos que ya estén en su
    lugar. Devuelve las barras nuevas."""
    delta = np.asarray(delta, dtype=float)
    if np.linalg.norm(delta) < TOL_LONGITUD:
        raise ValueError("El desplazamiento de la extrusión no puede ser cero")
    if not nodos:
        raise ValueError("Elige los nodos que se extruyen")
    if n < 1:
        raise ValueError("Pon al menos una barra")
    nuevas = []
    for nid in sorted(nodos):
        anterior = nid
        for k in range(1, int(n) + 1):
            siguiente, _ = _nodo_o_nuevo(modelo, _punto(modelo, nid) + k * delta)
            if modelo.elemento_entre(anterior, siguiente) is None:
                nuevas.append(modelo.agregar_elemento(anterior, siguiente, material, seccion))
            anterior = siguiente
    if not nuevas:
        raise ValueError("Esas barras ya existen")
    return nuevas


# ---------------------------------------------------------------- Dividir barras
def dividir(modelo, eid, distancias):
    """Parte la barra eid en las distancias dadas desde su nodo i (m; las que caen en los extremos o fuera se
    ignoran). Las partes llevan su material, sección y α; sus cargas se reparten y los paños que se apoyaban
    en ella pasan a las partes. Devuelve las IDs de las partes, de i a j (o [eid] si no se partió)."""
    el = modelo.elementos[eid]
    largo = _largo(modelo, eid)
    cortes = sorted({round(float(x), 9) for x in distancias if TOL_LONGITUD < x < largo - TOL_LONGITUD})
    if not cortes:
        return [eid]
    pi, pj = _punto(modelo, el.ni), _punto(modelo, el.nj)
    eje = (pj - pi) / largo
    nodos = [el.ni] + [_nodo_o_nuevo(modelo, pi + x * eje)[0] for x in cortes] + [el.nj]
    xs = [0.0] + cortes + [largo]
    partes = []
    for (a, b) in zip(nodos, nodos[1:]):
        nueva = modelo.agregar_elemento(a, b, el.material, el.seccion, el.alfa)
        partes.append(nueva)
    # Las liberaciones de los extremos de afuera (las de adentro quedan continuas)
    lib = getattr(el, "liberaciones", None)
    if lib:
        modelo.elementos[partes[0]].liberaciones = list(lib[:6]) + [False] * 6
        modelo.elementos[partes[-1]].liberaciones = [False] * 6 + list(lib[6:])
        if len(partes) == 1:
            modelo.elementos[partes[0]].liberaciones = list(lib)
    for cid in modelo.cargas_en("barra", eid):
        c = modelo.cargas.pop(cid)
        _repartir(modelo, c, partes, xs)
    _reemplazar_en_panos(modelo, [eid], partes)
    del modelo.elementos[eid]
    _reemplazar_en_continuas(modelo, [eid], partes)
    return partes


def _repartir(modelo, c, partes, xs):
    """Pasa la carga c de la barra original a sus partes (xs: dónde empieza y termina cada parte)."""
    if c.tipo == "uniforme":
        for e in partes:
            _copiar_carga_barra(modelo, c, e)
        return
    if c.tipo in ("puntual", "momento"):
        for k, e in enumerate(partes):
            x0, x1 = xs[k], xs[k + 1]
            if c.a < x1 - 1e-12 or k == len(partes) - 1:
                _copiar_carga_barra(modelo, c, e, a=max(0.0, c.a - x0))
                return
    # trapezoidal: cada parte, su pedazo, con los valores interpolados
    a, b = c.a, c.b

    def valor(x):
        return c.valor + (c.valor2 - c.valor) * (x - a) / (b - a)
    for k, e in enumerate(partes):
        x0, x1 = xs[k], xs[k + 1]
        s, t = max(a, x0), min(b, x1)
        if t - s > TOL_LONGITUD:
            _copiar_carga_barra(modelo, c, e, a=s - x0, b=t - x0, valor=valor(s), valor2=valor(t))


def dividir_en_partes(modelo, eid, n):
    largo = _largo(modelo, eid)
    if n < 2:
        raise ValueError("Divide en 2 partes o más")
    return dividir(modelo, eid, [largo * k / n for k in range(1, int(n))])


def _sobre(modelo, eid, p):
    """La distancia desde el nodo i si el punto p cae sobre la barra (sin contar sus extremos), o None."""
    el = modelo.elementos[eid]
    pi, pj = _punto(modelo, el.ni), _punto(modelo, el.nj)
    d = pj - pi
    largo = np.linalg.norm(d)
    t = float((p - pi) @ d / largo ** 2)
    if not TOL_LONGITUD / largo < t < 1 - TOL_LONGITUD / largo:
        return None
    if np.linalg.norm(pi + t * d - p) > TOL_LONGITUD:
        return None
    return t * largo


def dividir_en_nodos(modelo, eid):
    """En los nodos que caen sobre la barra (como "Divide at intersections with selected joints")."""
    el = modelo.elementos[eid]
    distancias = [x for nid in modelo.nodos if nid not in (el.ni, el.nj)
                  if (x := _sobre(modelo, eid, _punto(modelo, nid))) is not None]
    return dividir(modelo, eid, distancias)


def _cruce(p1, q1, p2, q2):
    """El punto donde se cruzan los segmentos p1q1 y p2q2 (3D, a menos de TOL_LONGITUD), o None."""
    d1, d2, r = q1 - p1, q2 - p2, p1 - p2
    a, e, f = d1 @ d1, d2 @ d2, d2 @ r
    b, c = d1 @ d2, d1 @ r
    den = a * e - b * b
    if den < 1e-12 * a * e:                     # paralelas
        return None
    s = np.clip((b * f - c * e) / den, 0.0, 1.0)
    t = np.clip((a * f - b * c) / den, 0.0, 1.0)
    x1, x2 = p1 + s * d1, p2 + t * d2
    return (x1 + x2) / 2 if np.linalg.norm(x1 - x2) < TOL_LONGITUD else None


def dividir_en_cruces(modelo, barras):
    """Parte las barras elegidas donde se cruzan entre sí (y en los nodos que caen sobre ellas). Devuelve todas
    las partes."""
    barras = [e for e in barras if e in modelo.elementos]
    cortes = {e: [] for e in barras}
    for i, e1 in enumerate(barras):
        a1, b1 = (_punto(modelo, n) for n in (modelo.elementos[e1].ni, modelo.elementos[e1].nj))
        for e2 in barras[i + 1:]:
            a2, b2 = (_punto(modelo, n) for n in (modelo.elementos[e2].ni, modelo.elementos[e2].nj))
            p = _cruce(a1, b1, a2, b2)
            if p is None:
                continue
            for e in (e1, e2):
                x = _sobre(modelo, e, p)
                if x is not None:
                    cortes[e].append(x)
    partes = []
    for e in barras:
        el = modelo.elementos[e]
        cortes[e] += [x for nid in modelo.nodos if nid not in (el.ni, el.nj)
                      if (x := _sobre(modelo, e, _punto(modelo, nid))) is not None]
        partes += dividir(modelo, e, cortes[e])
    return partes


def dividir_en_ejes(modelo, eid):
    """En los ejes que cruzan la barra (las vigas) y en los niveles (las columnas y las inclinadas)."""
    ejes = getattr(modelo, "ejes", None)
    if ejes is None:
        return [eid]
    el = modelo.elementos[eid]
    pi, pj = _punto(modelo, el.ni), _punto(modelo, el.nj)
    largo = np.linalg.norm(pj - pi)
    distancias = []
    for k, valores in ((0, [e.coordenada for e in ejes.x]), (1, [e.coordenada for e in ejes.y]),
                       (2, [n.cota for n in ejes.niveles])):
        if abs(pj[k] - pi[k]) < TOL_LONGITUD:
            continue
        for v in valores:
            t = (v - pi[k]) / (pj[k] - pi[k])
            if 0 < t < 1:
                distancias.append(t * largo)
    return dividir(modelo, eid, distancias)


# ---------------------------------------------------------------- Unir barras
def unir(modelo, e1, e2):
    """Une dos barras en línea y consecutivas en una. Deben tener el mismo material, sección y α, y el nodo
    que comparten no puede tener otras barras, apoyo ni cargas (se borra). Sus cargas pasan a la barra nueva
    (una uniforme de una sola parte, como trapezoidal en su tramo). Devuelve la ID de la barra nueva."""
    if e1 == e2:
        raise ValueError("Elige dos barras distintas")
    b1, b2 = modelo.elementos[e1], modelo.elementos[e2]
    comun = {b1.ni, b1.nj} & {b2.ni, b2.nj}
    if len(comun) != 1:
        raise ValueError(f"Las barras {e1} y {e2} no comparten un nodo")
    m = comun.pop()
    if (b1.material, b1.seccion, b1.alfa) != (b2.material, b2.seccion, b2.alfa):
        raise ValueError(f"Las barras {e1} y {e2} no tienen el mismo material, sección y α")
    a = b1.nj if b1.ni == m else b1.ni
    c = b2.nj if b2.ni == m else b2.ni
    pa, pm, pc = _punto(modelo, a), _punto(modelo, m), _punto(modelo, c)
    u, w = pm - pa, pc - pm
    if np.linalg.norm(np.cross(u, w)) > 1e-6 * np.linalg.norm(u) * np.linalg.norm(w) or u @ w <= 0:
        raise ValueError(f"Las barras {e1} y {e2} no están en línea")
    otras = [e for e in modelo.elementos_conectados(m) if e not in (e1, e2)]
    if otras:
        raise ValueError(f"Al nodo {m} llegan otras barras ({', '.join(map(str, otras))}): no se pueden unir")
    if any(modelo.nodos[m].apoyo):
        raise ValueError(f"El nodo {m} tiene apoyo: no se pueden unir")
    if modelo.cargas_en("nodo", m):
        raise ValueError(f"El nodo {m} tiene cargas: no se pueden unir")
    for e, b in ((e1, b1), (e2, b2)):
        lib = getattr(b, "liberaciones", None)
        if lib and any(lib[:6] if b.ni == m else lib[6:]):
            raise ValueError(f"La barra {e} tiene liberaciones en el nodo {m}: no se pueden unir")
    nueva = modelo.agregar_elemento(a, c, b1.material, b1.seccion, b1.alfa)
    extremos = {b.ni if b.ni != m else b.nj: (getattr(b, "liberaciones", None), b.ni != m) for b in (b1, b2)}
    lib = [False] * 12
    for lado, nid in ((0, modelo.elementos[nueva].ni), (1, modelo.elementos[nueva].nj)):
        propias, era_i = extremos[nid]
        if propias:
            lib[6 * lado:6 * lado + 6] = propias[:6] if era_i else propias[6:]
    modelo.elementos[nueva].liberaciones = lib if any(lib) else None
    total = _largo(modelo, nueva)
    nv = modelo.elementos[nueva]
    pinicio = _punto(modelo, nv.ni)
    for e in (e1, e2):
        b = modelo.elementos[e]
        largo = _largo(modelo, e)
        desde = float(np.linalg.norm(_punto(modelo, b.ni) - pinicio))   # las partes van en el mismo sentido
        for cid in modelo.cargas_en("barra", e):
            cg = modelo.cargas.pop(cid)
            if cg.tipo == "uniforme":
                _copiar_carga_barra(modelo, cg, nueva, tipo="trapezoidal", a=desde, b=desde + largo,
                                    valor=cg.valor, valor2=cg.valor)
            elif cg.tipo == "trapezoidal":
                _copiar_carga_barra(modelo, cg, nueva, a=desde + cg.a, b=desde + cg.b)
            else:
                _copiar_carga_barra(modelo, cg, nueva, a=min(desde + cg.a, total))
    _juntar_uniformes(modelo, nueva, total)
    _reemplazar_en_panos(modelo, [e1, e2], [nueva])
    del modelo.elementos[e1]
    del modelo.elementos[e2]
    del modelo.nodos[m]
    _reemplazar_en_continuas(modelo, [e1, e2], [nueva])
    return nueva


def _juntar_uniformes(modelo, eid, largo):
    """Dos trapezoidales iguales y constantes que juntas cubren toda la barra vuelven a ser una uniforme."""
    grupos = {}
    for cid in modelo.cargas_en("barra", eid):
        c = modelo.cargas[cid]
        if c.tipo == "trapezoidal" and abs(c.valor - c.valor2) < 1e-12:
            grupos.setdefault((c.caso, c.direccion, round(c.valor, 9)), []).append(cid)
    for (caso, direccion, valor), cids in grupos.items():
        tramos = sorted((modelo.cargas[c].a, modelo.cargas[c].b) for c in cids)
        seguido = abs(tramos[0][0]) < TOL_LONGITUD and abs(tramos[-1][1] - largo) < TOL_LONGITUD and all(
            abs(t0[1] - t1[0]) < TOL_LONGITUD for t0, t1 in zip(tramos, tramos[1:]))
        if seguido and len(cids) > 1:
            for c in cids:
                del modelo.cargas[c]
            modelo.agregar_carga_barra(eid, "uniforme", valor, direccion, 0.0, caso)


def unir_en_linea(modelo, barras):
    """Une todas las barras elegidas que se puedan unir de a dos (en línea y consecutivas). Devuelve las
    barras que quedaron."""
    barras = [e for e in barras if e in modelo.elementos]
    unidas = True
    while unidas:
        unidas = False
        for i, e1 in enumerate(barras):
            for e2 in barras[i + 1:]:
                try:
                    nueva = unir(modelo, e1, e2)
                except ValueError:
                    continue
                barras = [e for e in barras if e not in (e1, e2)] + [nueva]
                unidas = True
                break
            if unidas:
                break
    return barras


# ---------------------------------------------------------------- Paños
def dividir_pano(modelo, pid):
    """Un paño cuyas vigas de apoyo están partidas se vuelve un paño por claro (un par de barras enfrentadas),
    en la misma losa y con las mismas cargas. Las dos vigas deben estar partidas en los mismos puntos.
    Devuelve los paños nuevos."""
    from modelo import losas as ml
    lid = modelo.losa_de_pano(pid)
    if lid is None:
        raise ValueError(f"El paño {pid} no existe")
    losa = modelo.losas[lid]
    pano = losa.panos[pid]
    if len(pano.apoyo_a) < 2 and len(pano.apoyo_b) < 2:
        raise ValueError(f"El paño {pid} ya va de un solo claro (sus vigas no están partidas)")
    t, n = ml.ejes_losa(modelo, losa)
    lado_a = sorted((ml._intervalo(modelo, e, t, n)[:2], e) for e in pano.apoyo_a)
    lado_b = sorted((ml._intervalo(modelo, e, t, n)[:2], e) for e in pano.apoyo_b)
    if len(lado_a) != len(lado_b) or any(abs(x[0][0] - y[0][0]) > ml.TOL or abs(x[0][1] - y[0][1]) > ml.TOL
                                         for x, y in zip(lado_a, lado_b)):
        raise ValueError("Las vigas de los dos lados no están partidas en los mismos puntos: divídelas primero "
                         "(Editar → Dividir barras)")
    era_referencia = losa.referencia == pid
    del losa.panos[pid]
    nuevos = []
    for (_ua, ea), (_ub, eb) in zip(lado_a, lado_b):
        nuevos.append(modelo.agregar_pano(lid, ea, eb, pano.muerta, pano.viva))
    if era_referencia:
        losa.referencia = nuevos[0]
    ml.actualizar_seccion(modelo, losa)
    return nuevos


def unir_panos(modelo, p1, p2):
    """Une dos paños vecinos de la misma losa (comparten un lado: sus vigas siguen en línea) con las mismas
    cargas en uno solo. Devuelve el paño nuevo."""
    from modelo import losas as ml
    lid = modelo.losa_de_pano(p1)
    if lid is None or modelo.losa_de_pano(p2) != lid:
        raise ValueError("Los dos paños deben ser de la misma losa")
    losa = modelo.losas[lid]
    a, b = losa.panos[p1], losa.panos[p2]
    if (a.muerta, a.viva) != (b.muerta, b.viva):
        raise ValueError(f"Los paños {p1} y {p2} tienen otras cargas: iguálalas primero (Asignar → Paños)")
    t, n = ml.ejes_losa(modelo, losa)
    ga, gb = ml.geometria_pano(modelo, a, (t, n)), ml.geometria_pano(modelo, b, (t, n))
    if abs(ga.va - gb.va) > ml.TOL or abs(ga.vb - gb.vb) > ml.TOL:
        raise ValueError(f"Los paños {p1} y {p2} no están entre las mismas líneas de vigas")
    if not (abs(ga.u1 - gb.u0) < ml.TOL or abs(gb.u1 - ga.u0) < ml.TOL):
        raise ValueError(f"Los paños {p1} y {p2} no son vecinos (no comparten un lado)")
    primero, segundo = (ga, gb) if ga.u0 < gb.u0 else (gb, ga)
    nuevo = ml.Pano(primero.apoyo_a + segundo.apoyo_a, primero.apoyo_b + segundo.apoyo_b, a.muerta, a.viva)
    referencia = losa.referencia in (p1, p2)
    del losa.panos[p1]
    del losa.panos[p2]
    pid = modelo._nuevo_id("pano")
    losa.panos[pid] = nuevo
    if referencia or losa.referencia is None:
        losa.referencia = pid
    ml.geometria_pano(modelo, nuevo, (t, n))
    revisar_losas(modelo)
    ml.actualizar_seccion(modelo, losa)
    return pid

