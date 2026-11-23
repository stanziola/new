"""Indicador de carga: un anillo gris que gira mientras se calcula algo que tarda (decisión del usuario,
noviembre de 2026: "es un anillo y ya").

- Anillo: un arco que gira sobre una pista tenue, en los grises de la interfaz y con los extremos redondeados.
  El arco se alarga y se acorta mientras gira; el ángulo sale del reloj, no de los cuadros, así que gira
  parejo aunque se salte alguno.
- Indicador: el anillo con el texto de lo que se hace ("Analizando…"). La ventana del modelo pone uno en la
  barra de estado, abajo a la izquierda, y la pantalla de inicio otro al centro (mientras carga el 3D).
- ejecutar(funcion, *args, mensaje=…): corre la función en otro hilo y espera a que termine sin congelar la
  ventana: el anillo gira y la ventana se redibuja, pero los clics, las teclas y cerrar se ignoran mientras
  tanto (así nadie cambia el modelo a medio cálculo). El anillo aparece solo si tarda más de
  ui.RETARDO_OCUPADO_MS y, una vez a la vista, se queda al menos ui.MINIMO_OCUPADO_MS: lo rápido no parpadea
  (límites de respuesta de Nielsen: hasta 0.1 s se siente instantáneo; más de 1 s hay que avisar). Devuelve lo
  que devuelva la función, o vuelve a lanzar su excepción en el hilo de la ventana.
- Solo para cálculos puros: Qt y VTK no se usan fuera del hilo de la ventana. Por eso el redibujo 3D no anima
  el anillo (se hace en ese hilo): mientras dura, queda el cursor de espera.
- Sin un indicador registrado (pruebas, ventanas sueltas) o si ya hay un cálculo en curso, la función corre
  directo, con el cursor de espera.
"""
import math
import threading
import time

from PySide6.QtCore import QEvent, QEventLoop, QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from configuracion import colores
from configuracion import interfaz as ui

VUELTAS_POR_SEGUNDO = 1.1             # lo que gira el anillo
PULSOS_POR_SEGUNDO = 0.6              # lo que tarda el arco en alargarse y acortarse
ARCO = (40.0, 250.0)                  # grados: el arco más corto y el más largo
# Lo que se ignora mientras se calcula: lo que hace el usuario (y cerrar una ventana)
ENTRADAS = {QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick, QEvent.KeyPress,
            QEvent.KeyRelease, QEvent.Wheel, QEvent.ContextMenu, QEvent.Close, QEvent.Shortcut,
            QEvent.ShortcutOverride}


