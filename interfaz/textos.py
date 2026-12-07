"""Textos cortos para mostrar cargas, resultados y nombres, en las unidades de pantalla."""
from configuracion import formato, unidades
from configuracion.formato import FUERZAS
from modelo import concreto as cc
from modelo.estructura import FY_DEFECTO, CargaNodal, Material

# Con un análisis vigente el modelo no se edita (el candado de la barra de arriba, como ETABS)
BLOQUEADO = "Modelo bloqueado: para editar, desbloquea con el candado (borra los resultados)"
UNIDAD_CARGA = {"uniforme": "carga_lineal", "puntual": "fuerza", "momento": "momento", "trapezoidal": "carga_lineal"}
DIRECCION = {"X": "X global", "Y": "Y global", "Z": "Z global", "x": "x local", "y": "y local", "z": "z local"}


def valor_carga(c, hasta="→"):
    """El valor de una carga en barra con su unidad: "-15.00 kN/m"; la trapezoidal, "-8.00 → -15.00 kN/m"
    (o uno solo si los dos son iguales: una uniforme parcial). En el dibujo 3D va `hasta`="a" ("-8.00 a
    -15.00 kN/m"): la letra de VTK no tiene la flecha."""
    unidad = UNIDAD_CARGA[c.tipo]
    if c.tipo == "trapezoidal" and c.valor2 != c.valor:
        return f"{formato.cantidad(c.valor, unidad, False)} {hasta} {formato.cantidad(c.valor2, unidad)}"
    return formato.cantidad(c.valor, unidad)


def texto_carga(c):
    """"Fx 10.00 kN, Fz -20.00 kN", "uniforme -15.00 kN/m (Z global)" o
    "trapezoidal -8.00 → -15.00 kN/m (Z global) de 1.00 m a 4.00 m"."""
    if isinstance(c, CargaNodal):
        partes = [f"{nombre} {formato.cantidad(v, 'fuerza' if nombre[0] == 'F' else 'momento')}"
                  for nombre, v in zip(FUERZAS, c.fuerzas) if v]
        return ", ".join(partes) or "sin valores"
    texto = f"{c.tipo} {valor_carga(c)} ({DIRECCION[c.direccion]})"
    if c.tipo == "trapezoidal":
        texto += f" de {formato.cantidad(c.a, 'longitud')} a {formato.cantidad(c.b, 'longitud')}"
    elif c.tipo != "uniforme":
        texto += f" a {formato.cantidad(c.a, 'longitud')}"
    return texto


def texto_fuerzas(valores):
    """Las componentes [Fx, Fy, Fz, Mx, My, Mz] que no se ven como cero con los decimales vigentes:
    "Fx 1.25 kN, Fz 35.20 kN, My -4.10 kN·m". Vacío si todas son cero."""
    partes = []
    for nombre, v in zip(FUERZAS, valores):
        magnitud = "fuerza" if nombre[0] == "F" else "momento"
        if float(formato.cantidad(v, magnitud, con_unidad=False)) != 0:
            partes.append(f"{nombre} {formato.cantidad(v, magnitud)}")
    return ", ".join(partes)


def donde(c):
    """"Nodo 3" o "Barra 2"."""
    return f"Nodo {c.nodo}" if isinstance(c, CargaNodal) else f"Barra {c.barra}"


def valor_corto(valor, componente):
    """Valor de un diagrama con su unidad (N y V en fuerza; T y M en momento)."""
    return formato.cantidad(valor, "fuerza" if componente == "N" or componente.startswith("V") else "momento")


# Las fuerzas internas que se ven (por plano global; N y T no dependen de los ejes): su nombre y su símbolo
NOMBRE_FUERZA = {"N": "Axial N", "T": "Torsión T",
                 "V_YZ": "Cortante en el plano Y–Z", "V_XZ": "Cortante en el plano X–Z", "V_XY": "Cortante en el plano X–Y",
                 "M_YZ": "Momento en el plano Y–Z", "M_XZ": "Momento en el plano X–Z", "M_XY": "Momento en el plano X–Y"}
