"""Guardar y abrir modelos en archivos .json (texto que se puede leer en cualquier editor).

- Los números están en unidades internas (kN y m), sin importar las unidades de pantalla.
- Se guardan los contadores de IDs ("siguiente_id"): así, al reabrir, un nodo nuevo nunca recibe
  el ID de uno que se borró antes (los IDs no se reutilizan).
- "vista" guarda datos de la interfaz que conviene recordar con el modelo. Este módulo no los
  interpreta: solo los guarda y los devuelve.
- Versión 2: guarda también los casos de carga y las cargas. Los archivos de la versión 1 se abren
  igual: la "carga" de cada nodo pasa a una carga nodal del caso Muerta, y los materiales de
  concreto reciben el peso unitario del concreto reforzado (para el peso propio).
- Versión 3: guarda también las combinaciones, con un factor por caso.
- Versión 4: el peso propio va en su propio caso ("Peso propio", automático) y las combinaciones
  propias llevan un factor por TIPO de caso ({"D": 1.2, "L": 1.6}); se guardan los datos del sismo
  ("sismo": SDS, ρ y si el pórtico es especial) de las combinaciones predeterminadas, que no se guardan (salen de
  modelo/combinaciones.py).
  Los archivos de las versiones 1 a 3 se abren igual:
  - el caso que llevaba el peso propio junto con cargas a mano (la "Muerta" de antes) se separa en
    "Peso propio" y el caso original sin peso propio (ver _separar_peso_propio). La carga muerta
    total no cambia;
  - las combinaciones de la versión 3 pasan de factores por caso a factores por tipo.
- Versión 5: las secciones de concreto pueden ser T ("forma": "T", con "bf" y "hf" del ala). Se lee
  igual que la 4 (los campos nuevos tienen valor por defecto).
- Versión 6: la T lleva también barras arriba ("barra_sup", "n_sup"), recubrimiento libre y estribo
  ("estribo", "s_estribo"). Una T de la versión 5 (solo con d desde abajo) abre sin acero arriba,
  sin estribos y con el recubrimiento que sale de su d: rec = d − db/2.
- Versión 7: las losas de viguetas ("losas": sus paños, con las barras de sus dos apoyos y sus cargas
  de área; la sección de la vigueta; n en el paño de referencia; ξ; si sostiene elementos frágiles; y
  los casos de viva del usuario por franja) y el caso automático "Viva de losas" ("viva_losas" en el
  caso). Contadores nuevos: "losa" y "pano". Los archivos anteriores abren sin losas.
- Versión 8 (noviembre de 2026):
  - cargas en barra "trapezoidal" (lineal de "valor" en "a" a "valor2" en "b");
  - el caso fijo "Carga viva" (L, con "viva_losas"), que recibe la viva de las losas y también cargas
    a mano. Los archivos anteriores pasan su "Viva de losas" a "Carga viva" o, si no la tenían, la
    crean con un ID nuevo;
  - el acero de refuerzo como material (con "fy" y "norma") y, en cada sección de concreto, el acero
    de sus barras ("acero"), el de sus estribos ("acero_estribo") y fyt. Los archivos anteriores crean
    un acero por cada fy distinto que tengan sus secciones.
- Versión 9 (noviembre de 2026): los ejes y niveles del modelo ("ejes": {"x": [[nombre, x]…], "y": […],
  "niveles": [[nombre, z]…]}, modelo/ejes.py). Los archivos anteriores los deducen de los nodos
  (ejes.desde_nodos): los ejes pasan por las columnas y los niveles por las cotas de los nodos.
- Versión 10 (diciembre de 2026): los niveles similares (un tercer dato en cada nivel, el nombre de su
  maestro: [nombre, z, "Nivel 1"]) y las liberaciones de las barras ("liberaciones": 12 booleanos, N, Vy,
  Vz, T, My y Mz en i y en j; solo si alguna está liberada). Los anteriores abren con todos los niveles
  maestros y las barras sin liberar.
- Versión 11 (diciembre de 2026): las secciones de viga ("forma": "viga", con "ramas" de sus estribos y
  "n_corridas", las barras de arriba corridas) y, en "vigas", si sostienen elementos que se dañan
  ("fragiles": el límite de deflexión ℓn/480 o ℓn/240). Los anteriores abren sin vigas y con ℓn/480.
- Versión 12 (diciembre de 2026): los estribos de las vigas en zonas ("s_centro", la separación en el
  centro, y "zona_extremo", el largo de la zona de extremos desde cada cara; 0 = uniforme y 2h). Las
  vigas de los anteriores abren con estribos uniformes.
- Versión 13 (diciembre de 2026): en "sismo", los datos de la deriva: "r", "cd", "importancia" (Ie) y
  "coef_deriva" (Δa/hsx de la Tabla 12.12-1). Los anteriores abren con R 8, Cd 5.5, Ie 1.0 y 0.020.
- Versión 14 (diciembre de 2026): el acero por partes de las vigas. "n_sup" pasa a ser las barras de arriba
  **corridas** y aparte van los bastones ("bastones_i", "bastones_j", "largo_i", "largo_j", "bastones_inf" y
  "largo_inf"); ya no hay "n_corridas". Una viga anterior con n_sup = N y n_corridas = k < N abre con
  max(k, 2) corridas y el resto como bastones en los dos apoyos, de largo ℓn/3 (modelo/concreto.migrar_corridas).
  Además, las vigas continuas ("vigas_continuas": {id: [IDs de barra en orden]}, con su contador
  "continua"); los anteriores abren sin ninguna.
- Versión 15 (diciembre de 2026): los estribos de las columnas rectangulares (con los campos que ya tenían
  las vigas: "estribo", "s_estribo" en la zona confinada lo, "s_centro" afuera, "zona_extremo" = lo y
  "ramas", paralelas a h, más "ramas_b", paralelas a b). Los anteriores abren con sus columnas sin estribos
  y ramas_b = 2.
- E y G de los materiales de concreto (los que tienen f'c) se recalculan al abrir con f'c y γ
  (calculo/concreto.modulos): el E guardado no se usa. Así, los archivos guardados cuando E era
  57 000·√f'c pasan a la Ec. 19.2.2.1.a como los nuevos (decisión del usuario, noviembre de 2026).
- Acero estructural: entre noviembre de 2026 y su retiro, los archivos podían traer secciones de acero
  ("acero": tubo o perfil I) y materiales de acero ("familia": "acero"). El programa ya es solo de
  concreto (el acero quedó en la copia "utp"): esos datos se descartan al abrir y la sección y el
  material quedan en la familia "Otros", con su A, Iy, Iz, J, E, G y γ. El análisis da lo mismo.
"""
import json
from dataclasses import asdict
from pathlib import Path

