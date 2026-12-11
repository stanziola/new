"""Materiales y secciones de concreto en el modelo: nombres, familias y operaciones.

Las fórmulas (Ec, G, A, I y J) están en calculo/concreto.py (sagrado); aquí solo se usan. Este
módulo arma, busca y cambia materiales y secciones del modelo.
Todo en unidades internas: m y kN/m².

Acero de refuerzo (noviembre de 2026, pedido del usuario): es un material más, con fy y su norma
(ASTM A615 o A706, ACI 318-19 §20.2.1.3) y Es = 29 000 ksi fijo (§20.2.2.2, PDF p. 376). No se asigna
a barras: cada sección de concreto dice qué acero llevan sus barras (Concreto.acero, que da su fy) y
sus estribos (Concreto.acero_estribo, que da su fyt). Cambiar el fy de un acero cambia todas las
secciones que lo usan. El modelo trae "Acero Grado 60" (60 ksi, A615) por defecto: lo crea
acero_por_defecto al hacer Nuevo y al crear la primera sección de concreto, y el archivo al abrir uno
viejo. Las funciones que reciben fy (sin acero) toman el acero del modelo con ese fy, o lo crean.
"""
import math

from calculo.concreto import (GAMMA_CONCRETO, POISSON, PSI, modulos, propiedades_rectangulo,   # noqa: F401
                              propiedades_T)
from calculo.diseno.viga import ES, SEPARACION_LIBRE, area_barra, barras_por_capa, diametro_barra, peraltes
from modelo.estructura import FY_DEFECTO, Concreto

TOL = 1e-9
KSI = 1000 * PSI                     # kN/m² por ksi
GRADOS_ACERO = (40, 60, 80, 100)     # ksi: los grados de ASTM A615 y A706 (A706 solo 60 y 80)
NORMAS_ACERO = ("A615", "A706")
POISSON_ACERO = 0.3


# ---------------------------------------------------------------- Acero de refuerzo
def es_acero(mat):
    """True si el material es acero de refuerzo (tiene fy)."""
    return mat is not None and getattr(mat, "fy", None) is not None


def grado_de(fy):
    """El grado (40, 60, 80 o 100, en ksi) si fy es el de uno de ellos; si no, None."""
    return next((g for g in GRADOS_ACERO if abs(fy - g * KSI) < 1e-6 * g * KSI), None)


def nombre_acero(fy):
    """Nombre automático de un acero de refuerzo: "Acero Grado 60" si fy es el de un grado; si no,
    "Acero fy 300 MPa" (en MPa, como los demás nombres guardados)."""
    grado = grado_de(fy)
    return f"Acero Grado {grado}" if grado else f"Acero fy {round(fy / 1000):g} MPa"


def crear_acero(modelo, nombre, fy, norma="A615"):
    """Crea un acero de refuerzo (fy en kN/m²; Es = 29 000 ksi, §20.2.2.2) y devuelve su ID."""
    _positivos(fy=fy)
    if norma not in NORMAS_ACERO:
        raise ValueError(f"La norma del acero debe ser una de {', '.join(NORMAS_ACERO)}")
    return modelo.agregar_material(nombre.strip() or nombre_acero(fy), ES, ES / (2 * (1 + POISSON_ACERO)),
                                   fy=fy, norma=norma)


def buscar_acero(modelo, fy, norma=None):
    """ID del primer acero de refuerzo del modelo con ese fy (y esa norma, si se da), o None."""
    for mid, mat in modelo.materiales.items():
        if es_acero(mat) and abs(mat.fy - fy) < 1e-6 * fy and (norma is None or mat.norma == norma):
            return mid
    return None


def acero_para(modelo, fy, norma=None):
    """ID del acero de refuerzo con ese fy: el que ya está en el modelo o uno nuevo."""
    mid = buscar_acero(modelo, fy, norma)
    return mid if mid is not None else crear_acero(modelo, "", fy, norma or "A615")


def acero_por_defecto(modelo):
    """El acero que el modelo trae por defecto, Grado 60 (60 ksi, A615): el que ya está o uno nuevo."""
    return acero_para(modelo, FY_DEFECTO)


def _acero(modelo, acero, fy):
    """(ID del acero, su fy): el acero dado o, sin él, el del modelo con ese fy (o uno nuevo)."""
    if acero is None:
        acero = acero_para(modelo, fy)
    mat = modelo.materiales.get(acero)
    if not es_acero(mat):
        raise ValueError("Elige un acero de refuerzo para las barras")
    return acero, mat.fy


def _mismo_acero(c, acero):
    """True si la sección usa ese acero (o si alguno de los dos no lo dice: secciones de antes)."""
    return acero is None or c.acero is None or c.acero == acero


def _cm(x):
    """Medida en cm, sin decimales de más: 0.2 -> "20", 0.255 -> "25.5"."""
    return f"{round(x * 100, 1):g}"


def texto_estribos_columna(estribo=0, s_estribo=0.0, s_centro=0.0, zona_extremo=0.0, ramas=2, ramas_b=2,
                           medida=None, **_otros):
    """Los estribos de una columna rectangular en su nombre, con las medidas escritas por medida(x) (en cm si
    no se da): " E#4@10/15 lo 90 4x4 ramas" (s en la zona confinada / afuera; lo solo si no es el mínimo
    automático; ramas paralelas a h x paralelas a b, si no son 2 y 2). "" sin estribos."""
    if not estribo:
        return ""
    s = medida or _cm
    texto = f" E#{estribo}@{s(s_estribo)}"
    if s_centro and abs(s_centro - s_estribo) > TOL:
        texto += f"/{s(s_centro)}"
    if zona_extremo:
        texto += f" lo {s(zona_extremo)}"
    if (ramas, ramas_b) != (2, 2):
        texto += f" {ramas}x{ramas_b} ramas"
    return texto


def nombre_seccion(b, h, nx, ny, barra, fy=FY_DEFECTO, **estribos):
    """Nombre automático, siempre en cm y MPa: "Concreto 20x20 Nx5 Ny6 #6", con sus estribos si los tiene
    ("… #8 E#4@10/15 4x4 ramas", texto_estribos_columna). Si el acero no es el de Grado 60, se agrega su fy:
    "Concreto 20x20 Nx5 Ny6 #6 fy 276 MPa"."""
    nombre = f"Concreto {_cm(b)}x{_cm(h)} Nx{nx} Ny{ny} #{barra}" + texto_estribos_columna(**estribos)
    return nombre if abs(fy - FY_DEFECTO) < 1e-6 * FY_DEFECTO else f"{nombre} fy {round(fy / 1000):g} MPa"


def nombre_material(fc):
    """Nombre propuesto para un concreto: "Concreto f'c 28 MPa"."""
    return f"Concreto f'c {round(fc / 1000, 1):g} MPa"


CAMPOS_ESTRIBOS_COLUMNA = ("estribo", "s_estribo", "s_centro", "zona_extremo", "ramas", "ramas_b")


def estribos_columna(c):
    """{campo: valor} de los estribos de una columna rectangular (los de CAMPOS_ESTRIBOS_COLUMNA y
    acero_estribo), como los recibe crear_seccion; vacío sin estribos."""
    if c is None or c.forma != "rectangular" or not c.estribo:
        return {}
    return {**{k: getattr(c, k) for k in CAMPOS_ESTRIBOS_COLUMNA}, "acero_estribo": c.acero_estribo}


def recubrimiento_columna(c):
    """El recubrimiento libre (m) de una columna rectangular con estribos: d − db/2 − d_estribo."""
    return c.d - diametro_barra(c.barra) / 2 - _d_estribo(c.estribo)


