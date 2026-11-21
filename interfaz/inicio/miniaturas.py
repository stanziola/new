"""Miniaturas de los proyectos: una captura de la vista 3D para su tarjeta en la pantalla de inicio.

- La ventana del modelo las pide en el primer dibujo después de abrir un proyecto y al guardarlo
  (Ventana.capturar_miniatura). Como en Civil 3D, la miniatura es lo que se veía en ese momento.
- Sin el cubo de vistas ni los ejes de la esquina: sus renderers se apagan solo durante la captura.
- Se recorta al dibujo (lo que no es fondo, con un margen) y se completa con el fondo de la vista hasta 4:3,
  la forma de la franja de la tarjeta (168 × 126). Se guarda de ui.MINIATURA_PX, el doble, para que se vea
  nítida con la escala de Windows al 150 o 200 %.
- Van en %APPDATA%/Analisis3D/miniaturas/ (recientes.Recientes.miniatura): el .json del modelo no cambia.
"""
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap

from configuracion import colores
from configuracion import interfaz as ui

MARGEN = 0.06          # alrededor del dibujo, fracción de su lado mayor
TOLERANCIA = 10        # diferencia de color (0 a 255) desde la que un píxel ya no es fondo
_guardadas = {}        # {ruta: (fecha del archivo, QPixmap)}: no se vuelve a leer una imagen que no cambió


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


def guardar(imagen, destino):
    """Encuadra la imagen (numpy, alto × ancho × 3) con el fondo de la vista y la guarda como PNG en destino."""
    lienzo = np.ascontiguousarray(encuadrar(imagen, colores.rgb(colores.FONDO_VISTA)))
    alto, ancho = lienzo.shape[:2]
    qimagen = QImage(lienzo.data, ancho, alto, 3 * ancho, QImage.Format_RGB888).copy()
    qimagen = qimagen.scaled(*ui.MINIATURA_PX, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    return qimagen.save(str(destino), "PNG")


def _renderers_de_esquina(ventana):
    """Los renderers del cubo de vistas y de los ejes (cada uno vive en su propio recuadro de la vista)."""
    widgets = [getattr(getattr(ventana, "cubo", None), "widget", None),
               getattr(ventana.vista.renderer, "axes_widget", None)]
    return [w.GetRenderer() for w in widgets if w is not None and w.GetRenderer() is not None]


def capturar(ventana, destino):
    """Guarda en destino la miniatura de lo que muestra la vista 3D de la ventana. True si pudo (si VTK no
    puede capturar, por ejemplo con la ventana cerrándose, se queda sin miniatura: no es un error)."""
    ocultos = _renderers_de_esquina(ventana)
    try:
        for renderer in ocultos:
            renderer.DrawOff()
        ventana.vista.render()                     # screenshot lee lo último dibujado: hay que dibujar sin ellos
        imagen = ventana.vista.screenshot(None, return_img=True)
    except Exception:
        return False
    finally:
        for renderer in ocultos:
            renderer.DrawOn()
        try:
            ventana.vista.render()
        except Exception:
            pass
    try:
        return guardar(imagen, destino)
    except OSError:
        return False


def pixmap(ruta):
    """La miniatura guardada en ruta (QPixmap), o None si no hay. Queda en memoria hasta que el archivo cambie."""
    if ruta is None:
        return None
    ruta = Path(ruta)
    try:
        fecha = ruta.stat().st_mtime
    except OSError:
        _guardadas.pop(ruta, None)
        return None
    guardada = _guardadas.get(ruta)
    if guardada is not None and guardada[0] == fecha:
        return guardada[1]
    imagen = QPixmap(str(ruta))
    if imagen.isNull():
        return None
    _guardadas[ruta] = (fecha, imagen)
    return imagen