from calculo.concreto import GAMMA_CONCRETO, modulos
from calculo.diseno.viga import diametro_barra
from modelo.ejes import Ejes, desde_nodos
from modelo.estructura import (NOMBRE_CARGA_VIVA, NOMBRE_MUERTA_ADICIONAL, NOMBRE_PESO_PROPIO, CargaBarra,
                               CargaNodal, Caso, Combinacion, Concreto, Elemento, Material, Modelo, Nodo, Seccion)

VERSION_FORMATO = 15
VERSIONES_LEIDAS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15)
CONTADORES = {"nodo", "elem", "mat", "sec", "caso", "carga", "combo", "losa", "pano", "continua"}
UNIDADES_INTERNAS = {"fuerza": "kN", "longitud": "m"}


def a_diccionario(modelo, vista=None):
    """El modelo como diccionario listo para JSON (las claves de los IDs pasan a texto)."""
    return {
        "programa": "Análisis estructural 3D",
        "version_formato": VERSION_FORMATO,
        "unidades": dict(UNIDADES_INTERNAS),
        "nodos": {str(i): asdict(n) for i, n in modelo.nodos.items()},
        "materiales": {str(i): asdict(m) for i, m in modelo.materiales.items()},
        "secciones": {str(i): asdict(s) for i, s in modelo.secciones.items()},
        "elementos": {str(i): {k: v for k, v in asdict(e).items() if k != "liberaciones" or (v and any(v))}
                      for i, e in modelo.elementos.items()},
        "casos": {str(i): asdict(c) for i, c in modelo.casos.items()},
        "cargas": {str(i): {"clase": "nodal" if isinstance(c, CargaNodal) else "barra", **asdict(c)}
                   for i, c in modelo.cargas.items()},
        "combinaciones": {str(i): {"nombre": co.nombre, "factores": dict(co.factores)}
                          for i, co in modelo.combinaciones.items()},
        "sismo": {"sds": modelo.sds, "rho": modelo.rho, "portico_especial": modelo.portico_especial,
                  "r": modelo.r_sismo, "cd": modelo.cd, "importancia": modelo.importancia,
                  "coef_deriva": modelo.coef_deriva},
        "vigas": {"fragiles": modelo.vigas_fragiles},
        "losas": {str(i): {**{k: v for k, v in asdict(losa).items() if k != "panos"},
                           "panos": {str(p): asdict(pano) for p, pano in losa.panos.items()}}
                  for i, losa in modelo.losas.items()},
        "vigas_continuas": {str(i): list(barras) for i, barras in modelo.vigas_continuas.items()},
        "ejes": modelo.ejes.a_lista(),
        "siguiente_id": dict(modelo._sig_id),
        "vista": dict(vista or {}),
    }