def _estribos_de_columna(modelo, estribos, b, h, d, barra, nx, ny, acero, fy, crear=True):
    """Los campos del Concreto para los estribos de una columna rectangular, normalizados y validados:
    estribo, s_estribo, s_centro, zona_extremo, ramas, ramas_b, acero_estribo y fyt. Sin estribos (None o
    estribo 0): estribo 0, ramas 2 × 2 y el acero de las barras. s_centro igual a s_estribo se guarda como 0
    (la misma); afuera no puede ser más denso que en lo. Las ramas van sobre barras de su cara: las paralelas
    a h (ramas) sobre las nx de las caras de arriba y abajo; las paralelas a b (ramas_b), sobre las ny filas.
    crear=False (para buscar) no crea un acero que falte."""
    estribos = dict(estribos or {})
    numero = int(estribos.get("estribo", 0) or 0)
    if not numero:
        return dict(estribo=0, s_estribo=0.0, s_centro=0.0, zona_extremo=0.0, ramas=2, ramas_b=2,
                    acero_estribo=acero, fyt=fy)
    s_lo = float(estribos.get("s_estribo", 0.0))
    s_fuera = float(estribos.get("s_centro", 0.0) or 0.0)
    lo = float(estribos.get("zona_extremo", 0.0) or 0.0)
    ramas, ramas_b = int(estribos.get("ramas", 2)), int(estribos.get("ramas_b", 2))
    if s_lo <= 0:
        raise ValueError("La separación de los estribos en la zona confinada debe ser positiva")
    if s_fuera < 0 or lo < 0:
        raise ValueError("La separación fuera de lo y el largo lo no pueden ser negativos")
    if s_fuera and s_fuera < s_lo - TOL:
        raise ValueError("Fuera de la zona confinada los estribos no pueden ir más juntos que en ella")
    if abs(s_fuera - s_lo) < TOL:
        s_fuera = 0.0
    if not 2 <= ramas <= max(2, nx) or not 2 <= ramas_b <= max(2, ny):
        raise ValueError(f"Las ramas van sobre barras de su cara: entre 2 y {max(2, nx)} paralelas a h y entre 2 "
                         f"y {max(2, ny)} paralelas a b")
    if d - diametro_barra(barra) / 2 - _d_estribo(numero) <= 0:
        raise ValueError("El estribo no cabe: d − db/2 − d del estribo (el recubrimiento libre) debe ser positivo")
    acero_estribo = estribos.get("acero_estribo")
    if acero_estribo is None:
        acero_estribo = acero
    mat = modelo.materiales.get(acero_estribo)
    if not es_acero(mat):
        if crear:
            raise ValueError("Elige un acero de refuerzo para los estribos")
        fyt = fy
    else:
        fyt = mat.fy
    return dict(estribo=numero, s_estribo=s_lo, s_centro=s_fuera, zona_extremo=lo, ramas=ramas, ramas_b=ramas_b,
                acero_estribo=acero_estribo, fyt=fyt)


def _igual(c, b, h, d, barra, nx, ny, fy, acero=None, estribos=None):
    if not (c is not None and c.forma == "rectangular" and c.barra == barra and c.nx == nx and c.ny == ny
            and all(abs(x - y) < TOL for x, y in ((c.b, b), (c.h, h), (c.d, d)))
            and abs(c.fy - fy) < 1e-6 * fy and _mismo_acero(c, acero)):
        return False
    e = estribos or {"estribo": 0}
    if c.estribo != e["estribo"]:
        return False
    if not c.estribo:
        return True
    return (c.ramas == e["ramas"] and c.ramas_b == e["ramas_b"]
            and all(abs(getattr(c, k) - e[k]) < TOL for k in ("s_estribo", "s_centro", "zona_extremo"))
            and (e["acero_estribo"] is None or c.acero_estribo is None or c.acero_estribo == e["acero_estribo"]))


def buscar_seccion(modelo, material, b, h, d, barra, nx, ny, fy=FY_DEFECTO, acero=None, estribos=None):
    """ID de una sección rectangular con exactamente esos datos, ese material, ese acero (sin acero:
    el del modelo con ese fy) y esos estribos (estribos_columna; None: sin estribos), o None. No crea nada."""
    if acero is not None and es_acero(modelo.materiales.get(acero)):
        fy = modelo.materiales[acero].fy
    else:
        acero = buscar_acero(modelo, fy)
    try:
        buscados = _estribos_de_columna(modelo, estribos, b, h, d, barra, nx, ny, acero, fy, crear=False)
    except ValueError:
        return None
    for sid, sec in modelo.secciones.items():
        if sec.material == material and _igual(sec.concreto, b, h, d, barra, nx, ny, fy, acero, buscados):
            return sid
    return None


def _concreto_rectangular(modelo, material, b, h, d, barra, nx, ny, fy, acero, estribos):
    """(Concreto validado, material) de una sección rectangular."""
    mat = modelo.materiales.get(material)
    if mat is None or mat.fc is None:
        raise ValueError("Elige un material de concreto")
    if not 0 < d < min(b, h) / 2:
        raise ValueError("d debe ser positivo y menor que la mitad de b y de h")
    _positivos(fy=fy)
    acero, fy = _acero(modelo, acero, fy)
    datos = _estribos_de_columna(modelo, estribos, b, h, d, barra, nx, ny, acero, fy)
    return Concreto(forma="rectangular", fc=mat.fc, d=d, barra=barra, b=b, h=h, nx=nx, ny=ny, fy=fy,
                    acero=acero, **datos)


def _nombre_rectangular(c):
    return nombre_seccion(c.b, c.h, c.nx, c.ny, c.barra, c.fy,
                          **{k: getattr(c, k) for k in CAMPOS_ESTRIBOS_COLUMNA})


def crear_seccion(modelo, material, b, h, d, barra, nx, ny, fy=FY_DEFECTO, acero=None, estribos=None):
    """Crea la sección rectangular de concreto (con nombre y propiedades) y devuelve su ID. acero: el ID
    del acero de sus barras (sin él, el del modelo con ese fy, que se crea si falta). estribos: los de una
    columna ({estribo, s_estribo, s_centro, zona_extremo, ramas, ramas_b, acero_estribo}; None: sin estribos)."""
    concreto = _concreto_rectangular(modelo, material, b, h, d, barra, nx, ny, fy, acero, estribos)
    a, iy, iz, j = propiedades_rectangulo(b, h)
    return modelo.agregar_seccion(_nombre_rectangular(concreto), a, iy, iz, j, concreto, material)


def buscar_o_crear_seccion(modelo, material, b, h, d, barra, nx, ny, fy=FY_DEFECTO, acero=None, estribos=None):
    """La sección con esos datos: la que ya existe o una nueva. Devuelve (ID, True si es nueva)."""
    sid = buscar_seccion(modelo, material, b, h, d, barra, nx, ny, fy, acero, estribos)
    if sid is not None:
        return sid, False
    return crear_seccion(modelo, material, b, h, d, barra, nx, ny, fy, acero, estribos), True


# ---------------------------------------------------------------- Sección T (vigas y viguetas)
# Se guarda en un Concreto con forma "T": b es el ancho del alma (bw), h la altura total, bf y hf el
# ala, nx barras #barra abajo y n_sup barras #barra_sup arriba (en el ancho del alma), con su
# recubrimiento libre y su estribo (#estribo a s_estribo; 0 = sin estribos). d, del borde inferior
# al centro de las barras de abajo, sale del recubrimiento: d = rec + d_estribo + db/2 (como en el
# SMath del usuario). Los datos extra van por nombre (refuerzo_T): barra_sup, n_sup, rec, estribo y
# s_estribo.
def nombre_seccion_T(bw, h, bf, hf, n, barra, fy=FY_DEFECTO, barra_sup=0, n_sup=0, estribo=0, s_estribo=0.0):
    """Nombre automático, siempre en cm y MPa: "Concreto T 15x45 bf50 hf10 1#6", y con acero arriba y
    estribos, "Concreto T 15x45 bf50 hf10 1#6 sup 2#5 E#3@20"."""
    nombre = f"Concreto T {_cm(bw)}x{_cm(h)} bf{_cm(bf)} hf{_cm(hf)} {n}#{barra}"
    if n_sup:
        nombre += f" sup {n_sup}#{barra_sup}"
    if estribo:
        nombre += f" E#{estribo}@{_cm(s_estribo)}"
    return nombre if abs(fy - FY_DEFECTO) < 1e-6 * FY_DEFECTO else f"{nombre} fy {round(fy / 1000):g} MPa"


def _d_estribo(estribo):
    return diametro_barra(estribo) if estribo else 0.0


def concreto_T(fc, bw, h, bf, hf, d, barra, n, fy=FY_DEFECTO, barra_sup=0, n_sup=0, rec=None, estribo=0,
               s_estribo=0.0, acero=None, acero_estribo=None, fyt=None):
    """El Concreto de una T (sin validar). Con rec (recubrimiento libre), d se calcula; sin rec (las T
    de antes, que daban d), el recubrimiento sale de d. Sin fyt, el de los estribos es fy."""
    if not estribo:
        estribo, s_estribo = 0, 0.0
    if not n_sup:
        barra_sup, n_sup = 0, 0
    if rec is None:
        rec = d - _d_estribo(estribo) - diametro_barra(barra) / 2
    else:
        d = rec + _d_estribo(estribo) + diametro_barra(barra) / 2
    return Concreto(forma="T", fc=fc, d=d, barra=barra, b=bw, h=h, nx=n, ny=1, fy=fy, bf=bf, hf=hf,
                    barra_sup=barra_sup, n_sup=n_sup, recubrimiento=rec, estribo=estribo, s_estribo=s_estribo,
                    acero=acero, acero_estribo=acero_estribo, fyt=fy if fyt is None else fyt)