SIMBOLO_FUERZA = {"N": "N", "T": "T", "V_YZ": "V (Y–Z)", "V_XZ": "V (X–Z)", "V_XY": "V (X–Y)",
                  "M_YZ": "M (Y–Z)", "M_XZ": "M (X–Z)", "M_XY": "M (X–Y)"}
EJES_FUERZA = {"N": "a lo largo de la barra; tracción +", "T": "alrededor del eje de la barra",
               "V_YZ": "en el plano Y–Z global, perpendicular a la barra",
               "V_XZ": "en el plano X–Z global, perpendicular a la barra",
               "V_XY": "en el plano X–Y global, perpendicular a la barra",
               "M_YZ": "alrededor de X global (flexión en el plano Y–Z; + mirando desde +X)",
               "M_XZ": "alrededor de Y global (flexión en el plano X–Z; + mirando desde −Y)",
               "M_XY": "alrededor de Z global (flexión en el plano X–Y; + mirando desde arriba)"}


# ---------------------------------------------------------------- Nombres de materiales y secciones
# El modelo (y el .json) guarda un nombre "canónico" que no depende de las unidades:
# "Concreto f'c 27.6 MPa" y "Concreto 30x50 Nx3 Ny2 #6" (en cm), de modelo/concreto.py.
# En pantalla, los nombres automáticos se vuelven a escribir con las unidades vigentes. Los nombres
# que escribió el usuario (y los de la familia "otros") se muestran tal cual.
def fc_corto(fc):
    """"f'c 4 ksi" en la unidad de esfuerzo vigente."""
    return f"f'c {formato.compacto(fc, 'esfuerzo')} {unidades.simbolo('esfuerzo')}"


def nombre_concreto(fc):
    """Nombre automático de un material de concreto: "Concreto f'c 28 MPa" (o 4 ksi...)."""
    return f"Concreto {fc_corto(fc)}"


def fy_corto(fy):
    """"fy 414 MPa" en la unidad de esfuerzo vigente."""
    return f"fy {formato.compacto(fy, 'esfuerzo')} {unidades.simbolo('esfuerzo')}"


def nombre_acero(fy):
    """Nombre automático de un acero de refuerzo: "Acero Grado 60 (fy 414 MPa)" o "Acero fy 300 MPa"."""
    grado = cc.grado_de(fy)
    return f"Acero Grado {grado} ({fy_corto(fy)})" if grado else f"Acero {fy_corto(fy)}"


def nombre_rectangular(b, h, nx, ny, barra, fy=FY_DEFECTO):
    """Nombre automático de una sección rectangular, en la unidad de sección: "Concreto 30x50 Nx3 Ny2 #6".
    Si el acero no es Grado 60, con su fy en la unidad de esfuerzo: "… #6 fy 40 ksi"."""
    texto = f"Concreto {formato.compacto(b, 'seccion')}x{formato.compacto(h, 'seccion')} Nx{nx} Ny{ny} #{barra}"
    if abs(fy - FY_DEFECTO) >= 1e-6 * FY_DEFECTO:
        texto += f" fy {formato.compacto(fy, 'esfuerzo')} {unidades.simbolo('esfuerzo')}"
    return texto


def nombre_T(bw, h, bf, hf, n, barra, fy=FY_DEFECTO, barra_sup=0, n_sup=0, estribo=0, s_estribo=0.0):
    """Nombre automático de una sección T, en la unidad de sección: "Concreto T 15x45 bf50 hf10 1#6",
    o con acero arriba y estribos, "Concreto T 15x45 bf50 hf10 1#6 sup 2#5 E#3@20"."""
    s = lambda x: formato.compacto(x, 'seccion')        # noqa: E731
    texto = f"Concreto T {s(bw)}x{s(h)} bf{s(bf)} hf{s(hf)} {n}#{barra}"
    if n_sup:
        texto += f" sup {n_sup}#{barra_sup}"
    if estribo:
        texto += f" E#{estribo}@{s(s_estribo)}"
    if abs(fy - FY_DEFECTO) >= 1e-6 * FY_DEFECTO:
        texto += f" fy {formato.compacto(fy, 'esfuerzo')} {unidades.simbolo('esfuerzo')}"
    return texto


