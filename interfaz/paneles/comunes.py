"""Piezas de los paneles: la barra de título propia, el menú que no se cierra y los árboles.

- TituloPanel: reemplaza la barra de título de un QDockWidget. El estilo Fusion dibuja la x de
  cerrar dentro de un recuadro; aquí es solo una x (nuestro ícono) que se sombrea al pasar el
  mouse. Los clics fuera del botón no se atienden aquí y pasan al panel, así que se sigue
  arrastrando por el título para moverlo de lado.
- MenuPersistente: un QMenu que, al marcar o desmarcar una opción activable (como los paneles del
  menú Ver), la cambia sin cerrarse. Así se pueden prender y apagar varias seguidas.
- BotonMenu: un botón que abre su menú con un clic y queda sombreado solo cuando el programa lo dice
  (el botón Cargas: sombreado mientras se ven las cargas).
- sin_tooltip: que un widget no muestre su tooltip (los botones de la barra inferior, pedido del usuario).
- ArbolLimpio: el árbol del explorador y de Definir. Qt, al darle el foco a un árbol, deja la
  primera fila como "actual" y la dibuja marcada aunque nadie la haya elegido; este árbol no toma
  el foco, así que eso no pasa. Además, un clic en el vacío o sobre la fila ya elegida la
  deselecciona (señal `vaciado`), y las carpetas no se eligen: un clic las abre o las cierra.
- CampoNumero: un número con su unidad al lado (como en Ftool), sin flechas y de ancho fijo. Es una
  caja de texto: deja escribir libremente y revisa el número al terminar.
- Lista: la lista desplegable de toda la interfaz. Se abre hacia abajo, la opción vigente va
  sombreada y no se puede elegir, y no se estira con el panel.
- ListaDosColumnas: una Lista que se despliega en dos columnas con título (la lista Combinación:
  Diseño y Servicio).
- a_la_izquierda: mete un control en una fila con un espacio que se estira a su derecha, para que
  dentro de una celda (un árbol, una rejilla) conserve su ancho.
- Desplegable: una sección que se abre y se cierra con un clic en su cabecera (▸/▾, el título y, a la
  derecha, un resumen en gris de lo que tiene adentro). Recuerda si estaba abierta por su clave: al pasar
  de una viga a otra quedan abiertas las mismas (la pestaña Diseño de una viga).
"""
import math

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QPushButton, QSizePolicy, QToolButton, QTreeWidget, QVBoxLayout, QWidget)

from configuracion import colores, formato, unidades
from configuracion import interfaz as ui
from interfaz.iconos import icono

TAMANO_X = 12                          # la x de cerrar, en píxeles


class TituloPanel(QWidget):
    def __init__(self, panel):
        super().__init__(panel)
        self.setObjectName("titulo_panel")
        self.setAttribute(Qt.WA_StyledBackground, True)     # para que la hoja de estilo le dé fondo
        fila = QHBoxLayout(self)
        fila.setContentsMargins(8, 3, 3, 3)
        self.texto = QLabel(panel.windowTitle())
        self.cerrar = QToolButton()
        self.cerrar.setObjectName("cerrar_panel")
        self.cerrar.setIcon(icono("cerrar"))
        self.cerrar.setIconSize(QSize(TAMANO_X, TAMANO_X))
        self.cerrar.setAutoRaise(True)
        self.cerrar.setToolTip("Cerrar (se vuelve a abrir desde Ver)")
        self.cerrar.clicked.connect(panel.close)
        fila.addWidget(self.texto, 1)
        fila.addWidget(self.cerrar)
        panel.windowTitleChanged.connect(self.texto.setText)


def poner_titulo(panel):
    """Le pone a un QDockWidget la barra de título propia."""
    panel.setTitleBarWidget(TituloPanel(panel))


class MenuPersistente(QMenu):
    """Menú que no se cierra al cambiar una opción activable."""

    def _cambiar(self):
        accion = self.activeAction()
        if accion is not None and accion.isEnabled() and accion.isCheckable():
            accion.trigger()
            return True
        return False

    def mouseReleaseEvent(self, evento):
        if self._cambiar():
            evento.accept()
            return
        super().mouseReleaseEvent(evento)

    def keyPressEvent(self, evento):
        if evento.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and self._cambiar():
            evento.accept()
            return
        super().keyPressEvent(evento)