def _aceros_T(modelo, fy, acero, acero_estribo):
    """(acero, fy, acero de estribos, fyt) de una T: los dados o, sin ellos, el del modelo con ese fy
    (los estribos, sin el suyo, con el mismo de las barras)."""
    acero, fy = _acero(modelo, acero, fy)
    if acero_estribo is None:
        return acero, fy, acero, fy
    mat = modelo.materiales.get(acero_estribo)
    if not es_acero(mat):
        raise ValueError("Elige un acero de refuerzo para los estribos")
    return acero, fy, acero_estribo, mat.fy


def d_superior(c):
    """De arriba al centro de las barras de arriba de una T (m): rec + d_estribo + db_sup/2."""
    return c.recubrimiento + _d_estribo(c.estribo) + (diametro_barra(c.barra_sup) / 2 if c.n_sup else 0.0)


def peralte_positivo(c):
    """d para el momento positivo (barras de abajo en tracción): h − d desde abajo (en una viga, hasta el
    centroide de sus capas)."""
    return peraltes_viga(c)[1] if c.forma == "viga" else c.h - c.d


def peralte_negativo(c):
    """d para el momento negativo (barras de arriba en tracción): h − (rec + d_estribo + db_sup/2) (en una
    viga, hasta el centroide de sus capas)."""
    return peraltes_viga(c, arriba=True)[1] if c.forma == "viga" else c.h - d_superior(c)


def area_inferior(c):
    """As de las barras de abajo (m²)."""
    return area_barra(c.barra, c.nx)


def area_superior(c):
    """As de las barras de arriba (m²); 0 si no tiene."""
    return area_barra(c.barra_sup, c.n_sup) if c.n_sup else 0.0


def _validar_T(modelo, material, c):
    mat = modelo.materiales.get(material)
    if mat is None or mat.fc is None:
        raise ValueError("Elige un material de concreto")
    propiedades_T(c.b, c.h, c.bf, c.hf)              # revisa las medidas (bf ≥ bw, hf < h)
    if c.recubrimiento <= 0:
        raise ValueError("El recubrimiento debe ser positivo")
    if not 0 < c.d < min(c.b / 2, c.h - c.hf):
        raise ValueError("Las barras de abajo no caben: rec + estribo + db/2 debe ser menor que bw/2 y que "
                         "la altura del alma (h − hf)")
    if c.nx < 1:
        raise ValueError("Pon al menos una barra abajo")
    if c.n_sup and not 0 < d_superior(c) < c.h / 2:
        raise ValueError("Las barras de arriba no caben: rec + estribo + db/2 debe ser menor que h/2")
    if c.estribo and c.s_estribo <= 0:
        raise ValueError("La separación de los estribos debe ser positiva")
    _positivos(fy=c.fy)
    return mat


def _igual_T(c, otra):
    return (c is not None and c.forma == "T" and c.barra == otra.barra and c.nx == otra.nx
            and c.barra_sup == otra.barra_sup and c.n_sup == otra.n_sup and c.estribo == otra.estribo
            and all(abs(x - y) < TOL for x, y in ((c.b, otra.b), (c.h, otra.h), (c.bf, otra.bf), (c.hf, otra.hf),
                                                  (c.d, otra.d), (c.recubrimiento, otra.recubrimiento),
                                                  (c.s_estribo, otra.s_estribo)))
            and abs(c.fy - otra.fy) < 1e-6 * otra.fy and abs(c.fyt - otra.fyt) < 1e-6 * otra.fyt
            and _mismo_acero(c, otra.acero)
            and (otra.acero_estribo is None or c.acero_estribo is None or c.acero_estribo == otra.acero_estribo))


def _nombre_de_T(c):
    return nombre_seccion_T(c.b, c.h, c.bf, c.hf, c.nx, c.barra, c.fy, c.barra_sup, c.n_sup, c.estribo,
                            c.s_estribo)


def nombre_automatico(c):
    """El nombre automático de una sección de concreto (rectangular, T o viga), o None (circular)."""
    if c.forma == "T":
        return _nombre_de_T(c)
    if c.forma == "viga":
        return _nombre_de_viga(c)
    if c.forma == "rectangular":
        return _nombre_rectangular(c)
    return None


def buscar_seccion_T(modelo, material, bw, h, bf, hf, d, barra, n, fy=FY_DEFECTO, acero=None, acero_estribo=None,
                     **refuerzo):
    """ID de una sección T con exactamente esos datos, ese material y esos aceros, o None (no crea
    nada). refuerzo: barra_sup, n_sup, rec, estribo y s_estribo (los de concreto_T)."""
    if acero is not None and es_acero(modelo.materiales.get(acero)):
        fy = modelo.materiales[acero].fy
    else:
        acero = buscar_acero(modelo, fy)
    fyt = modelo.materiales[acero_estribo].fy if es_acero(modelo.materiales.get(acero_estribo)) else fy
    buscada = concreto_T(0.0, bw, h, bf, hf, d, barra, n, fy, acero=acero,
                         acero_estribo=acero_estribo if acero_estribo is not None else acero, fyt=fyt, **refuerzo)
    for sid, sec in modelo.secciones.items():
        if sec.material == material and _igual_T(sec.concreto, buscada):
            return sid
    return None


def crear_seccion_T(modelo, material, bw, h, bf, hf, d, barra, n, fy=FY_DEFECTO, acero=None, acero_estribo=None,
                    **refuerzo):
    """Crea la sección T de concreto (con nombre y propiedades) y devuelve su ID. acero y acero_estribo:
    los de sus barras y sus estribos (sin ellos, el del modelo con ese fy). refuerzo: barra_sup, n_sup,
    rec, estribo y s_estribo (los de concreto_T)."""
    mat = modelo.materiales.get(material)
    if mat is None or mat.fc is None:
        raise ValueError("Elige un material de concreto")
    acero, fy, acero_estribo, fyt = _aceros_T(modelo, fy, acero, acero_estribo)
    c = concreto_T(mat.fc, bw, h, bf, hf, d, barra, n, fy, acero=acero, acero_estribo=acero_estribo, fyt=fyt,
                   **refuerzo)
    _validar_T(modelo, material, c)
    a, iy, iz, j, _ = propiedades_T(bw, h, bf, hf)
    return modelo.agregar_seccion(_nombre_de_T(c), a, iy, iz, j, c, material)


def buscar_o_crear_seccion_T(modelo, material, bw, h, bf, hf, d, barra, n, fy=FY_DEFECTO, acero=None,
                             acero_estribo=None, **refuerzo):
    """La T con esos datos: la que ya existe o una nueva. Devuelve (ID, True si es nueva)."""
    sid = buscar_seccion_T(modelo, material, bw, h, bf, hf, d, barra, n, fy, acero, acero_estribo, **refuerzo)
    if sid is not None:
        return sid, False
    return crear_seccion_T(modelo, material, bw, h, bf, hf, d, barra, n, fy, acero, acero_estribo, **refuerzo), True


def cambiar_seccion_T(modelo, sid, material, bw, h, bf, hf, d, barra, n, fy=FY_DEFECTO, acero=None,
                      acero_estribo=None, **refuerzo):
    """Cambia una sección en su lugar por una T (todas sus barras la toman, con su material).
    Devuelve las barras que la usan."""
    mat = modelo.materiales.get(material)
    if mat is None or mat.fc is None:
        raise ValueError("Elige un material de concreto")
    acero, fy, acero_estribo, fyt = _aceros_T(modelo, fy, acero, acero_estribo)
    c = concreto_T(mat.fc, bw, h, bf, hf, d, barra, n, fy, acero=acero, acero_estribo=acero_estribo, fyt=fyt,
                   **refuerzo)
    _validar_T(modelo, material, c)
    otra = buscar_seccion_T(modelo, material, bw, h, bf, hf, d, barra, n, fy, acero, acero_estribo, **refuerzo)
    if otra is not None and otra != sid:
        raise ValueError(f"Ya existe una sección igual: {modelo.secciones[otra].nombre}")
    sec = modelo.secciones[sid]
    sec.concreto = c
    sec.material = material
    sec.nombre = _nombre_de_T(c)
    sec.a, sec.iy, sec.iz, sec.j, _ = propiedades_T(bw, h, bf, hf)
    barras = uso_seccion(modelo, sid)
    for eid in barras:
        modelo.elementos[eid].material = material
    return barras


