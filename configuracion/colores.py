"""Colores, todos en hexadecimal ("#rrggbb"), que entienden Qt y pyvista.

- La interfaz (íconos, barras, botones, menús, paneles) va solo en blanco, negro y grises.
- El dibujo 3D: nodos, barras y apoyos en gris; lo seleccionado, en gris oscuro; lo relacionado
  con lo seleccionado (y lo que está bajo el mouse), en un gris intermedio, más tenue. La
  previsualización usa el mismo gris normal, transparente. Las cargas, las reacciones, la
  deformada, los diagramas y el acero de refuerzo sí llevan color.
Para VTK, rgb() los pasa a (r, g, b).
"""
# ---------- Interfaz (solo grises) ----------
INTERFAZ_FONDO = "#ffffff"            # fondo de barras, menús y paneles
INTERFAZ_TEXTO = "#000000"
INTERFAZ_BORDE = "#dcdcdc"            # líneas divisorias
INTERFAZ_HOVER = "#efefef"            # botón bajo el mouse
INTERFAZ_ACTIVO = "#d9d9d9"           # botón activo (sombreado)
INTERFAZ_ACTIVO_BORDE = "#b3b3b3"
INTERFAZ_PRESIONADO = "#c8c8c8"
INTERFAZ_DESHABILITADO = "#a6a6a6"    # texto deshabilitado
INTERFAZ_TEXTO_SECUNDARIO = "#666666" # textos de ayuda: el resumen de un desplegable, lo necesario junto a un campo
INTERFAZ_PESTANA_INACTIVA = "#d2d2d2" # pestaña que no está elegida (más oscura: la elegida va en blanco)
INTERFAZ_SELECCION = "#b5b5b5"        # fila elegida en los árboles (explorador, Definir)
INTERFAZ_ENLAZADO = "#e3e3e3"         # filas relacionadas con lo elegido (más claras)
ICONO = "#000000"
ICONO_DESHABILITADO = "#b0b0b0"
INICIO_BARRA = "#f3f3f3"              # pantalla de inicio: barra lateral (la sección elegida va en blanco)
INICIO_MINIATURA = "#f7f7f7"          # pantalla de inicio: franja de las tarjetas sin miniatura
# Las dos excepciones de color de la interfaz (decisión del usuario), como el aviso rojo de Interacción:
CUMPLE = "#1e7e34"                    # comprobaciones de la vigueta que cumplen (verde)
NO_CUMPLE = "#c62828"                 # y las que no (rojo)

