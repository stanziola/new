"""Las miniaturas de las tarjetas (la previsualización 3D limpia de cada modelo): leerlas y mandarlas a dibujar.

- Las dibuja otro proceso, sin pantalla (previsualizar.py), que Generador lanza con QProcess: la pantalla de
  inicio no se congela y cada tarjeta se actualiza cuando su imagen está lista (señal lista).
- Una imagen está vencida si falta, si el archivo del modelo es más nuevo (se guardó después) o si se dibujó con
  otros colores (la firma que lleva adentro no es la vigente, previsualizar.firma): se vuelve a dibujar sola.
- Van en %APPDATA%/Analisis3D/previsualizaciones/ (recientes.Recientes.miniatura): el .json del modelo no cambia.
  Una imagen de 0 bytes es un modelo que no se pudo dibujar (vacío o dañado): la tarjeta queda con el ícono gris.
"""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal
from PySide6.QtGui import QImageReader, QPixmap

from interfaz.inicio.previsualizar import CLAVE_FIRMA, firma

RAIZ = Path(__file__).resolve().parents[2]       # desde aquí corre "python -m interfaz.inicio.previsualizar"
_guardadas = {}                                  # {ruta: (fecha del archivo, QPixmap)}


def vencida(fuente, destino):
    """True si la imagen destino falta, es más vieja que el archivo fuente del modelo o se dibujó con otro estilo
    (otros colores: su firma no es la vigente). Una de 0 bytes (el modelo no se pudo dibujar) no tiene firma: solo
    se rehace si el archivo cambia."""
    try:
        datos = Path(destino).stat()
        if datos.st_mtime < Path(fuente).stat().st_mtime:
            return True
    except OSError:
        return True
    return datos.st_size > 0 and QImageReader(str(destino)).text(CLAVE_FIRMA) != firma()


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
    if imagen.isNull():                          # también la de 0 bytes (no se pudo dibujar)
        return None
    _guardadas[ruta] = (fecha, imagen)
    return imagen


class Generador(QObject):
    """Dibuja las previsualizaciones en otro proceso, de a un lote. Lo que se pide mientras trabaja va al lote
    siguiente. Cada tarea: {"destino": png, y "fuente": .json o "funcion": "modulo:funcion"}."""
    lista = Signal(str)                          # el destino de una imagen terminada (o que no se pudo dibujar)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._proceso = None
        self._pendientes = {}                    # {destino: tarea}
        self._en_curso = set()
        self._resto = ""                         # lo leído del proceso que todavía no es una línea completa

    def pedir(self, tareas):
        for tarea in tareas:
            if tarea["destino"] not in self._en_curso:
                self._pendientes[tarea["destino"]] = tarea
        if self._proceso is None:
            self._lanzar()

    def trabajando(self):
        return self._proceso is not None

    def _lanzar(self):
        if not self._pendientes:
            return
        tareas = list(self._pendientes.values())
        self._pendientes = {}
        self._en_curso = {t["destino"] for t in tareas}
        self._resto = ""
        proceso = QProcess(self)
        proceso.setProgram(sys.executable)
        proceso.setArguments(["-m", "interfaz.inicio.previsualizar"])
        proceso.setWorkingDirectory(str(RAIZ))
        proceso.setStandardErrorFile(QProcess.nullDevice())   # sus avisos no van a la terminal del programa
        proceso.readyReadStandardOutput.connect(self._leer)
        proceso.finished.connect(self._terminado)
        self._proceso = proceso
        proceso.start()
        proceso.write(json.dumps(tareas).encode("utf-8"))      # Qt lo guarda hasta que el proceso arranque
        proceso.closeWriteChannel()

    def _leer(self):
        if self._proceso is None:
            return
        self._resto += self._proceso.readAllStandardOutput().data().decode("utf-8", "replace")
        *lineas, self._resto = self._resto.split("\n")
        for linea in lineas:
            partes = linea.rstrip("\r").split("\t")
            if len(partes) >= 2 and partes[0] in ("ok", "error"):
                self._en_curso.discard(partes[1])
                self.lista.emit(partes[1])

    def _terminado(self, *_):
        self._leer()
        proceso, self._proceso = self._proceso, None
        if proceso is not None:
            proceso.deleteLater()
        self._en_curso = set()
        self._lanzar()                           # lo que se pidió mientras trabajaba

    def detener(self):
        """Al cerrar el programa: nada más por dibujar y el proceso, si sigue, se termina."""
        self._pendientes = {}
        proceso, self._proceso = self._proceso, None
        if proceso is not None:
            proceso.finished.disconnect(self._terminado)
            proceso.kill()
            proceso.waitForFinished(2000)