def refuerzo_T(c):
    """Los datos extra de una T, por nombre, para crear otra igual: barra_sup, n_sup, rec, estribo,
    s_estribo y sus aceros."""
    return {"barra_sup": c.barra_sup, "n_sup": c.n_sup, "rec": c.recubrimiento, "estribo": c.estribo,
            "s_estribo": c.s_estribo, "acero": c.acero, "acero_estribo": c.acero_estribo}


# ---------------------------------------------------------------- Viga rectangular (diciembre de 2026)
# Se guarda en un Concreto con forma "viga": b × h, n barras #barra abajo y n_sup barras #barra_sup arriba,
# **corridas** en todo el claro (las de arriba, al menos 2: son las esquinas del estribo y las dos continuas
# de §18.6.3.1), y aparte los **bastones** (acero por partes, archivo versión 14, pedido del usuario), con el
# número de barra de las corridas de su cara: bastones_i y bastones_j arriba, en cada apoyo, con su largo
# desde la cara (largo_i, largo_j; 0 = ℓn/3, el de los archivos viejos que tenían "n_corridas"), y
# bastones_inf abajo, centrados entre las caras, en un largo largo_inf. Cada grupo va en capas de las que
# caben en el ancho (§25.2: barras_por_capa y peraltes, de calculo/diseno/viga.py), con su recubrimiento
# libre (al estribo) y el estribo #estribo de `ramas` ramas a s_estribo (0 = sin estribos). Los estribos
# pueden ir en zonas (el centro pide menos cortante): s_estribo en los extremos, en zona_extremo desde cada
# cara (0 = 2h, la zona de aros de pórtico especial, ACI 318-19 §18.6.4.1(a), PDF p. 304), y s_centro en el
# centro (0 = uniforme). d (de abajo al centro de la capa de afuera de abajo) sale del recubrimiento, como en
# la T. Sin diagrama de interacción: se diseña a flexión y cortante (modelo/diseno_viga.py). Los datos van
# por nombre (CAMPOS_VIGA y datos_viga): el formulario, Definir y la pestaña Diseño usan los mismos.
CAMPOS_VIGA = ("b", "h", "n", "barra", "n_sup", "barra_sup", "rec", "estribo", "s_estribo", "ramas",
               "s_centro", "zona_extremo", "bastones_i", "bastones_j", "largo_i", "largo_j", "bastones_inf",
               "largo_inf")
CAMPOS_BASTONES = ("bastones_i", "bastones_j", "largo_i", "largo_j", "bastones_inf", "largo_inf")
FRACCION_BASTON = 1 / 3              # un bastón de arriba con largo 0 llega a ℓn/3 de la cara (archivos viejos)


def texto_viga(b, h, n, barra, n_sup, barra_sup, estribo=0, s_estribo=0.0, ramas=2, s_centro=0.0,
               zona_extremo=0.0, bastones_i=0, bastones_j=0, largo_i=0.0, largo_j=0.0, bastones_inf=0,
               largo_inf=0.0, medida=None, **_otros):
    """El nombre de una viga sin el fy, con las medidas escritas por medida(x) (en cm si no se da):
    "Viga 60x75 8#6+2 (400) sup 2#8+4 apoyos (150) E#4@11/20". Los bastones van con un "+" detrás de las
    corridas de su cara y su largo entre paréntesis (sin paréntesis, ℓn/3); arriba "apoyos" si son iguales
    en los dos, o "+4 i (150) +3 j (120)"; los estribos en zonas, "E#4@10/20" ("zona 150" si no es 2h)."""
    s = medida or _cm
    texto = f"Viga {s(b)}x{s(h)} {n}#{barra}"
    if bastones_inf:
        texto += f"+{bastones_inf} ({s(largo_inf)})"
    texto += f" sup {n_sup}#{barra_sup}"
    if bastones_i and bastones_i == bastones_j and abs(largo_i - largo_j) < TOL:
        texto += f"+{bastones_i} apoyos" + (f" ({s(largo_i)})" if largo_i else "")
    else:
        for k, lado, largo in ((bastones_i, "i", largo_i), (bastones_j, "j", largo_j)):
            if k:
                texto += f" +{k} {lado}" + (f" ({s(largo)})" if largo else "")
    if estribo:
        texto += f" E#{estribo}@{s(s_estribo)}"
        if s_centro and abs(s_centro - s_estribo) > TOL:
            texto += f"/{s(s_centro)}"
            if zona_extremo and abs(zona_extremo - 2 * h) > TOL:
                texto += f" zona {s(zona_extremo)}"
        if ramas != 2:
            texto += f" {ramas} ramas"
    return texto


def nombre_seccion_viga(b, h, n, barra, n_sup, barra_sup, fy=FY_DEFECTO, **otros):
    """Nombre automático, siempre en cm y MPa (texto_viga), con el fy si no es Grado 60:
    "Viga 40x70 5#8 sup 8#8 E#4@10/20 zona 150 3 ramas fy 276 MPa"."""
    nombre = texto_viga(b, h, n, barra, n_sup, barra_sup, **otros)
    return nombre if abs(fy - FY_DEFECTO) < 1e-6 * FY_DEFECTO else f"{nombre} fy {round(fy / 1000):g} MPa"


def concreto_viga(fc, b, h, n, barra, n_sup, barra_sup, rec, estribo=0, s_estribo=0.0, ramas=2, s_centro=0.0,
                  zona_extremo=0.0, bastones_i=0, bastones_j=0, largo_i=0.0, largo_j=0.0, bastones_inf=0,
                  largo_inf=0.0, fy=FY_DEFECTO, acero=None, acero_estribo=None, fyt=None):
    """El Concreto de una viga (sin validar). d = rec + d_estribo + db/2 (de abajo a la capa de afuera).
    Sin estribos no hay separación ni ramas. s_centro igual a s_estribo (o 0) es uniforme: s_centro =
    zona_extremo = 0; una zona de 2h se guarda como 0 (el valor por defecto), así sigue a h si la viga
    cambia de alto. Sin bastones, su largo es 0."""
    if not estribo:
        estribo, s_estribo, ramas, s_centro, zona_extremo = 0, 0.0, 2, 0.0, 0.0
    if s_centro <= 0 or abs(s_centro - s_estribo) < TOL:
        s_centro, zona_extremo = 0.0, 0.0
    elif abs(zona_extremo - 2 * h) < TOL:
        zona_extremo = 0.0
    largo_i, largo_j = (largo_i if bastones_i else 0.0), (largo_j if bastones_j else 0.0)
    largo_inf = largo_inf if bastones_inf else 0.0
    return Concreto(forma="viga", fc=fc, d=rec + _d_estribo(estribo) + diametro_barra(barra) / 2, barra=barra,
                    b=b, h=h, nx=n, ny=1, fy=fy, barra_sup=barra_sup, n_sup=n_sup, recubrimiento=rec,
                    estribo=estribo, s_estribo=s_estribo, acero=acero, acero_estribo=acero_estribo,
                    fyt=fy if fyt is None else fyt, ramas=int(ramas), s_centro=s_centro, zona_extremo=zona_extremo,
                    bastones_i=int(bastones_i), bastones_j=int(bastones_j), largo_i=float(largo_i),
                    largo_j=float(largo_j), bastones_inf=int(bastones_inf), largo_inf=float(largo_inf))


def datos_viga(c):
    """Los datos de una viga por nombre (CAMPOS_VIGA y sus aceros), para crear otra igual o cambiarla."""
    return {"b": c.b, "h": c.h, "n": c.nx, "barra": c.barra, "n_sup": c.n_sup, "barra_sup": c.barra_sup,
            "rec": c.recubrimiento, "estribo": c.estribo, "s_estribo": c.s_estribo, "ramas": c.ramas,
            "s_centro": c.s_centro, "zona_extremo": c.zona_extremo, "bastones_i": c.bastones_i,
            "bastones_j": c.bastones_j, "largo_i": c.largo_i, "largo_j": c.largo_j, "bastones_inf": c.bastones_inf,
            "largo_inf": c.largo_inf, "acero": c.acero, "acero_estribo": c.acero_estribo}


def migrar_corridas(concreto):
    """Un Concreto de viga de un archivo anterior a la versión 14 (un diccionario): "n_sup" eran todas las
    barras de arriba y "n_corridas" las que seguían en todo el claro (None = todas). Pasan a n_sup = las
    corridas (al menos 2) y el resto, bastones en los dos apoyos con largo 0 (ℓn/3)."""
    concreto = dict(concreto)
    k = concreto.pop("n_corridas", None)
    if concreto.get("forma") == "viga" and k is not None and k < concreto.get("n_sup", 0):
        total = concreto["n_sup"]
        corridas = min(total, max(int(k), 2))
        concreto["n_sup"] = corridas
        concreto["bastones_i"] = concreto["bastones_j"] = total - corridas
    return concreto