def guardar(modelo, ruta, vista=None):
    """Escribe el modelo en ruta. Primero en un archivo temporal: si algo falla a mitad de camino,
    el archivo anterior queda intacto."""
    ruta = Path(ruta)
    texto = json.dumps(a_diccionario(modelo, vista), indent=2, ensure_ascii=False)
    temporal = ruta.with_name(ruta.name + ".tmp")
    temporal.write_text(texto, encoding="utf-8")
    temporal.replace(ruta)


def _seccion(d):
    """Seccion desde su diccionario. "concreto" y "material" pueden faltar (archivos anteriores).
    Los archivos guardados en noviembre de 2026 traen "confinamiento" (aros o espiral) en el
    concreto: ya no existe (la circular va siempre con aros) y se descarta."""
    d = dict(d)
    concreto = d.pop("concreto", None)
    if concreto:
        from modelo.concreto import migrar_corridas
        concreto = migrar_corridas({k: v for k, v in concreto.items() if k != "confinamiento"})
    d.pop("acero", None)                         # sección de acero de archivos viejos: queda como "Otros"
    concreto = Concreto(**concreto) if concreto else None
    if concreto is not None and concreto.forma == "T" and concreto.recubrimiento <= 0:
        concreto.recubrimiento = concreto.d - diametro_barra(concreto.barra) / 2     # T de la versión 5
    return Seccion(**d, concreto=concreto)


def _material(d):
    """Material desde su diccionario. Los de concreto viejos (sin "gamma") reciben el del concreto, y
    todos los de concreto recalculan E y G con su f'c y su γ (el E guardado no se usa)."""
    d = dict(d)
    d.pop("familia", None)                       # material de acero de archivos viejos: queda como "Otros"
    if "gamma" not in d:
        d["gamma"] = GAMMA_CONCRETO if d.get("fc") is not None else 0.0
    if d.get("fc") is not None:
        d["e"], d["g"] = modulos(d["fc"], d["gamma"])
    return Material(**d)


def _losa(d):
    """Losa desde su diccionario (versión 7)."""
    from modelo.losas import Losa, Pano
    d = dict(d)
    panos = {int(p): Pano([int(e) for e in x["apoyo_a"]], [int(e) for e in x["apoyo_b"]], float(x["muerta"]),
                          float(x["viva"])) for p, x in d.pop("panos").items()}
    patrones = {str(f): [[str(n), [int(c) for c in claros]] for n, claros in lista]
                for f, lista in d.pop("patrones", {}).items()}
    referencia = d.pop("referencia", None)
    return Losa(**d, panos=panos, patrones=patrones, referencia=int(referencia) if referencia is not None else None)


def _carga(d):
    d = dict(d)
    clase = d.pop("clase")
    return CargaNodal(**d) if clase == "nodal" else CargaBarra(**d)


def _separar_peso_propio(m):
    """Versiones 2 y 3: el peso propio iba dentro de un caso que también tenía cargas a mano (la
    "Muerta" de antes). Se separa en dos:
    - nace el caso "Peso propio", con el mismo factor y un ID nuevo, que queda primero;
    - el caso original conserva su ID y sus cargas, ya sin peso propio. Si se llamaba "Muerta",
      pasa a llamarse "Carga muerta adicional".
    Los dos son del mismo tipo, así que la carga muerta total (su suma) no cambia."""
    nuevos = {}
    for caso in list(m.casos.values()):
        if not caso.peso_propio:
            continue
        nombre = NOMBRE_PESO_PROPIO if not nuevos else f"{NOMBRE_PESO_PROPIO} ({caso.nombre})"
        nuevos[m._nuevo_id("caso")] = Caso(nombre, caso.tipo, caso.peso_propio)
        caso.peso_propio = 0.0
        if caso.nombre == "Muerta":
            caso.nombre = NOMBRE_MUERTA_ADICIONAL
    m.casos = {**nuevos, **m.casos}