# ---------- Dibujo 3D (personalización base) ----------
FONDO_VISTA = "#e9e9e9"               # un gris claro (pedido del usuario: sobre blanco no se veían los ejes)
ELEMENTO = "#9a9a9a"                  # nodos, barras y apoyos, sin seleccionar
RESALTADO = "#707070"                 # lo relacionado con lo seleccionado y lo que está bajo el mouse
SELECCIONADO = "#333333"              # lo seleccionado: gris oscuro
SIN_ASIGNAR = "#bcbcbc"               # barras sin material o sección (un gris más claro)
ETIQUETA = "#000000"
REJILLA = "#b0b0b0"                   # líneas de los ejes: se ven sobre el fondo y siguen más claras que las barras
BURBUJA_EJE = "#ffffff"               # recuadro con el nombre de cada eje (como los globos de ETABS)
EJE_X = "#ff0000"                     # ejes X, Y y Z (fijos): los globales de la esquina y los locales
EJE_Y = "#2e8b57"                     # (x, y, z) de la barra seleccionada usan los mismos tres colores
EJE_Z = "#0000cd"
CARGA = "#c0392b"                     # cargas: flechas y sus líneas (translúcidas, ui.OPACIDAD_FLECHA_CARGA)
CORTE = "#16a34a"                     # el punto verde del corte del panel Diagrama, sobre la barra
REACCION = "#2e7d32"                  # flechas de las reacciones en los apoyos
ACERO = "#7a4a2a"                     # barras de refuerzo de columnas y vigas (se ven con el concreto transparente)
ACERO_BASTON = "#c0782f"              # los bastones (acero por partes) en el despiece de la pestaña Diseño
DEFORMADA = "#1f4e9c"                 # barras deformadas
DIAGRAMA_POSITIVO = "#5b9bd5"         # relleno de los diagramas: valores positivos (azul suave)
DIAGRAMA_NEGATIVO = "#e07b7b"         # y negativos (rojo suave)
DIAGRAMA_BORDE = "#303030"
INTERACCION_SUPERFICIE = "#c4c4c4"    # superficie de interacción 3D (translúcida)
INTERACCION_PUNTO = "#1f4e9c"         # puntos Pu–Mu de las combinaciones, en los diagramas de interacción
INTERACCION_ELEGIDO = "#c0392b"       # el punto elegido en la tabla
MEDICION = "#e67e00"                  # la cota de la herramienta Medir y sus marcas de snap
# Demanda/capacidad (D/C) de vigas y columnas, por bandas como en ETABS (límites en DC_LIMITES). Desde el
# 2026-12-10 se pintan en DEGRADADO (degradado_dc: las barras en 3D, a lo largo, su escala vertical y la curva
# D/C del panel Diagrama): cada color en el medio de su banda y, pasando de 1.0, el rojo sin mezclar
DC_1 = "#4fb3d9"                      # D/C < 0.5 (celeste)
DC_2 = "#43a047"                      # 0.5 a 0.7 (verde)
DC_3 = "#f2c400"                      # 0.7 a 0.9 (amarillo)
DC_4 = "#f57c00"                      # 0.9 a 1.0 (naranja)
DC_5 = "#d32f2f"                      # más de 1.0: no cumple (rojo)
DC_LIMITES = (0.5, 0.7, 0.9, 1.0)     # bordes de las bandas (fijos)
DC_ANCLAS = (0.25, 0.6, 0.8, 0.95)    # dónde va el color puro de DC_1 a DC_4 en el degradado (el medio de su banda)
DC_MAXIMO_ESCALA = 1.2                # tope de la escala vertical (de 1.0 a esto, rojo)

# ---------- Cubo de vistas ----------
CUBO_CARA = "#ffffff"
CUBO_RESALTADO = "#bebebe"            # cara, arista o esquina bajo el mouse
CUBO_BORDE = "#787878"


def colores_dc():
    """Los cinco colores de las bandas de D/C, de la menor a la mayor (los vigentes)."""
    return (DC_1, DC_2, DC_3, DC_4, DC_5)


def banda_dc(relacion):
    """Índice (0 a 4) de la banda de un D/C: < 0.5, 0.5–0.7, 0.7–0.9, 0.9–1.0 (1.0 cumple) y > 1.0."""
    if relacion > DC_LIMITES[-1] * (1 + 1e-9):
        return len(DC_LIMITES)
    return next((i for i, limite in enumerate(DC_LIMITES[:-1]) if relacion < limite), len(DC_LIMITES) - 1)


def color_dc(relacion):
    """El color de la banda de un D/C."""
    return colores_dc()[banda_dc(relacion)]


def degradado_dc(valores):
    """Los colores (n × 3, uint8) del degradado de D/C para cada valor: entre DC_1 y DC_4 se interpola en línea
    recta entre las anclas (DC_ANCLAS: hasta 0.25 es DC_1 y de 0.95 a 1.0, DC_4) y lo que pasa de 1.0 (no cumple)
    es DC_5, sin mezclar: el salto marca dónde deja de cumplir. Un NaN queda en DC_1."""
    import numpy as np
    v = np.nan_to_num(np.atleast_1d(np.asarray(valores, dtype=float)), nan=0.0)
    puntos = np.array([rgb(c) for c in colores_dc()[:4]], dtype=float)
    salida = np.column_stack([np.interp(v, DC_ANCLAS, puntos[:, k]) for k in range(3)])
    salida[v > DC_LIMITES[-1] * (1 + 1e-9)] = rgb(DC_5)
    return np.round(salida).astype(np.uint8)


def rgb(color):
    """'#4682b4' -> (70, 130, 180), para VTK."""
    c = color.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