def zona_extremo(c):
    """Largo de la zona de los extremos de una viga, desde cada cara (m): el dado o, con 0, 2h (la zona de
    aros de pórtico especial, ACI 318-19 §18.6.4.1(a), PDF p. 304)."""
    return c.zona_extremo if c.zona_extremo > 0 else 2 * c.h


def tiene_zonas(c):
    """True si los estribos de la viga van en zonas (otra separación en el centro)."""
    return c is not None and c.forma == "viga" and bool(c.estribo) and c.s_centro > 0


def zonas_viga(c, xi, xj):
    """[(x0, x1, s, zona)]: los tramos de estribos de una viga entre sus caras xi y xj (m desde el nodo i),
    con zona "extremos" o "centro"; uniforme (o sin estribos, s = 0), un solo tramo con zona "". Si las dos
    zonas de extremos no dejan centro, o le dejan menos que su separación (ahí no cabría ningún estribo: la
    viga 24 del marco, con 16.5 cm de centro y s = 24 cm), toda la viga va con la s de los extremos."""
    s = c.s_estribo if c.estribo else 0.0
    z = zona_extremo(c)
    if not tiene_zonas(c) or xj - xi - 2 * z < c.s_centro - TOL:
        return [(xi, xj, s, "")]
    return [(xi, xi + z, s, "extremos"), (xi + z, xj - z, c.s_centro, "centro"), (xj - z, xj, s, "extremos")]


def corridas(c):
    """Cuántas barras de arriba de una viga van corridas en todo el claro (las de ρ' a media luz)."""
    return c.n_sup


def tiene_bastones(c):
    """True si la viga tiene acero por partes (bastones arriba o abajo)."""
    return c is not None and c.forma == "viga" and bool(c.bastones_i or c.bastones_j or c.bastones_inf)


def en_tramo(c, abajo, arriba):
    """La viga con abajo barras #barra y arriba barras #barra_sup y sin bastones: la sección de un tramo
    (corridas más los bastones que llegan ahí), para usar peraltes_viga, capas_viga y las áreas."""
    from dataclasses import replace
    return replace(c, nx=int(abajo), n_sup=int(arriba), bastones_i=0, bastones_j=0, largo_i=0.0, largo_j=0.0,
                   bastones_inf=0, largo_inf=0.0)


def arriba_en_cara(c, lado, xi=None, xj=None):
    """Cuántas barras hay arriba en la cara del apoyo lado ("i" o "j"): las corridas, los bastones de ese
    apoyo y, con las caras xi y xj (m desde el nodo i), también los del otro apoyo si llegan hasta esta cara
    (un pasillo corto con los bastones de cara a cara tiene en cada cara los de los dos apoyos). Sin xi ni xj,
    solo los de ese apoyo."""
    propios, otro = (c.bastones_i, "j") if lado == "i" else (c.bastones_j, "i")
    extra = 0
    if xi is not None and xj is not None and llega_al_otro(c, otro, xi, xj):
        extra = c.bastones_j if otro == "j" else c.bastones_i
    return c.n_sup + propios + extra


def en_cara(c, lado, xi=None, xj=None):
    """La sección en la cara del apoyo lado ("i" o "j"): arriba las corridas y los bastones que llegan a esa
    cara (arriba_en_cara: con xi y xj, también los del otro apoyo que la alcanzan) y abajo solo las corridas
    (los bastones de abajo no llegan a los apoyos)."""
    return en_tramo(c, c.nx, arriba_en_cara(c, lado, xi, xj))


def mayor(c):
    """La sección con más barras en cada cara: abajo las corridas y sus bastones, arriba las corridas y los
    bastones del apoyo que más tiene (para revisar que quepan y para dibujar la sección)."""
    return en_tramo(c, c.nx + c.bastones_inf, c.n_sup + max(c.bastones_i, c.bastones_j))


def largos_bastones(c, xi, xj):
    """(largo_i, largo_j, largo_inf) de los bastones de una viga con caras en xi y xj (m desde el nodo i):
    los dados, o ℓn/3 para un bastón de arriba con largo 0. Sin bastones, 0."""
    ln = max(xj - xi, 0.0)
    li = (c.largo_i or FRACCION_BASTON * ln) if c.bastones_i else 0.0
    lj = (c.largo_j or FRACCION_BASTON * ln) if c.bastones_j else 0.0
    return li, lj, (min(c.largo_inf, ln) if c.bastones_inf else 0.0)


def cortes_bastones(c, xi, xj):
    """{"i": x, "j": x, "inf": (x0, x1)}: dónde terminan los bastones (m desde el nodo i), solo los que hay.
    Los de arriba van desde la cara (y siguen dentro de la columna) hasta la cara ± su largo; el de abajo,
    centrado entre las caras. Un bastón de arriba con largo ≥ ℓn llega a la otra cara (llega_al_otro): ahí
    cuenta también, y se ancla en ese nudo (el anclaje no se revisa)."""
    li, lj, linf = largos_bastones(c, xi, xj)
    cortes = {}
    if c.bastones_i:
        cortes["i"] = xi + li
    if c.bastones_j:
        cortes["j"] = xj - lj
    if c.bastones_inf:
        medio = (xi + xj) / 2
        cortes["inf"] = (medio - linf / 2, medio + linf / 2)
    return cortes


def llega_al_otro(c, lado, xi, xj):
    """True si los bastones de arriba del apoyo lado ("i" o "j") llegan hasta la cara del otro apoyo."""
    li, lj, _ = largos_bastones(c, xi, xj)
    return bool(c.bastones_i if lado == "i" else c.bastones_j) and (li if lado == "i" else lj) >= xj - xi - TOL


def barras_en(c, x, xi, xj, cortes=None):
    """(abajo, arriba): cuántas barras hay en x (m desde el nodo i) en una viga con caras en xi y xj. Un
    bastón cuenta en su tramo sin la punta donde se corta (ahí ya no está desarrollado: en el corte cuentan
    solo las corridas, del lado seguro). Si los bastones de arriba de los dos apoyos se cruzan, en el cruce
    están los dos."""
    cortes = cortes_bastones(c, xi, xj) if cortes is None else cortes
    abajo, arriba = c.nx, c.n_sup
    if "i" in cortes and (x < cortes["i"] - TOL or cortes["i"] >= xj - TOL):      # o llega a la cara j
        arriba += c.bastones_i
    if "j" in cortes and (x > cortes["j"] + TOL or cortes["j"] <= xi + TOL):
        arriba += c.bastones_j
    if "inf" in cortes and cortes["inf"][0] + TOL < x < cortes["inf"][1] - TOL:
        abajo += c.bastones_inf
    return abajo, arriba


def bordes_acero(c, xi, xj):
    """Los x (m desde el nodo i) donde cambia el acero de la viga entre sus caras: los cortes de sus
    bastones que caen entre xi y xj."""
    xs = []
    for clave, valor in cortes_bastones(c, xi, xj).items():
        xs += list(valor) if clave == "inf" else [valor]
    return sorted(x for x in xs if xi + TOL < x < xj - TOL)


def capas_viga(c, arriba=False):
    """(barras por capa, cantidad de capas) de las barras de abajo (o de arriba) de una viga (§25.2.1)."""
    db = diametro_barra(c.barra_sup if arriba else c.barra)
    por_capa = barras_por_capa(c.b, c.recubrimiento, _d_estribo(c.estribo), db)
    n = c.n_sup if arriba else c.nx
    return por_capa, (math.ceil(n / por_capa) if por_capa else 0)


def peraltes_viga(c, arriba=False):
    """(dt, d) de una viga desde el borde comprimido: del momento positivo (las barras de abajo en
    tracción) o, con arriba=True, del negativo. dt llega a la capa de afuera (εt) y d al centroide (Mn).
    Con las corridas: para un tramo con bastones, en_tramo o en_cara."""
    db = diametro_barra(c.barra_sup if arriba else c.barra)
    return peraltes(c.h, c.recubrimiento, _d_estribo(c.estribo), db, c.n_sup if arriba else c.nx,
                    capas_viga(c, arriba)[0])


