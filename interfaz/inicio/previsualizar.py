"""Previsualizaciones 3D limpias de los modelos, para las tarjetas de la pantalla de inicio.

Corre como un proceso aparte, sin pantalla ni Qt (lo lanza miniaturas.Generador con QProcess):
    python -m interfaz.inicio.previsualizar        (lee las tareas en JSON por la entrada estándar)
Cada tarea es {"fuente": ruta del .json} o {"funcion": "modulo:funcion"} (un ejemplo armado con código), con
{"destino": ruta del .png}. Por cada una escribe una línea: "ok<TAB>destino" o "error<TAB>destino<TAB>motivo".

Por qué en otro proceso: dibujar un modelo tarda (importar PyVista, dibujar y armar la imagen). Así la pantalla de
inicio no se congela, y VTK dibuja sin ventana.

La imagen: el modelo como abre (isométrico), con la sección real, las losas y los apoyos, en el gris del
programa; sin números, puntos de nodo, acero, rejilla, cargas, cubo ni ejes. Se dibuja grande
(ui.TAMANO_RENDER_MINIATURA), se recorta al dibujo, se completa con el fondo hasta 4:3 y se reduce a
ui.MINIATURA_PX, que deja los bordes suaves. Un modelo vacío o un archivo que no se puede leer deja una imagen de
0 bytes: la tarjeta queda con el pórtico gris y no se vuelve a intentar hasta que el archivo cambie.
Cada PNG lleva adentro la firma del estilo (firma: los colores con que se dibujó): si cambian, se rehace.
"""
import importlib
import json
import os
import sys
from pathlib import Path

import numpy as np

from configuracion import colores
from configuracion import interfaz as ui

OCULTOS = ("etiquetas", "numeros_barras", "nodos", "acero", "acero_losas")   # no van en el 3D limpio
MARGEN = 0.06          # alrededor del dibujo, fracción de su lado mayor
TOLERANCIA = 10        # diferencia de color (0 a 255) desde la que un píxel ya no es fondo
CLAVE_FIRMA = "frameS-estilo"   # texto del PNG con la firma del estilo con que se dibujó
VERSION = 1            # se sube si cambia cómo se dibuja la previsualización: todas se rehacen


def firma():
    """Con qué se dibuja la previsualización: la versión y los colores que usa. Va dentro del PNG; si el usuario
    cambia esos colores (o el programa los cambia de base), las imágenes viejas quedan vencidas y se rehacen."""
    return f"{VERSION} {colores.FONDO_VISTA} {colores.ELEMENTO} {colores.SIN_ASIGNAR}"


def encuadrar(imagen, fondo, relacion=4 / 3, margen=MARGEN):
    """Recorta la imagen (alto × ancho × 3) a lo que no es fondo, le deja un margen y la completa con el fondo
    hasta la relación ancho/alto pedida, centrada. Si todo es fondo, usa la imagen entera."""
    img = np.asarray(imagen)[..., :3]
    fondo = np.array(fondo, dtype=np.int16)
    dibujo = np.abs(img.astype(np.int16) - fondo).max(axis=2) > TOLERANCIA
    filas, columnas = np.flatnonzero(dibujo.any(axis=1)), np.flatnonzero(dibujo.any(axis=0))
    if filas.size and columnas.size:
        img = img[filas[0]:filas[-1] + 1, columnas[0]:columnas[-1] + 1]
    alto, ancho = img.shape[:2]
    m = int(round(margen * max(alto, ancho)))
    alto_total, ancho_total = alto + 2 * m, ancho + 2 * m
    if ancho_total / alto_total < relacion:
        ancho_total = int(round(alto_total * relacion))
    else:
        alto_total = int(round(ancho_total / relacion))
    lienzo = np.empty((alto_total, ancho_total, 3), dtype=np.uint8)
    lienzo[:] = fondo.astype(np.uint8)
    y, x = (alto_total - alto) // 2, (ancho_total - ancho) // 2
    lienzo[y:y + alto, x:x + ancho] = img
    return lienzo


def modelo_de(tarea):
    """El modelo de una tarea: el .json de "fuente" o el que arma la función de "funcion"."""
    if tarea.get("funcion"):
        modulo, nombre = tarea["funcion"].split(":")
        return getattr(importlib.import_module(modulo), nombre)()
    from modelo import archivo
    return archivo.abrir(tarea["fuente"])[0]


def imagen(modelo):
    """El 3D limpio del modelo (numpy alto × ancho × 3, ya encuadrado en 4:3), o None si el modelo está vacío."""
    import pyvista as pv
    from interfaz.vista3d.dibujo import dibujar_modelo
    from interfaz.vista3d.losas import resumenes
    if not modelo.nodos:
        return None
    vista = pv.Plotter(off_screen=True, window_size=ui.TAMANO_RENDER_MINIATURA, lighting="three lights")
    try:
        vista.set_background(colores.FONDO_VISTA)
        losas = resumenes(modelo) if getattr(modelo, "losas", None) else None
        dibujado = dibujar_modelo(vista, modelo, seccion_real=True, losas=losas)
        for nombre in OCULTOS:
            actor = dibujado.actores.get(nombre)
            if actor is not None:
                actor.SetVisibility(False)
        vista.view_isometric()                     # como abre el modelo (Ventana.redibujar)
        vista.reset_camera()
        crudo = vista.screenshot(None, return_img=True)
    finally:
        vista.close()
    return encuadrar(crudo, colores.rgb(colores.FONDO_VISTA))


def guardar(lienzo, destino):
    """Reduce la imagen a ui.MINIATURA_PX y la guarda como PNG en destino (sin imagen, un archivo vacío), con la
    firma del estilo adentro (un texto del PNG). Se escribe en un temporal que después se renombra: quien la lea
    nunca ve una imagen a medias."""
    from PIL import Image, PngImagePlugin
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".tmp")
    if lienzo is None:
        temporal.write_bytes(b"")
    else:
        info = PngImagePlugin.PngInfo()
        info.add_text(CLAVE_FIRMA, firma())
        Image.fromarray(lienzo).resize(tuple(ui.MINIATURA_PX), Image.Resampling.LANCZOS).save(
            temporal, "PNG", pnginfo=info)
    os.replace(temporal, destino)


def main():
    from configuracion import preferencias
    preferencias.cargar()                          # con los colores que eligió el usuario
    sys.stdout.reconfigure(encoding="utf-8")
    tareas = json.loads(sys.stdin.buffer.read().decode("utf-8") or "[]")
    for tarea in tareas:
        destino = tarea["destino"]
        try:
            guardar(imagen(modelo_de(tarea)), destino)
            print(f"ok\t{destino}", flush=True)
        except Exception as e:                     # un archivo dañado no detiene a los demás
            try:
                guardar(None, destino)             # no se reintenta hasta que el archivo cambie
            except OSError:
                pass
            motivo = " ".join(str(e).split())
            print(f"error\t{destino}\t{motivo}", flush=True)


if __name__ == "__main__":
    main()