class Anillo(QWidget):
    """El anillo que gira. Se dibuja con QPainter, como los íconos (sin imágenes)."""

    def __init__(self, lado=None, parent=None):
        super().__init__(parent)
        self.setFixedSize(lado or ui.TAMANO_ANILLO_PX, lado or ui.TAMANO_ANILLO_PX)
        self._inicio = time.perf_counter()
        self._reloj = QTimer(self)
        self._reloj.setInterval(16)                    # ~60 cuadros por segundo
        self._reloj.timeout.connect(self.update)

    def iniciar(self):
        self._inicio = time.perf_counter()
        self._reloj.start()

    def detener(self):
        self._reloj.stop()

    def girando(self):
        return self._reloj.isActive()

    def paintEvent(self, _evento):                   # noqa: N802 (nombre de Qt)
        t = time.perf_counter() - self._inicio
        lado = min(self.width(), self.height())
        grosor = max(1.5, lado / 8)
        caja = QRectF(grosor / 2 + 0.5, grosor / 2 + 0.5, lado - grosor - 1, lado - grosor - 1)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(colores.INTERFAZ_BORDE), grosor))
        p.drawEllipse(caja)                            # la pista
        corto, largo = ARCO
        arco = corto + (largo - corto) * (0.5 - 0.5 * math.cos(2 * math.pi * PULSOS_POR_SEGUNDO * t))
        inicio = -360.0 * VUELTAS_POR_SEGUNDO * t      # en Qt los ángulos positivos van contra el reloj
        p.setPen(QPen(QColor(colores.INTERFAZ_TEXTO), grosor, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(caja, int(inicio * 16), int(-arco * 16))
        p.end()


class Indicador(QWidget):
    """El anillo con el texto de lo que se hace. Escondido mientras no se usa.

    centrar_en: un widget hermano (del mismo padre) sobre cuyo centro flota el indicador al aparecer, en un
    recuadro blanco con borde gris (el de la pantalla de inicio); sin él, va en su lugar (la barra de estado)."""

    def __init__(self, lado=None, parent=None, vertical=False, centrar_en=None):
        super().__init__(parent)
        self._centrar_en = centrar_en
        fila = QVBoxLayout(self) if vertical else QHBoxLayout(self)
        fila.setContentsMargins(6, 0, 10, 0)
        fila.setSpacing(8 if vertical else 6)
        if centrar_en is not None:
            self.setObjectName("indicador_flotante")
            self.setAttribute(Qt.WA_StyledBackground, True)
            fila.setContentsMargins(28, 20, 28, 18)
        self.anillo = Anillo(lado)
        self.texto = QLabel()
        fila.addWidget(self.anillo, 0, Qt.AlignHCenter if vertical else Qt.AlignVCenter)
        fila.addWidget(self.texto, 0, Qt.AlignHCenter if vertical else Qt.AlignVCenter)
        self._ocultar = QTimer(self)
        self._ocultar.setSingleShot(True)
        self._ocultar.timeout.connect(self.ocultar)
        self.hide()

    def mostrar(self, mensaje):
        self._ocultar.stop()
        self.texto.setText(mensaje)
        self.anillo.iniciar()
        if self._centrar_en is not None:
            self.adjustSize()
            centro = self._centrar_en.geometry().center()
            self.move(centro.x() - self.width() // 2, centro.y() - self.height() // 2)
        self.show()
        self.raise_()

    def ocultar(self):
        self._ocultar.stop()
        self.anillo.detener()
        self.hide()

    def ocultar_en(self, ms):
        """Lo esconde dentro de ms (si en ese rato empieza otro cálculo, sigue a la vista)."""
        if ms <= 0:
            self.ocultar()
        else:
            self._ocultar.start(int(ms))


class _Bloqueo(QObject):
    """Filtro de eventos de toda la aplicación: mientras se calcula, se ignoran clics, teclas y cerrar."""

    def eventFilter(self, _objeto, evento):          # noqa: N802
        return evento.type() in ENTRADAS


class _Aviso(QObject):
    """Avisa desde el hilo del cálculo que terminó (la señal cruza al hilo de la ventana)."""
    listo = Signal()


_registrado = None                    # el Indicador de la ventana del modelo (barra de estado)
_ocupado = False                      # hay un cálculo en curso


def registrar(indicador):
    """El indicador que usa ejecutar() cuando no se le da otro."""
    global _registrado
    _registrado = indicador


def ocupado():
    """True mientras corre un cálculo con ejecutar()."""
    return _ocupado


def ejecutar(funcion, *args, mensaje="Calculando…", indicador=None, **kwargs):
    """Corre funcion(*args, **kwargs) en otro hilo, con el anillo si tarda, y devuelve su resultado (ver el
    principio del módulo). indicador: dónde se ve (por defecto, el registrado)."""
    global _ocupado
    destino = indicador if indicador is not None else _registrado
    app = QApplication.instance()
    if destino is None or app is None or _ocupado:
        if app is not None:
            QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            return funcion(*args, **kwargs)
        finally:
            if app is not None:
                QApplication.restoreOverrideCursor()
    _ocupado = True
    resultado, error, visto = {}, {}, {}
    aviso = _Aviso()
    bucle = QEventLoop()
    aviso.listo.connect(bucle.quit)

    def trabajar():
        try:
            resultado["valor"] = funcion(*args, **kwargs)
        except BaseException as e:                    # noqa: BLE001 (se vuelve a lanzar en el hilo de la ventana)
            error["e"] = e
        finally:
            aviso.listo.emit()

    def mostrar():
        visto["desde"] = time.perf_counter()
        destino.mostrar(mensaje)

    bloqueo = _Bloqueo()
    app.installEventFilter(bloqueo)
    QApplication.setOverrideCursor(Qt.WaitCursor)
    reloj = QTimer()
    reloj.setSingleShot(True)
    reloj.timeout.connect(mostrar)
    reloj.start(ui.RETARDO_OCUPADO_MS)
    hilo = threading.Thread(target=trabajar, name="frameS: cálculo", daemon=True)
    try:
        hilo.start()
        bucle.exec()                                   # termina con la señal `listo` (aunque llegue antes)
        hilo.join()
    finally:
        reloj.stop()
        app.removeEventFilter(bloqueo)
        QApplication.restoreOverrideCursor()
        _ocupado = False
        if "desde" in visto:                           # a la vista al menos MINIMO_OCUPADO_MS
            destino.ocultar_en(ui.MINIMO_OCUPADO_MS - (time.perf_counter() - visto["desde"]) * 1000)
    if "e" in error:
        raise error["e"]
    return resultado.get("valor")