class BotonMenu(QToolButton):
    """Botón que abre su menú con un clic (InstantPopup, como Etiquetas y Cargas de la barra inferior) y que
    puede quedar sombreado, como los botones activables. El sombreado lo pone solo el programa (setChecked):
    un clic abre el menú y nunca cambia el botón. Sin esto, si el menú se cerrara antes de soltar el botón del
    mouse, el clic llegaría al botón y lo cambiaría sin cambiar lo que muestra."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPopupMode(QToolButton.InstantPopup)
        self.setFocusPolicy(Qt.NoFocus)              # como los botones de las barras: Espacio no lo toca
        self.setCheckable(True)

    def nextCheckState(self):                      # noqa: N802 (nombre de Qt)
        """Un clic no cambia el sombreado."""


class _SinTooltip(QObject):
    """Filtro de eventos que se come el aviso de tooltip. Poner el tooltip vacío no basta: un botón de una
    QAction muestra el texto de la acción y Qt se lo vuelve a poner cada vez que la acción cambia."""

    def eventFilter(self, _objeto, evento):          # noqa: N802 (nombre de Qt)
        return evento.type() == QEvent.ToolTip


_filtro_sin_tooltip = None


def sin_tooltip(*widgets):
    """Que estos widgets no muestren tooltip al pasar el mouse."""
    global _filtro_sin_tooltip
    if _filtro_sin_tooltip is None:
        _filtro_sin_tooltip = _SinTooltip()
    for widget in widgets:
        if widget is not None:
            widget.installEventFilter(_filtro_sin_tooltip)


def carpeta(item):
    """Convierte un ítem en carpeta: se abre y se cierra, pero no se elige."""
    item.setFlags(Qt.ItemIsEnabled)
    return item


class ArbolLimpio(QTreeWidget):
    """Árbol sin fila "fantasma", que deselecciona con un clic en el vacío o en lo ya elegido."""
    vaciado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.NoFocus)          # sin foco: Qt no marca una fila por su cuenta
        self.setHeaderHidden(True)
        self.setIndentation(14)
        self.setUniformRowHeights(True)
        self.setExpandsOnDoubleClick(False)      # las carpetas se abren con un clic
        self.ajustar_iconos()

        self._atendido = False                   # este clic lo resolvió el árbol, no Qt

    def limpiar(self):
        """Nada elegido y ninguna fila actual."""
        self.clearSelection()
        self.selectionModel().clearCurrentIndex()

    def ajustar_iconos(self):
        """El tamaño de los íconos de las filas (ui.TAMANO_ICONO_ARBOL, de Configuración)."""
        self.setIconSize(QSize(ui.TAMANO_ICONO_ARBOL, ui.TAMANO_ICONO_ARBOL))

    def focusInEvent(self, evento):
        """Si igual recibe el foco (por código), Qt no deja la primera fila marcada."""
        super().focusInEvent(evento)
        if not self.selectedItems():
            self.selectionModel().clearCurrentIndex()

    def _resuelto(self):
        self._atendido = True

    def mousePressEvent(self, evento):
        self._atendido = False
        if evento.button() != Qt.LeftButton:
            super().mousePressEvent(evento)
            return
        posicion = evento.position().toPoint()
        item = self.itemAt(posicion)
        if item is None:                                   # clic en el vacío
            self.limpiar()
            self.vaciado.emit()
            return self._resuelto()
        if posicion.x() < self.visualItemRect(item).left():
            super().mousePressEvent(evento)                # el "+" o "−": Qt abre o cierra
            return
        if not item.flags() & Qt.ItemIsSelectable:         # carpeta: un clic la abre o la cierra
            item.setExpanded(not item.isExpanded())
            return self._resuelto()
        if item.isSelected():                              # otro clic sobre lo elegido: se deselecciona
            self.limpiar()
            self.vaciado.emit()
            return self._resuelto()
        super().mousePressEvent(evento)

    def mouseReleaseEvent(self, evento):
        """Si el clic ya lo resolvió el árbol, Qt no debe "repetirlo" al soltar el botón: recordaría
        la fila del clic anterior y la volvería a elegir."""
        if self._atendido:
            self._atendido = False
            evento.accept()
            return
        super().mouseReleaseEvent(evento)


# ---------------------------------------------------------------- Listas desplegables
class Lista(QComboBox):
    """Lista desplegable, igual en toda la interfaz.

    - Se abre siempre hacia abajo, debajo de su caja. (Fusion la abriría encima, con la opción
      vigente sobre la caja; lo cambia una línea de la hoja de estilo, en tema.py.)
    - Desplegada, la opción vigente va sombreada y no se puede elegir: ya está elegida. Solo mientras
      está abierta: cerrada, la rueda y las flechas del teclado siguen pasando por todas.
    - No se estira con el panel: mide lo que su texto más largo, con tope
      (ui.ANCHO_MAXIMO_LISTA_PX), y se encoge si no cabe. Desplegada sí muestra los nombres
      completos. Con estirar=True llena el espacio que le den (las celdas de una tabla).
    """
    ANCHO_MINIMO_PX = 56

    def __init__(self, parent=None, estirar=False):
        super().__init__(parent)
        self.setMaxVisibleItems(30)
        if not estirar:
            self.setSizeAdjustPolicy(QComboBox.AdjustToContents)
            self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            self.setMinimumWidth(self.ANCHO_MINIMO_PX)
            self.setMaximumWidth(ui.ANCHO_MAXIMO_LISTA_PX)

    def _marcar_vigente(self, desplegada):
        """Sombrea y deshabilita la opción vigente (desplegada) o deja todas como estaban."""
        modelo = self.model()
        if not hasattr(modelo, "item"):
            return
        elegible = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        for i in range(self.count()):
            item = modelo.item(i)
            if desplegada and i == self.currentIndex():
                item.setFlags(item.flags() & ~elegible)
                item.setData(QColor(colores.INTERFAZ_SELECCION), Qt.BackgroundRole)
                item.setData(QColor(colores.INTERFAZ_TEXTO), Qt.ForegroundRole)   # deshabilitada, pero legible
            else:
                item.setFlags(item.flags() | elegible)
                item.setData(None, Qt.BackgroundRole)
                item.setData(None, Qt.ForegroundRole)

    def showPopup(self):                         # noqa: N802 (nombre de Qt)
        self._marcar_vigente(True)
        self.view().setMinimumWidth(self.view().sizeHintForColumn(0) + 28)   # los nombres completos
        super().showPopup()

    def hidePopup(self):                         # noqa: N802
        super().hidePopup()
        self._marcar_vigente(False)


COLUMNA = Qt.UserRole + 1                      # en qué columna de una ListaDosColumnas va cada opción


class ListaDosColumnas(Lista):
    """Una Lista que, al desplegarse, muestra sus opciones en dos columnas con título (la lista
    Combinación: Diseño y Servicio).

    Por fuera es una Lista como las demás: la misma caja, los mismos datos y las mismas señales
    (currentData, findData, setCurrentIndex, currentIndexChanged), así que quien la usa no cambia.
    Solo cambia lo que se despliega: en vez de la lista de Qt, una ventana emergente con dos listas
    lado a lado, abierta hacia abajo, con la opción vigente sombreada y sin poder elegirse (como en
    Lista). Cada opción dice su columna con agregar(texto, dato, columna, ayuda)."""

    MAXIMO_FILAS = 24                          # más que esto, la columna lleva barra de desplazamiento

    def __init__(self, titulos, parent=None):
        super().__init__(parent)
        self.titulos = tuple(titulos)
        self._ventana = None

    def agregar(self, texto, dato, columna, ayuda=None):
        """Agrega una opción en la columna 0 o 1, con su tooltip."""
        self.addItem(texto, dato)
        i = self.count() - 1
        self.setItemData(i, columna, COLUMNA)
        if ayuda:
            self.setItemData(i, ayuda, Qt.ToolTipRole)

    def _columna(self, numero):
        """La lista de una columna, con sus opciones (cada una recuerda su posición en la Lista)."""
        lista = QListWidget()
        lista.setFrameShape(QFrame.NoFrame)
        lista.setFocusPolicy(Qt.NoFocus)
        lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for i in range(self.count()):
            if (self.itemData(i, COLUMNA) or 0) != numero:
                continue
            item = QListWidgetItem(self.itemText(i))
            item.setData(Qt.UserRole, i)
            item.setToolTip(self.itemData(i, Qt.ToolTipRole) or "")
            if i == self.currentIndex():                         # la vigente: sombreada, no se elige
                item.setFlags(Qt.NoItemFlags)
                item.setBackground(QColor(colores.INTERFAZ_SELECCION))
                item.setForeground(QColor(colores.INTERFAZ_TEXTO))
            lista.addItem(item)
        lista.itemClicked.connect(self._elegir)
        filas = max(1, min(lista.count(), self.MAXIMO_FILAS))
        alto_fila = lista.sizeHintForRow(0) if lista.count() else self.fontMetrics().height() + 6
        lista.setFixedHeight(filas * alto_fila + 4)
        lista.setMinimumWidth(lista.sizeHintForColumn(0) + 28 if lista.count() else 80)
        return lista

    def showPopup(self):                         # noqa: N802 (nombre de Qt)
        self.hidePopup()
        ventana = QFrame(self, Qt.Popup)
        ventana.setAttribute(Qt.WA_DeleteOnClose)
        # El clic que la cierra (fuera de ella) no se repite: si fue sobre la caja, no la vuelve a abrir
        ventana.setAttribute(Qt.WA_NoMouseReplay)
        ventana.setObjectName("lista_dos_columnas")
        ventana.setFrameShape(QFrame.Box)
        fila = QHBoxLayout(ventana)
        fila.setContentsMargins(1, 1, 1, 1)
        fila.setSpacing(0)
        for numero, titulo in enumerate(self.titulos):
            if numero:
                separador = QFrame()
                separador.setFrameShape(QFrame.VLine)
                separador.setStyleSheet(f"color: {colores.INTERFAZ_BORDE};")
                fila.addWidget(separador)
            columna = QVBoxLayout()
            columna.setSpacing(0)
            etiqueta = QLabel(f"<b>{titulo}</b>")
            etiqueta.setContentsMargins(8, 4, 8, 4)
            columna.addWidget(etiqueta)
            columna.addWidget(self._columna(numero))
            columna.addStretch(1)
            fila.addLayout(columna)
        ventana.destroyed.connect(lambda *_, v=ventana: self._ventana is v and setattr(self, "_ventana", None))
        ventana.move(self.mapToGlobal(QPoint(0, self.height())))
        self._ventana = ventana
        ventana.show()

    def hidePopup(self):                         # noqa: N802
        if self._ventana is not None:
            ventana, self._ventana = self._ventana, None
            ventana.close()

    def _elegir(self, item):
        i = item.data(Qt.UserRole)
        self.hidePopup()
        if i is not None and i != self.currentIndex():
            self.setCurrentIndex(i)
            self.activated.emit(i)


def a_la_izquierda(control):
    """El control con un espacio que se estira a su derecha. Dentro de una celda de un árbol, Qt le
    da al control todo el ancho de la celda; así el que crece es el espacio y el control no."""
    caja = QWidget()
    fila = QHBoxLayout(caja)
    fila.setContentsMargins(0, 0, 0, 0)
    fila.addWidget(control)
    fila.addStretch(1)
    return caja


# ---------------------------------------------------------------- Campos numéricos
class _Caja(QLineEdit):
    """La caja de texto de un CampoNumero.

    - Al entrar (con un clic o con Tab) queda todo seleccionado: lo que se escriba reemplaza el
      valor. Después de escribir o de un primer clic, otro clic pone el cursor donde se quiera.
    - Enter confirma el número, lo deja seleccionado y se queda ahí: no pasa al botón por defecto de
      la ventana (si no, escribir un número y presionar Enter cerraría el diálogo)."""

    def __init__(self):
        super().__init__()
        self._primer_clic = False            # el primer clic después de entrar selecciona todo

    def focusInEvent(self, evento):
        super().focusInEvent(evento)
        self._primer_clic = True
        if evento.reason() != Qt.MouseFocusReason:
            self.selectAll()                 # con un clic se selecciona al soltar (el clic deselecciona)

    def mouseReleaseEvent(self, evento):
        super().mouseReleaseEvent(evento)
        if self._primer_clic:
            self._primer_clic = False
            if not self.hasSelectedText():   # si arrastró para elegir una parte, se respeta
                self.selectAll()

    def keyPressEvent(self, evento):
        super().keyPressEvent(evento)
        self._primer_clic = False            # ya está escribiendo: un clic pone el cursor
        if evento.key() in (Qt.Key_Return, Qt.Key_Enter):
            evento.accept()
            self.selectAll()


class CampoNumero(QWidget):
    """Un número con la unidad al lado, sin flechas y de ancho fijo (no se estira con el panel).

    Es una caja de texto, no un QSpinBox: un QSpinBox rechaza cada tecla que deja el texto fuera del
    rango o con decimales de más (con "3" y máximo 8 no deja escribir "32"; con "1.000" no deja
    agregar cifras), y sin flechas parece que el campo no deja escribir. Aquí se escribe libremente
    y el número se revisa después:
    - mientras se escribe, el texto va en gris si todavía no es un número dentro del rango; cuando lo
      es, va en negro, el campo toma ese valor y emite `cambiado` (para las vistas previas);
    - al terminar (Enter o salir del campo) emite `terminado`: se acepta coma o punto, un número
      fuera del rango se lleva al límite, y si no es un número vuelve el valor anterior.

    Valores:
    - con `magnitud` ("longitud", "seccion", "fuerza", "peso_unitario"...), se muestra en la unidad
      de pantalla y valor()/poner() trabajan en unidades INTERNAS;
    - recuerda el valor exacto que se le puso: si el usuario no lo cambia, valor() devuelve ese
      mismo número, sin el redondeo de los decimales de pantalla. Si las unidades cambian, valor()
      sigue siendo correcto y actualizar_unidades() lo vuelve a mostrar en las nuevas;
    - sin magnitud, `unidad` es un texto fijo ("°") o nada (Nx, Ny); entero=True solo acepta enteros;
    - `cifras`: ancho de la caja en cifras, si conviene otro que el normal (CIFRAS).
    """
    cambiado = Signal()
    terminado = Signal()

    CIFRAS = 11                              # ancho de la caja, en cifras

    def __init__(self, magnitud=None, minimo=-1e9, maximo=1e9, decimales=None, entero=False, unidad="",
                 cifras=None, parent=None):
        super().__init__(parent)
        self.magnitud, self.entero = magnitud, entero
        self._minimo, self._maximo, self._decimales = minimo, maximo, decimales
        self.caja = _Caja()
        self.caja.setFixedWidth(self.caja.fontMetrics().horizontalAdvance("0" * (cifras or self.CIFRAS)) + 14)
        self.unidad = QLabel(unidad)
        fila = QHBoxLayout(self)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(6)
        fila.addWidget(self.caja)
        fila.addWidget(self.unidad)
        fila.addStretch(1)
        self.setFocusProxy(self.caja)
        self._factor = 1.0
        self._valor = int(min(max(0, minimo), maximo)) if entero else float(min(max(0.0, minimo), maximo))
        self._valor_escrito = self._valor    # el valor que tenía cuando el programa escribió el texto
        self._editado = False                # el usuario cambió el texto desde entonces
        self.caja.textEdited.connect(self._al_escribir)
        self.caja.editingFinished.connect(self._al_terminar)
        self._preparar()
        self._escribir()

    # ---------- Unidades y texto ----------
    def _preparar(self):
        """Factor y símbolo de la unidad de pantalla vigente."""
        self._factor = unidades.factor(self.magnitud) if self.magnitud else 1.0
        if self.magnitud:
            self.unidad.setText(unidades.simbolo(self.magnitud))

    def _cifras(self):
        if self._decimales is not None:
            return self._decimales
        return max(2, formato.decimales(self.magnitud)) if self.magnitud else 2

    def _escribir(self):
        """Pone en la caja el valor vigente, con su formato."""
        if self.entero:
            texto = str(int(self._valor))
        else:
            texto = formato.numero(self._valor / self._factor, self._cifras())
        self.caja.setText(texto)             # setText no emite textEdited
        self.caja.setCursorPosition(0)       # si no cabe, se ve el principio del número
        self._valor_escrito = self._valor
        self._editado = False
        self._pintar(True)

    def _pintar(self, valido):
        """Negro si lo escrito ya es un valor válido; gris mientras no lo es."""
        paleta = self.caja.palette()
        color = QColor(colores.INTERFAZ_TEXTO if valido else colores.INTERFAZ_DESHABILITADO)
        for grupo in (QPalette.Active, QPalette.Inactive):
            paleta.setColor(grupo, QPalette.Text, color)
        self.caja.setPalette(paleta)

    def _leer(self, texto):
        """El número escrito, en unidades internas (int si es entero); None si no es un número."""
        try:
            numero = float(texto.strip().replace(",", "."))
        except ValueError:
            return None
        if not math.isfinite(numero):
            return None
        if self.entero:
            return int(round(numero)) if abs(numero - round(numero)) < 1e-9 else None
        return numero * self._factor

    def _en_rango(self, valor):
        holgura = 0 if self.entero else 1e-9 * max(1.0, abs(valor))
        return self._minimo - holgura <= valor <= self._maximo + holgura

    # ---------- Lo que hace el usuario ----------
    def _al_escribir(self, texto):
        self._editado = True
        valor = self._leer(texto)
        valido = valor is not None and self._en_rango(valor)
        self._pintar(valido)
        if valido and valor != self._valor:
            self._valor = valor
            self.cambiado.emit()

    def _al_terminar(self):
        if self._editado:
            valor = self._leer(self.caja.text())
            if valor is None:
                valor = self._valor_escrito  # no es un número: vuelve el valor que había antes de escribir
            else:
                valor = min(max(valor, self._minimo), self._maximo)      # al rango
                if self.entero:
                    valor = int(valor)
            cambio = valor != self._valor
            self._valor = valor
            self._escribir()                 # con su formato
            if cambio:
                self.cambiado.emit()
        self.terminado.emit()

    # ---------- Para el programa ----------
    def valor(self):
        """Valor en unidades internas (int si es entero)."""
        return self._valor

    def poner(self, valor):
        """Pone un valor en unidades internas, sin emitir `cambiado`."""
        self._valor = int(valor) if self.entero else float(valor)
        self._escribir()

    def actualizar_unidades(self):
        """Vuelve a mostrar el mismo valor en las unidades (y con los decimales) vigentes. Si el
        usuario está a mitad de escribir en este campo, no se le cambia el texto."""
        self._preparar()
        if not (self._editado and self.caja.hasFocus()):
            self._escribir()


class Desplegable(QWidget):
    """Una sección que se despliega: la cabecera (▸ o ▾, el título y un resumen a la derecha) y el cuerpo, que
    se muestra o se esconde con un clic en la cabecera. `cuerpo` es el QWidget donde va el contenido. Las
    abiertas se recuerdan por su clave (ABIERTOS), mientras dure el programa."""
    ABIERTOS = {}                              # clave -> True si quedó abierta
    abierto_cambiado = Signal(bool)

    def __init__(self, titulo, clave=None, abierto=False, parent=None):
        super().__init__(parent)
        self.clave = clave or titulo
        self.cabecera = QPushButton()
        self.cabecera.setCheckable(True)
        self.cabecera.setFlat(True)
        self.cabecera.setCursor(Qt.PointingHandCursor)
        self.cabecera.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.cabecera.setStyleSheet(
            "QPushButton { text-align: left; font-weight: bold; border: none; padding: 4px 2px; background: transparent; }"
            f"QPushButton:hover {{ background: {colores.INTERFAZ_HOVER}; }}")
        self.titulo = titulo
        self.resumen = QLabel()
        self.resumen.setTextFormat(Qt.RichText)
        self.resumen.setStyleSheet(f"color: {colores.INTERFAZ_TEXTO_SECUNDARIO};")
        self.resumen.setAttribute(Qt.WA_TransparentForMouseEvents)
        fila = QHBoxLayout()
        fila.setContentsMargins(0, 0, 4, 0)
        fila.setSpacing(4)
        fila.addWidget(self.cabecera, 1)
        fila.addWidget(self.resumen)
        linea = QFrame()
        linea.setFrameShape(QFrame.HLine)
        linea.setFrameShadow(QFrame.Plain)
        linea.setStyleSheet(f"color: {colores.INTERFAZ_BORDE};")
        self.cuerpo = QWidget()
        caja = QVBoxLayout(self)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(0)
        caja.addLayout(fila)
        caja.addWidget(self.cuerpo)
        caja.addWidget(linea)
        self.cabecera.toggled.connect(self._cambiar)
        self.cabecera.setChecked(Desplegable.ABIERTOS.get(self.clave, abierto))
        self._cambiar(self.cabecera.isChecked())

    def _cambiar(self, abierto):
        self.cabecera.setText(("▾  " if abierto else "▸  ") + self.titulo)
        self.cuerpo.setVisible(abierto)
        Desplegable.ABIERTOS[self.clave] = abierto
        self.abierto_cambiado.emit(abierto)

    def abierto(self):
        return self.cabecera.isChecked()

    def abrir(self, abierto=True):
        self.cabecera.setChecked(abierto)

    def poner_resumen(self, texto):
        """El resumen de la cabecera (texto con formato), en gris."""
        self.resumen.setText(texto)