def _carga_viva_v7(m):
    """Hasta la versión 7, la viva de las losas iba a un caso automático "Viva de losas" que solo existía
    con losas. Desde la 8 hay un caso fijo "Carga viva" que la recibe (y acepta cargas a mano): el de las
    losas pasa a llamarse así y, si no había, se crea con un ID nuevo (los IDs no se reutilizan)."""
    cid = m.caso_viva()
    if cid is not None:
        if m.casos[cid].nombre == "Viva de losas":
            m.casos[cid].nombre = NOMBRE_CARGA_VIVA
        return
    m._sig_id["caso"] = max(m._sig_id.get("caso", 1), max(m.casos, default=0) + 1)
    m.asegurar_carga_viva()


def _aceros_v7(m):
    """Hasta la versión 7, cada sección de concreto guardaba solo su fy. Desde la 8 el acero de refuerzo
    es un material: se crea uno por cada fy distinto (Grado 60 si es 60 ksi) y cada sección lo usa en
    sus barras y en sus estribos (fyt = fy, como se calculaba antes). El acero por defecto (Grado 60)
    queda siempre, aunque no haya secciones."""
    from modelo import concreto as cc
    m._sig_id["mat"] = max(m._sig_id.get("mat", 1), max(m.materiales, default=0) + 1)
    for sec in m.secciones.values():
        c = sec.concreto
        if c is None:
            continue
        c.acero = cc.acero_para(m, c.fy)
        c.acero_estribo, c.fyt = c.acero, c.fy
    cc.acero_por_defecto(m)


def _combinacion_v3(m, d):
    """Versión 3: los factores iban por caso ({ID de caso: factor}). Pasan a ir por tipo. Si dos
    casos del mismo tipo tenían factores distintos no se puede representar: queda el del primero y
    el nombre lo avisa, para que se revise."""
    factores, conflicto = {}, False
    for cid, f in d["factores"].items():
        tipo, f = m.casos[int(cid)].tipo, float(f)
        conflicto = conflicto or factores.get(tipo, f) != f
        factores.setdefault(tipo, f)
    return Combinacion(d["nombre"] + (" (revisar factores)" if conflicto else ""), factores)


def desde_diccionario(datos):
    """Arma el modelo desde el diccionario leído. Devuelve (modelo, vista)."""
    if not isinstance(datos, dict):
        raise ValueError("El archivo no contiene un modelo")
    version = datos.get("version_formato")
    if version not in VERSIONES_LEIDAS:
        raise ValueError(f"Versión de formato {version!r} no reconocida "
                         f"(se esperaba una de {VERSIONES_LEIDAS})")
    if datos.get("unidades") != UNIDADES_INTERNAS:
        raise ValueError(f"Las unidades del archivo {datos.get('unidades')!r} no son las internas "
                         f"{UNIDADES_INTERNAS}")
    m = Modelo()
    try:
        cargas_viejas = {}                     # versión 1: la carga estaba dentro de cada nodo
        m.nodos = {}
        for i, d in datos["nodos"].items():
            d = dict(d)
            carga = d.pop("carga", None)
            if carga and any(carga):
                cargas_viejas[int(i)] = [float(c) for c in carga]
            m.nodos[int(i)] = Nodo(**d)
        m.materiales = {int(i): _material(d) for i, d in datos["materiales"].items()}
        m.secciones = {int(i): _seccion(d) for i, d in datos["secciones"].items()}
        m.elementos = {int(i): Elemento(**d) for i, d in datos["elementos"].items()}
        m._sig_id = {tipo: int(v) for tipo, v in datos["siguiente_id"].items()}
        if version >= 2:
            m.casos = {int(i): Caso(**d) for i, d in datos["casos"].items()}
            m.cargas = {int(i): _carga(d) for i, d in datos["cargas"].items()}
        else:
            m._sig_id.setdefault("caso", max(m.casos) + 1)
            m._sig_id.setdefault("carga", 1)
            for nid, fuerzas in cargas_viejas.items():
                m.agregar_carga_nodal(nid, fuerzas)
        if version >= 4:
            m.combinaciones = {int(i): Combinacion(d["nombre"], {str(t): float(f) for t, f in d["factores"].items()})
                               for i, d in datos["combinaciones"].items()}
            s = datos["sismo"]
            m.poner_sismo(s["sds"], s["rho"], s.get("portico_especial", True), r=s.get("r"), cd=s.get("cd"),
                          importancia=s.get("importancia"), coef_deriva=s.get("coef_deriva"))
            m.vigas_fragiles = bool(datos.get("vigas", {}).get("fragiles", True))
        elif version == 3:
            m.combinaciones = {int(i): _combinacion_v3(m, d) for i, d in datos["combinaciones"].items()}
        else:
            m._sig_id.setdefault("combo", 1)
        if version in (2, 3):
            _separar_peso_propio(m)
        m._sig_id.setdefault("losa", 1)
        m._sig_id.setdefault("pano", 1)
        m._sig_id.setdefault("continua", 1)
        m.vigas_continuas = {int(i): [int(e) for e in barras] for i, barras in datos.get("vigas_continuas", {}).items()}
        if version >= 7:
            m.losas = {int(i): _losa(d) for i, d in datos.get("losas", {}).items()}
        if version < 8:
            _carga_viva_v7(m)
            _aceros_v7(m)
        m.ejes = Ejes.de_lista(datos["ejes"]) if version >= 9 else desde_nodos(m)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise ValueError(f"El archivo no tiene el formato esperado: {e!r}") from e
    _revisar(m)
    return m, datos.get("vista") or {}


