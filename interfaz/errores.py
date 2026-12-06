"""Los errores, también sin terminal.

Con el acceso directo (scripts/acceso_directo.py), frameS corre con pythonw, que no tiene terminal: sys.stdout y
sys.stderr son None. Un print no se ve y un error dentro de un botón tampoco (PySide6 lo pasa a sys.excepthook,
que lo escribiría en la terminal que no hay, y el programa sigue como si nada). Peor: configurar() llama a
sys.stdout.reconfigure, que con None falla y el programa ni abre. preparar() lo arregla, solo en ese caso:
- lo que se imprime va a registro.txt, en la carpeta de las preferencias (%APPDATA%\\Analisis3D). Se reescribe en
  cada arranque: así no crece sin fin y tiene solo lo de la última vez;
- un error no atrapado se escribe ahí y se muestra en un cuadro, con el detalle desplegable. El mismo error no se
  vuelve a mostrar (uno que se repite en cada redibujo sacaría un cuadro tras otro): queda en el registro;
- si el programa se cae dentro de VTK o de Qt (sin un error de Python), faulthandler deja el rastro en el registro.
Con python main.py no cambia nada: los errores salen en la terminal, como siempre.
"""
import faulthandler
import os
import sys
import traceback
from pathlib import Path

from configuracion import interfaz as ui

REGISTRO = "registro.txt"
_ruta = None            # la del registro, si preparar() lo abrió
_mostrados = set()      # los errores que ya salieron en un cuadro
_mostrando = False      # hay un cuadro abierto: un error dentro de él va solo al registro


def preparar(carpeta):
    """Sin terminal (pythonw), manda la salida a carpeta/registro.txt y muestra los errores en un cuadro. Con
    terminal no hace nada. Devuelve la ruta del registro, o None."""
    global _ruta
    if sys.stderr is not None:
        return None
    ruta = Path(carpeta) / REGISTRO
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        archivo = open(ruta, "w", encoding="utf-8", buffering=1)       # buffering=1: línea por línea
    except OSError:                                                     # sin registro, pero los cuadros salen igual
        ruta, archivo = None, open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stderr = archivo
    if ruta is not None:
        faulthandler.enable(archivo)
    _ruta = ruta
    sys.excepthook = _mostrar
    return ruta


def _mostrar(tipo, valor, rastro):
    """El sys.excepthook sin terminal: escribe el error en el registro y lo muestra en un cuadro."""
    global _mostrando
    detalle = "".join(traceback.format_exception(tipo, valor, rastro))
    print(detalle, file=sys.stderr, flush=True)
    if _mostrando or detalle in _mostrados or issubclass(tipo, KeyboardInterrupt):
        return
    _mostrados.add(detalle)
    mensaje = f"{tipo.__name__}: {valor}"
    donde = f"El detalle quedó en {_ruta}." if _ruta else "No se pudo escribir el registro."
    _mostrando = True
    try:
        cuadro(mensaje, f"{donde}\nSi el modelo quedó a medias, conviene guardarlo con otro nombre.", detalle)
    except Exception:                                   # el cuadro no debe tumbar el programa
        print(traceback.format_exc(), file=sys.stderr, flush=True)
    finally:
        _mostrando = False


def cuadro(mensaje, informacion, detalle):
    """El cuadro del error. Antes de que exista la QApplication (un error al arrancar), el de Windows."""
    from PySide6.QtWidgets import QApplication, QMessageBox
    if QApplication.instance() is None:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"{mensaje}\n\n{informacion}", ui.NOMBRE_PROGRAMA, 0x10)
        return
    caja = QMessageBox(QMessageBox.Critical, ui.NOMBRE_PROGRAMA, f"Ocurrió un error inesperado:\n{mensaje}")
    caja.setInformativeText(informacion)
    caja.setDetailedText(detalle)
    caja.exec()