def nombre_viga(b, h, n, barra, n_sup, barra_sup, estribo=0, s_estribo=0.0, ramas=2, n_corridas=None,
                s_centro=0.0, zona_extremo=0.0, fy=FY_DEFECTO, **_otros):
    """Nombre automático de una viga, en la unidad de sección: "Viga 40x70 5#8 sup 8#8 E#4@13", con las
    corridas de arriba si no son todas, los estribos en zonas ("E#4@10/20", con "zona 150" si la zona de
    extremos no es 2h), las ramas si no son 2 y el fy si no es Grado 60. s_centro y zona_extremo, como
    los guarda cc.concreto_viga (0 = uniforme y 2h)."""
    s = lambda x: formato.compacto(x, 'seccion')        # noqa: E731
    texto = f"Viga {s(b)}x{s(h)} {n}#{barra} sup {n_sup}#{barra_sup}"
    if n_corridas is not None and n_corridas < n_sup:
        texto += f" ({n_corridas} corridas)"
    if estribo:
        texto += f" E#{estribo}@{s(s_estribo)}"
        if s_centro and abs(s_centro - s_estribo) > 1e-9:
            texto += f"/{s(s_centro)}"
            if zona_extremo and abs(zona_extremo - 2 * h) > 1e-9:
                texto += f" zona {s(zona_extremo)}"
        if ramas != 2:
            texto += f" {ramas} ramas"
    if abs(fy - FY_DEFECTO) >= 1e-6 * FY_DEFECTO:
        texto += f" fy {formato.compacto(fy, 'esfuerzo')} {unidades.simbolo('esfuerzo')}"
    return texto


def _automatico(sec):
    """True si la sección tiene el nombre automático (el canónico, en cm)."""
    c = sec.concreto
    if c is not None and c.forma == "viga":
        return sec.nombre == cc.nombre_automatico(c)
    if c is not None and c.forma == "T":
        return sec.nombre == cc.nombre_seccion_T(c.b, c.h, c.bf, c.hf, c.nx, c.barra, c.fy, c.barra_sup, c.n_sup,
                                                 c.estribo, c.s_estribo)
    return (c is not None and c.forma == "rectangular"
            and sec.nombre == cc.nombre_seccion(c.b, c.h, c.nx, c.ny, c.barra, c.fy))


def nombre(obj, modelo=None):
    """Nombre para mostrar de un material o una sección, en las unidades vigentes.

    Con el modelo, si otra sección tiene las mismas medidas y refuerzo pero otro concreto, se agrega
    su f'c para distinguirlas: "Concreto 30x50 Nx3 Ny2 #6 (f'c 35 MPa)"."""
    if obj is None:
        return ""
    if isinstance(obj, Material):
        if obj.fc is not None and obj.nombre == cc.nombre_material(obj.fc):
            return nombre_concreto(obj.fc)
        if cc.es_acero(obj) and obj.nombre == cc.nombre_acero(obj.fy):
            return nombre_acero(obj.fy)
        return obj.nombre
    if not _automatico(obj):
        return obj.nombre
    c = obj.concreto
    if c.forma == "viga":
        texto = nombre_viga(c.b, c.h, c.nx, c.barra, c.n_sup, c.barra_sup, c.estribo, c.s_estribo, c.ramas,
                            c.n_corridas, c.s_centro, c.zona_extremo, c.fy)
    elif c.forma == "T":
        texto = nombre_T(c.b, c.h, c.bf, c.hf, c.nx, c.barra, c.fy, c.barra_sup, c.n_sup, c.estribo, c.s_estribo)
    else:
        texto = nombre_rectangular(c.b, c.h, c.nx, c.ny, c.barra, c.fy)
    if modelo is not None:
        gemelas = [s for s in modelo.secciones.values()
                   if s is not obj and s.nombre == obj.nombre and s.material != obj.material]
        mat = modelo.materiales.get(obj.material)
        if gemelas and mat is not None:
            texto += f" ({fc_corto(mat.fc) if mat.fc is not None else mat.nombre})"
    return texto