def _revisar(m):
    """Que cada barra apunte a cosas que existen y que los contadores no repitan IDs."""
    problemas = []
    for eid, el in m.elementos.items():
        for nid in (el.ni, el.nj):
            if nid not in m.nodos:
                problemas.append(f"la barra {eid} usa el nodo {nid}, que no existe")
        if el.material is not None and el.material not in m.materiales:
            problemas.append(f"la barra {eid} usa el material {el.material}, que no existe")
        if el.seccion is not None and el.seccion not in m.secciones:
            problemas.append(f"la barra {eid} usa la sección {el.seccion}, que no existe")
    for sid, sec in m.secciones.items():
        if sec.material is not None and sec.material not in m.materiales:
            problemas.append(f"la sección {sid} usa el material {sec.material}, que no existe")
        c = sec.concreto
        for acero in ((c.acero, c.acero_estribo) if c is not None else ()):
            if acero is not None and acero not in m.materiales:
                problemas.append(f"la sección {sid} usa el acero {acero}, que no existe")
    if not m.casos:
        problemas.append("no hay casos de carga")
    for cid, c in m.cargas.items():
        if c.caso not in m.casos:
            problemas.append(f"la carga {cid} es del caso {c.caso}, que no existe")
        if isinstance(c, CargaNodal) and c.nodo not in m.nodos:
            problemas.append(f"la carga {cid} está en el nodo {c.nodo}, que no existe")
        if isinstance(c, CargaBarra) and c.barra not in m.elementos:
            problemas.append(f"la carga {cid} está en la barra {c.barra}, que no existe")
    for coid, co in m.combinaciones.items():
        if not co.factores or not all(isinstance(t, str) for t in co.factores):
            problemas.append(f"la combinación {coid} no tiene factores por tipo de caso")
    panos = {}
    for lid, losa in m.losas.items():
        if losa.seccion not in m.secciones:
            problemas.append(f"la losa {lid} usa la sección {losa.seccion}, que no existe")
        for pid, pano in losa.panos.items():
            panos[pid] = pano
            for eid in pano.apoyo_a + pano.apoyo_b:
                if eid not in m.elementos:
                    problemas.append(f"el paño {pid} se apoya en la barra {eid}, que no existe")
    for gid, barras in m.vigas_continuas.items():
        for eid in barras:
            if eid not in m.elementos:
                problemas.append(f"la viga continua {gid} usa la barra {eid}, que no existe")
    if m.caso_viva() is None:
        problemas.append("falta el caso fijo Carga viva")
    try:
        m.ejes.validar()
    except ValueError as e:
        problemas.append(f"ejes y niveles: {e}")
    if set(m._sig_id) != CONTADORES:
        problemas.append(f"faltan contadores de IDs: {sorted(m._sig_id)}")
    else:
        for tipo, ids in (("nodo", m.nodos), ("elem", m.elementos), ("mat", m.materiales),
                          ("sec", m.secciones), ("caso", m.casos), ("carga", m.cargas),
                          ("combo", m.combinaciones), ("losa", m.losas), ("pano", panos),
                          ("continua", m.vigas_continuas)):
            if ids and m._sig_id[tipo] <= max(ids):
                problemas.append(f"el contador de '{tipo}' ({m._sig_id[tipo]}) no es mayor que "
                                 f"el ID {max(ids)}: se repetirían IDs")
    if problemas:
        raise ValueError("El archivo tiene datos inconsistentes:\n- " + "\n- ".join(problemas))


def abrir(ruta):
    """Lee un modelo de ruta. Devuelve (modelo, vista). Si el archivo no sirve, ValueError."""
    ruta = Path(ruta)
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"{ruta.name} no es un JSON válido: {e}") from e
    return desde_diccionario(datos)