def _sobre(k, m):
    """Índices de k de las m barras de la capa de afuera, repartidos de forma simétrica (k ≤ m)."""
    if k >= m:
        return list(range(m))
    if k == 1:
        return [m // 2]
    return sorted({int(i * (m - 1) / (k - 1) + 0.5) for i in range(k)})


def barras_viga(c, con_tipo=False):
    """[(y, z, #)]: centros de las barras de una viga, en m desde la esquina inferior izquierda (a lo ancho
    b, a lo alto h), con todas sus barras (la sección mayor: corridas y bastones). Cada grupo en capas llenas
    desde afuera: la de afuera repartida entre las esquinas del estribo y las de adentro sobre barras de la
    de afuera (§25.2.2), de forma simétrica (dos: sobre las esquinas).

    con_tipo: (y, z, #, tipo), con tipo "corrida", "baston_i", "baston_j" o "baston_inf" (para el 3D). Las
    corridas toman primero las esquinas y la capa de afuera, repartidas (así una barra está en el mismo lugar
    en toda la viga); los bastones, los lugares que quedan. Si los dos apoyos tienen bastones distintos, los
    del que tiene menos ocupan una parte de los lugares del otro."""
    puntos = []
    for arriba in (False, True):
        numero = c.barra_sup if arriba else c.barra
        corr = c.n_sup if arriba else c.nx
        extra = max(c.bastones_i, c.bastones_j) if arriba else c.bastones_inf
        n = corr + extra
        por_capa = barras_por_capa(c.b, c.recubrimiento, _d_estribo(c.estribo), diametro_barra(numero))
        if n < 1 or por_capa < 1:
            continue
        db = diametro_barra(numero)
        borde = c.recubrimiento + _d_estribo(c.estribo) + db / 2
        afuera = _a_lo_ancho(min(n, por_capa), borde, c.b)
        lugares, quedan, capa = [], n, 0
        while quedan > 0:
            k = min(quedan, por_capa)
            z = borde + capa * (db + SEPARACION_LIBRE)
            lugares += [(y, c.h - z if arriba else z) for y in _en_capa(k, afuera, c.b)]
            quedan -= k
            capa += 1
        # Las corridas: primero en la capa de afuera (repartidas sobre ella), después en las de adentro
        m = min(n, por_capa)
        de_afuera = _sobre(min(corr, m), m)
        indices = de_afuera + [i for i in range(m, n)][:max(0, corr - m)]
        resto = [i for i in range(n) if i not in indices]
        tipos = {i: "corrida" for i in indices}
        if arriba:
            mas = "baston_i" if c.bastones_i >= c.bastones_j else "baston_j"
            menos = "baston_j" if mas == "baston_i" else "baston_i"
            pocos = min(c.bastones_i, c.bastones_j)
            elegidos = [resto[i] for i in _sobre(pocos, len(resto))] if pocos and resto else []
            for i in resto:
                tipos[i] = f"{mas}+{menos}" if i in elegidos else mas
        else:
            for i in resto:
                tipos[i] = "baston_inf"
        for i, (y, z) in enumerate(lugares):
            puntos.append((y, z, numero, tipos[i]) if con_tipo else (y, z, numero))
    return puntos


def _en_capa(k, afuera, ancho):
    """Posiciones a lo ancho de k barras de una capa, sobre las de la capa de afuera (sus posiciones), de forma
    simétrica. Si k es impar, una va al centro de la viga (pedido del usuario, 2026-12-08), aunque la capa de
    afuera tenga un número par de barras y no haya una debajo (§25.2.2 las quiere directamente encima)."""
    m = len(afuera)
    if k >= m:
        return list(afuera)
    if k % 2 == 1 and m % 2 == 0:
        return sorted([afuera[i] for i in (_sobre(k - 1, m) if k > 1 else [])] + [ancho / 2])
    return [afuera[i] for i in _sobre(k, m)]


def _a_lo_ancho(n, borde, ancho):
    """n posiciones repartidas en el ancho, a `borde` de cada cara (una sola: al centro)."""
    return [borde + i * (ancho - 2 * borde) / (n - 1) for i in range(n)] if n > 1 else [ancho / 2]


def ramas_viga(c):
    """Posiciones a lo ancho (m, desde la cara izquierda, ordenadas) de las ramas de los estribos de una
    viga: las dos del estribo cerrado (su eje, a rec + d_estribo/2 de cada cara) y las de sus ganchos
    (ramas − 2), sobre barras corridas de la capa de afuera de abajo repartidas de forma simétrica. Vacía sin
    estribos. La mayor distancia entre dos vecinas es la separación a lo ancho de la Tabla 9.7.6.2.2."""
    if not c.estribo:
        return []
    de = _d_estribo(c.estribo)
    lado = c.recubrimiento + de / 2
    if c.ramas <= 2:
        return [lado, c.b - lado]
    db = diametro_barra(c.barra)
    afuera = _a_lo_ancho(min(c.nx, max(1, capas_viga(c)[0])), c.recubrimiento + de + db / 2, c.b)
    return [lado] + [afuera[i] for i in _sobre(c.ramas, len(afuera))][1:-1] + [c.b - lado]


# ---------------------------------------------------------------- Estribos de columnas rectangulares
def filas_columna(c):
    """(xs, ys): centros a lo ancho b (m) de las nx barras de las caras de arriba y abajo, y a lo alto h de
    las ny filas, como las pone el cálculo de interacción (modelo/interaccion.posiciones_barras): en las
    filas de en medio solo hay una barra en cada costado."""
    xs = _a_lo_ancho(c.nx, c.d, c.b)
    ys = [c.d + j * (c.h - 2 * c.d) / (c.ny - 1) for j in range(c.ny)] if c.ny > 1 else [c.h / 2]
    return xs, ys


def ramas_columna(c):
    """(en_b, en_h): las ramas de los estribos de una columna. en_b, la posición a lo ancho b (m) de cada rama
    paralela a h (`ramas`: los dos lados del aro, en su eje a rec + d_estribo/2 de la cara, y los ganchos
    sobre barras de las caras de arriba y abajo, repartidos de forma simétrica); en_h, lo mismo a lo alto h de
    las paralelas a b (`ramas_b`, sobre las filas). Vacías sin estribos."""
    if c.forma != "rectangular" or not c.estribo:
        return [], []
    lado = recubrimiento_columna(c) + _d_estribo(c.estribo) / 2
    xs, ys = filas_columna(c)
    en_b = [lado] + [xs[i] for i in _sobre(c.ramas, len(xs))][1:-1] + [c.b - lado]
    en_h = [lado] + [ys[j] for j in _sobre(c.ramas_b, len(ys))][1:-1] + [c.h - lado]
    return en_b, en_h


def apoyo_columna(c):
    """El apoyo lateral de las barras de la periferia de una columna con estribos (§25.7.2.3 y §18.7.5.2):
    una barra está apoyada si una rama pasa por ella (las esquinas siempre). Devuelve un dict:
    - "seguidas": True si en alguna cara hay dos barras seguidas sin apoyo (§25.7.2.3(a) pide una de por medio);
    - "libre": la mayor distancia libre (m) de una barra sin apoyo a la apoyada de cada lado (§25.7.2.3(b));
    - "hx": la mayor distancia entre centros de barras apoyadas vecinas alrededor del perímetro (§18.7.5.2(e));
    - "nl": cuántas barras de la periferia están apoyadas (para kn, Ec. 18.7.5.4b);
    - "todas": True si todas las de la periferia lo están (§18.7.5.2(f));
    - "texto": un resumen."""
    xs, ys = filas_columna(c)
    db = diametro_barra(c.barra)
    caras = [(xs, set(_sobre(c.ramas, len(xs)))), (ys, set(_sobre(c.ramas_b, len(ys))))]
    seguidas, libre, hx, todas = False, 0.0, 0.0, True
    for posiciones, apoyadas in caras:
        marcas = [k in apoyadas for k in range(len(posiciones))]
        todas = todas and all(marcas)
        seguidas = seguidas or any(not a and not b for a, b in zip(marcas, marcas[1:]))
        puestas = [p for p, a in zip(posiciones, marcas) if a]
        hx = max([hx] + [b - a for a, b in zip(puestas, puestas[1:])])
        for p, a in zip(posiciones, marcas):
            if not a:
                lados = [abs(p - q) - db for q in puestas]
                antes = [abs(p - q) - db for q in puestas if q < p]
                despues = [abs(p - q) - db for q in puestas if q > p]
                libre = max(libre, max(min(antes, default=0.0), min(despues, default=0.0)) if lados else 0.0)
    sup_x, sup_y = len(caras[0][1]), len(caras[1][1])
    nl = 2 * sup_x + 2 * max(0, sup_y - 2) if len(ys) > 1 else sup_x
    texto = (f"caras de arriba y abajo: {sup_x} de {len(xs)} barras con rama ({c.ramas} ramas paralelas a h); "
             f"costados: {sup_y} de {len(ys)} ({c.ramas_b} paralelas a b); hx = {hx * 100:.1f} cm")
    return {"seguidas": seguidas, "libre": libre, "hx": hx, "nl": nl, "todas": todas, "texto": texto}


def zonas_columna(c, xi, xj, lo):
    """[(x0, x1, s, zona)]: los tramos de estribos de una columna entre sus caras xi y xj (m desde el nodo i):
    "confinada" en un largo lo desde cada cara, con s_estribo, y "fuera" en el medio, con s_centro (si es 0, la
    misma). Si las dos zonas confinadas se tocan, toda la columna va confinada (una sola, "confinada")."""
    s = c.s_estribo if c.estribo else 0.0
    afuera = c.s_centro if c.s_centro > 0 else s
    if xj - xi - 2 * lo < max(afuera, TOL):
        return [(xi, xj, s, "confinada")]
    return [(xi, xi + lo, s, "confinada"), (xi + lo, xj - lo, afuera, "fuera"), (xj - lo, xj, s, "confinada")]


def _validar_viga(modelo, material, c):
    mat = modelo.materiales.get(material)
    if mat is None or mat.fc is None:
        raise ValueError("Elige un material de concreto")
    _positivos(b=c.b, h=c.h, recubrimiento=c.recubrimiento, fy=c.fy)
    if c.nx < 2 or c.n_sup < 2:
        raise ValueError("Pon al menos dos barras corridas abajo y dos arriba (las esquinas del estribo y las dos "
                         "continuas de §18.6.3.1)")
    if min(c.bastones_i, c.bastones_j, c.bastones_inf) < 0:
        raise ValueError("La cantidad de bastones no puede ser negativa")
    if min(c.largo_i, c.largo_j, c.largo_inf) < 0:
        raise ValueError("El largo de un bastón no puede ser negativo")
    if c.bastones_inf and c.largo_inf <= 0:
        raise ValueError("Da el largo de los bastones de abajo (centrados entre las caras)")
    toda = mayor(c)                     # que quepan las corridas con sus bastones
    capas = {}
    for arriba, texto in ((False, "abajo"), (True, "arriba")):
        capas[arriba] = capas_viga(toda, arriba)
        if capas[arriba][0] < 2:
            raise ValueError(f"Las barras de {texto} no caben: ni dos por capa en el ancho (§25.2.1)")
    # Las capas de adentro de abajo y de arriba deben quedar separadas (1 in libre, como entre capas)
    db, db_sup = diametro_barra(c.barra), diametro_barra(c.barra_sup)
    alto_abajo = c.d + (capas[False][1] - 1) * (db + SEPARACION_LIBRE) + db / 2
    alto_arriba = d_superior(c) + (capas[True][1] - 1) * (db_sup + SEPARACION_LIBRE) + db_sup / 2
    if alto_abajo + alto_arriba + SEPARACION_LIBRE > c.h + 1e-9:
        raise ValueError("Las capas de abajo y de arriba no caben en la altura: menos barras o una viga más alta")
    if c.estribo:
        if c.s_estribo <= 0:
            raise ValueError("La separación de los estribos debe ser positiva")
        if c.ramas < 2:
            raise ValueError("Un estribo tiene al menos dos ramas")
        afuera = min(min(c.nx, capas[False][0]), min(c.n_sup, capas[True][0]))
        if c.ramas > afuera:
            raise ValueError(f"Cada rama abraza una barra corrida: con {c.ramas} ramas hacen falta {c.ramas} barras "
                             f"corridas en la capa de afuera, abajo y arriba (hay {afuera})")
        if c.s_centro and c.s_centro < c.s_estribo - TOL:
            raise ValueError("La separación del centro no puede ser menor que la de los extremos (ahí el cortante "
                             "es mayor)")
        if c.zona_extremo < 0:
            raise ValueError("El largo de la zona de extremos debe ser positivo")
    return mat


def _igual_viga(c, otra):
    return (c is not None and c.forma == "viga"
            and all(getattr(c, k) == getattr(otra, k) for k in ("barra", "nx", "barra_sup", "n_sup", "estribo",
                                                                  "ramas", "bastones_i", "bastones_j", "bastones_inf"))
            and all(abs(getattr(c, k) - getattr(otra, k)) < TOL
                    for k in ("b", "h", "recubrimiento", "s_estribo", "s_centro", "zona_extremo", "largo_i",
                              "largo_j", "largo_inf"))
            and abs(c.fy - otra.fy) < 1e-6 * otra.fy and abs(c.fyt - otra.fyt) < 1e-6 * otra.fyt
            and _mismo_acero(c, otra.acero)
            and (otra.acero_estribo is None or c.acero_estribo is None or c.acero_estribo == otra.acero_estribo))


def _nombre_de_viga(c):
    return nombre_seccion_viga(c.b, c.h, c.nx, c.barra, c.n_sup, c.barra_sup, fy=c.fy,
                               **{k: v for k, v in datos_viga(c).items() if k not in ("b", "h", "n", "barra",
                                                                                     "n_sup", "barra_sup")})


def _viga(modelo, material, datos, crear=True):
    """El Concreto validado de una viga: datos son los de CAMPOS_VIGA (ramas, estribo, s_estribo y los
    bastones pueden faltar) más acero y acero_estribo. Sin acero, el del modelo con fy (datos["fy"],
    Grado 60 si falta): crear=False no lo crea (para buscar)."""
    mat = modelo.materiales.get(material)
    if mat is None or mat.fc is None:
        raise ValueError("Elige un material de concreto")
    datos = dict(datos)
    fy, acero, acero_estribo = datos.pop("fy", FY_DEFECTO), datos.pop("acero", None), datos.pop("acero_estribo", None)
    datos.pop("fyt", None)
    if crear:
        acero, fy, acero_estribo, fyt = _aceros_T(modelo, fy, acero, acero_estribo)
    else:
        if acero is not None and es_acero(modelo.materiales.get(acero)):
            fy = modelo.materiales[acero].fy
        else:
            acero = buscar_acero(modelo, fy)
        acero_estribo = acero if acero_estribo is None else acero_estribo
        fyt = modelo.materiales[acero_estribo].fy if es_acero(modelo.materiales.get(acero_estribo)) else fy
    c = concreto_viga(mat.fc, fy=fy, acero=acero, acero_estribo=acero_estribo, fyt=fyt,
                      **{k: v for k, v in datos.items() if k in CAMPOS_VIGA})
    _validar_viga(modelo, material, c)
    return c


def buscar_seccion_viga(modelo, material, **datos):
    """ID de una viga con exactamente esos datos (los de _viga), ese material y esos aceros, o None (no
    crea nada)."""
    buscada = _viga(modelo, material, datos, crear=False)
    for sid, sec in modelo.secciones.items():
        if sec.material == material and _igual_viga(sec.concreto, buscada):
            return sid
    return None


def crear_seccion_viga(modelo, material, **datos):
    """Crea la sección de viga (con nombre y las propiedades del rectángulo) y devuelve su ID."""
    c = _viga(modelo, material, datos)
    a, iy, iz, j = propiedades_rectangulo(c.b, c.h)
    return modelo.agregar_seccion(_nombre_de_viga(c), a, iy, iz, j, c, material)


def buscar_o_crear_seccion_viga(modelo, material, **datos):
    """La viga con esos datos: la que ya existe o una nueva. Devuelve (ID, True si es nueva)."""
    sid = buscar_seccion_viga(modelo, material, **datos)
    if sid is not None:
        return sid, False
    return crear_seccion_viga(modelo, material, **datos), True


def cambiar_seccion_viga(modelo, sid, material, **datos):
    """Cambia una sección en su lugar por una viga (todas sus barras la toman, con su material).
    Devuelve las barras que la usan."""
    c = _viga(modelo, material, datos)
    otra = buscar_seccion_viga(modelo, material, **datos)
    if otra is not None and otra != sid:
        raise ValueError(f"Ya existe una sección igual: {modelo.secciones[otra].nombre}")
    sec = modelo.secciones[sid]
    sec.concreto, sec.material, sec.nombre = c, material, _nombre_de_viga(c)
    sec.a, sec.iy, sec.iz, sec.j = propiedades_rectangulo(c.b, c.h)
    barras = uso_seccion(modelo, sid)
    for eid in barras:
        modelo.elementos[eid].material = material
    return barras


def centroide(c):
    """Altura del centroide desde el borde inferior de la sección (m): h/2, o el yb de la T."""
    return propiedades_T(c.b, c.h, c.bf, c.hf)[4] if c.forma == "T" else c.h / 2


def contorno(c):
    """Contorno de la sección en ejes locales (y, z), en m, con el centroide en el origen y el ala de
    la T hacia +z: lista de vértices en orden antihorario. Rectángulo de b × h o T."""
    if c.forma == "T":
        yb = centroide(c)
        abajo, alma, arriba = -yb, c.h - c.hf - yb, c.h - yb
        w, f = c.b / 2, c.bf / 2
        return [(-w, abajo), (w, abajo), (w, alma), (f, alma), (f, arriba), (-f, arriba), (-f, alma), (-w, alma)]
    return [(-c.b / 2, -c.h / 2), (c.b / 2, -c.h / 2), (c.b / 2, c.h / 2), (-c.b / 2, c.h / 2)]


# ---------------------------------------------------------------- Familias, uso y cambios
# Las carpetas de Definir. Materiales: Concreto y Acero de refuerzo (el que usan las secciones para sus
# barras; el acero ESTRUCTURAL quedó en la copia "utp"). Secciones: Concreto. Los materiales sin f'c ni
# fy y las secciones sin refuerzo (de archivos viejos, también los de acero estructural, o del código)
# van a "Otros", que solo aparece si hay alguno.
FAMILIAS_MATERIAL = {"concreto": "Concreto", "acero": "Acero de refuerzo"}
FAMILIAS_SECCION = {"concreto": "Concreto"}
FAMILIAS = {**FAMILIAS_MATERIAL, **FAMILIAS_SECCION}
NOMBRE_OTROS = "Otros"


def familias(tipo):
    """Las familias (carpetas) de "material" o de "seccion": {clave: nombre}."""
    return FAMILIAS_MATERIAL if tipo == "material" else FAMILIAS_SECCION


def nombre_familia(familia):
    return FAMILIAS.get(familia, NOMBRE_OTROS)


def familia_material(mat):
    """"concreto" si se definió por f'c; "acero" si es acero de refuerzo (tiene fy); "otros" si se
    dieron E y G directamente (viejos)."""
    if es_acero(mat):
        return "acero"
    return "concreto" if mat.fc is not None else "otros"


def familia_seccion(sec):
    """"concreto" si tiene geometría y refuerzo; "otros" si se dieron A, I y J directamente (viejas)."""
    return "concreto" if sec.concreto is not None else "otros"


def uso_material(modelo, mid):
    """(barras, secciones) que usan el material mid. Un acero de refuerzo lo usan las secciones que
    lo llevan en sus barras o en sus estribos (y, con ellas, sus barras)."""
    if es_acero(modelo.materiales.get(mid)):
        secciones = [sid for sid, sec in modelo.secciones.items() if sec.concreto is not None
                     and mid in (sec.concreto.acero, sec.concreto.acero_estribo)]
        barras = [eid for eid, el in modelo.elementos.items() if el.seccion in secciones]
        return barras, secciones
    barras = [eid for eid, el in modelo.elementos.items() if el.material == mid]
    secciones = [sid for sid, sec in modelo.secciones.items() if sec.material == mid]
    return barras, secciones


def uso_seccion(modelo, sid):
    """Barras que usan la sección sid."""
    return [eid for eid, el in modelo.elementos.items() if el.seccion == sid]


def _positivos(**valores):
    for nombre, v in valores.items():
        if v is None or v <= 0:
            raise ValueError(f"{nombre} debe ser positivo")


def crear_material(modelo, nombre, fc=None, e=None, g=None, gamma=None):
    """Concreto (con fc: E y G se calculan; γ por defecto el del concreto reforzado) u otro material
    (con E y G). Devuelve el ID."""
    if fc is not None:
        _positivos(**{"f'c": fc})
        gamma = GAMMA_CONCRETO if gamma is None else gamma
        e, g = modulos(fc, gamma)               # Ec con wc = γ (ACI 318-19 Ec. 19.2.2.1.a)
        return modelo.agregar_material(nombre.strip() or nombre_material(fc), e, g, fc=fc, gamma=gamma)
    _positivos(E=e, G=g)
    return modelo.agregar_material(nombre.strip() or "Material", e, g)


def cambiar_material(modelo, mid, nombre, fc=None, e=None, g=None, gamma=None, fy=None, norma=None):
    """Cambia el material en su lugar: todo el modelo lo toma.

    - Concreto: con el f'c nuevo se recalculan E y G, y las secciones que lo usan copian el f'c
      (para sus diagramas de interacción).
    - Acero de refuerzo: fy y norma nuevos; las secciones que lo usan copian el fy (en sus barras) o
      el fyt (en sus estribos), y su nombre automático se rehace (lleva el fy si no es Grado 60).
    - Otros: E y G nuevos.
    Las barras guardan el ID del material, así que usan los valores nuevos sin hacer nada más.
    Devuelve (barras, secciones) que lo usan.
    """
    mat = modelo.materiales[mid]
    if familia_material(mat) == "acero":
        _positivos(fy=fy)
        norma = mat.norma if norma is None else norma
        if norma not in NORMAS_ACERO:
            raise ValueError(f"La norma del acero debe ser una de {', '.join(NORMAS_ACERO)}")
        mat.fy, mat.norma = fy, norma
        mat.nombre = nombre.strip() or nombre_acero(fy)
        for sec in modelo.secciones.values():
            c = sec.concreto
            if c is None or mid not in (c.acero, c.acero_estribo):
                continue
            automatico = sec.nombre == nombre_automatico(c)
            if c.acero == mid:
                c.fy = fy
            if c.acero_estribo == mid:
                c.fyt = fy
            if automatico:
                sec.nombre = nombre_automatico(c)
    elif familia_material(mat) == "concreto":
        _positivos(**{"f'c": fc})
        mat.fc = fc
        if gamma is not None:
            mat.gamma = gamma
        mat.e, mat.g = modulos(fc, mat.gamma)   # E depende de f'c y de γ
        mat.nombre = nombre.strip() or nombre_material(fc)
        for sec in modelo.secciones.values():
            if sec.material == mid and sec.concreto is not None:
                sec.concreto.fc = fc
    else:
        _positivos(E=e, G=g)
        mat.e, mat.g = e, g
        mat.nombre = nombre.strip() or mat.nombre
    return uso_material(modelo, mid)


def cambiar_seccion(modelo, sid, material, b, h, d, barra, nx, ny, fy=FY_DEFECTO, acero=None, estribos=None):
    """Cambia una sección de concreto en su lugar (todas sus barras la toman, con su material). estribos:
    los de una columna (como en crear_seccion; None: sin estribos).

    No se permite que quede igual a otra sección: habría dos con el mismo nombre y los mismos datos.
    Devuelve las barras que la usan.
    """
    concreto = _concreto_rectangular(modelo, material, b, h, d, barra, nx, ny, fy, acero, estribos)
    otra = buscar_seccion(modelo, material, b, h, d, barra, nx, ny, concreto.fy, concreto.acero,
                          estribos_columna(concreto))
    if otra is not None and otra != sid:
        raise ValueError(f"Ya existe una sección igual: {modelo.secciones[otra].nombre}")
    sec = modelo.secciones[sid]
    sec.concreto = concreto
    sec.material = material
    sec.nombre = _nombre_rectangular(concreto)
    sec.a, sec.iy, sec.iz, sec.j = propiedades_rectangulo(b, h)
    barras = uso_seccion(modelo, sid)
    for eid in barras:
        modelo.elementos[eid].material = material
    return barras


def crear_seccion_general(modelo, nombre, a, iy, iz, j, material=None):
    """Sección dada por A, Iy, Iz y J (familia "otros", ya no se ofrece en Definir). Devuelve el ID."""
    _positivos(A=a, Iy=iy, Iz=iz, J=j)
    return modelo.agregar_seccion(nombre.strip() or "Sección", a, iy, iz, j, None, material)


def cambiar_seccion_general(modelo, sid, nombre, a, iy, iz, j, material=None):
    """Cambia en su lugar una sección de la familia "otros". Devuelve las barras que la usan."""
    _positivos(A=a, Iy=iy, Iz=iz, J=j)
    if material is not None and material not in modelo.materiales:
        raise KeyError(f"El material {material} no existe")
    sec = modelo.secciones[sid]
    sec.nombre = nombre.strip() or sec.nombre
    sec.a, sec.iy, sec.iz, sec.j = a, iy, iz, j
    sec.material = material
    barras = uso_seccion(modelo, sid)
    if material is not None:
        for eid in barras:
            modelo.elementos[eid].material = material
    return barras
