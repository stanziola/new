"""Las tarjetas de la pantalla de inicio, con el patrón Modelo/Vista de Qt.

Por qué Modelo/Vista (el patrón de Qt para listas y tablas):
- ModeloTarjetas guarda los datos (una Tarjeta por fila) y no sabe cómo se ven;
- FiltroTarjetas (un "proxy") se pone en medio: ordena (con los fijados primero) y esconde lo que no coincide
  con la búsqueda, sin tocar los datos;
- las vistas solo muestran lo que el filtro les da: VistaTarjetas en cuadrícula (DelegadoTarjeta pinta cada
  tarjeta) y VistaLista en columnas.
Así las dos vistas comparten los mismos datos, el mismo orden y la misma búsqueda: cambiar de una a otra no
recalcula nada. Un clic abre (como en Civil 3D); Enter también; Supr pide quitarla de la lista.
"""
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPoint, QRect, QSize, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QTextLayout, QTextOption
from PySide6.QtWidgets import QAbstractItemView, QFrame, QListView, QStyle, QStyledItemDelegate, QTreeView

from configuracion import colores, formato
from configuracion import interfaz as ui
from interfaz.iconos import icono
from interfaz.inicio import miniaturas

ROL_TARJETA = Qt.UserRole + 1          # la Tarjeta de la fila
ROL_DETALLE = Qt.UserRole + 2          # la segunda línea de la tarjeta (depende de la orden elegida)
COLUMNAS = ("Nombre", "Última apertura", "Modificado", "Tamaño", "Carpeta")
ORDEN_DE_COLUMNA = {0: "nombre", 1: "abierto", 2: "modificado", 3: "tamano"}
ICONO_PEQUENO = QSize(32, 24)          # miniatura en la vista de lista (4:3)
RELLENO = 12                           # margen del texto dentro de la tarjeta


@dataclass
class Tarjeta:
    clave: object                      # lo que se abre: la ruta, el Ejemplo o el documento
    nombre: str
    detalle: str | None = None         # 2.ª línea; None = la fecha de la orden elegida
    lugar: str = ""                    # abajo, con el ícono de carpeta; sin lugar, el detalle usa 2 líneas
    ayuda: str = ""                    # tooltip
    miniatura: Path | None = None
    icono: str = "portico"             # sin miniatura: este ícono, en gris
    fijado: bool = False
    existe: bool = True
    abierto: datetime | None = None
    modificado: datetime | None = None
    tamano: int | None = None
    carpeta: str = ""                  # la ruta de la carpeta (columna Carpeta)


def normal(texto):
    """Sin tildes y en minúsculas, para buscar: "DISEÑO" -> "diseno"."""
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).casefold()


def natural(texto):
    """Clave de orden "natural": "caso 2" va antes que "caso 10"."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", normal(texto))]


# ---------------------------------------------------------------- Datos
class ModeloTarjetas(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._tarjetas = []
        self.fecha = "abierto"         # qué fecha va en la tarjeta: "abierto" o "modificado"

    def poner(self, tarjetas):
        self.beginResetModel()
        self._tarjetas = list(tarjetas)
        self.endResetModel()

    def poner_fecha(self, fecha):
        if fecha != self.fecha:
            self.fecha = fecha
            if self._tarjetas:
                self.dataChanged.emit(self.index(0, 0), self.index(len(self._tarjetas) - 1, len(COLUMNAS) - 1))

    def rowCount(self, padre=QModelIndex()):                 # noqa: N802 (nombres de Qt)
        return 0 if padre.isValid() else len(self._tarjetas)

    def columnCount(self, padre=QModelIndex()):              # noqa: N802
        return 0 if padre.isValid() else len(COLUMNAS)

    def headerData(self, seccion, orientacion, rol=Qt.DisplayRole):   # noqa: N802
        if orientacion == Qt.Horizontal and rol == Qt.DisplayRole:
            return COLUMNAS[seccion]
        return None

    def detalle(self, t):
        if not t.existe:
            return "Archivo no encontrado"
        if t.detalle is not None:
            return t.detalle
        momento = t.modificado if self.fecha == "modificado" else t.abierto
        return formato.fecha_relativa(momento, datetime.now()) if momento else ""

    def data(self, indice, rol=Qt.DisplayRole):
        if not indice.isValid():
            return None
        t, columna = self._tarjetas[indice.row()], indice.column()
        if rol == ROL_TARJETA:
            return t
        if rol == ROL_DETALLE:
            return self.detalle(t)
        if rol == Qt.DisplayRole:
            if columna == 0:
                return t.nombre
            if columna == 1:
                return formato.fecha(t.abierto) if t.abierto else ""
            if columna == 2:
                return formato.fecha(t.modificado) if t.modificado else ("No se encontró" if not t.existe else "")
            if columna == 3:
                return formato.tamano_archivo(t.tamano) if t.tamano is not None else ""
            return t.carpeta
        if rol == Qt.ToolTipRole:
            return t.ayuda or None
        if rol == Qt.ForegroundRole and not t.existe:
            return QColor(colores.INTERFAZ_DESHABILITADO)
        if rol == Qt.FontRole and columna == 0 and t.fijado:
            fuente = QFont()
            fuente.setBold(True)
            return fuente
        if rol == Qt.DecorationRole and columna == 0:
            imagen = miniaturas.pixmap(t.miniatura)
            if imagen is not None:
                return QIcon(imagen)
            return icono(t.icono, colores.ICONO_DESHABILITADO)
        if rol == Qt.TextAlignmentRole and columna == 3:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None


class FiltroTarjetas(QSortFilterProxyModel):
    """Ordena por la orden elegida (con los fijados siempre primero) y deja solo lo que coincide con la
    búsqueda (sin tildes ni mayúsculas). El sentido lo maneja lessThan: Qt siempre ordena "ascendente"."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.orden = "abierto"
        self.descendente = True
        self.texto = ""

    def ordenar(self, orden, descendente):
        self.orden, self.descendente = orden, descendente
        self.invalidate()
        self.sort(0, Qt.AscendingOrder)

    def buscar(self, texto):
        self.texto = normal(texto.strip())
        self.invalidate()

    def filterAcceptsRow(self, fila, padre):                 # noqa: N802
        if not self.texto:
            return True
        t = self.sourceModel().index(fila, 0, padre).data(ROL_TARJETA)
        return self.texto in normal(t.nombre)

    def _valor(self, t):
        return natural(t.nombre) if self.orden == "nombre" else getattr(t, self.orden)

    def lessThan(self, a, b):                                # noqa: N802
        ta, tb = a.data(ROL_TARJETA), b.data(ROL_TARJETA)
        if ta.fijado != tb.fijado:
            return ta.fijado                                 # el fijado va antes
        va, vb = self._valor(ta), self._valor(tb)
        if (va is None) != (vb is None):
            return vb is None                                # sin dato (archivo que no está), al final
        if va is None or va == vb:
            return natural(ta.nombre) < natural(tb.nombre)
        return va > vb if self.descendente else va < vb


# ---------------------------------------------------------------- Cómo se pinta una tarjeta
def _lineas(p, fuente, texto, x, y, ancho, maximo, color):
    """Escribe texto en hasta `maximo` líneas de `ancho`: corta en los espacios (o dentro de una palabra
    larga, como "pano_8x8_un_tramo") y termina en "…" si no cabe. Devuelve la y de abajo."""
    metricas = QFontMetrics(fuente)
    disposicion = QTextLayout(texto, fuente)
    opcion = QTextOption()
    opcion.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    disposicion.setTextOption(opcion)
    disposicion.beginLayout()
    lineas = []
    while True:
        linea = disposicion.createLine()
        if not linea.isValid():
            break
        linea.setLineWidth(ancho)
        lineas.append((linea.textStart(), linea.textLength()))
    disposicion.endLayout()
    p.setFont(fuente)
    p.setPen(QColor(color))
    alto = metricas.height()
    for i, (inicio, largo) in enumerate(lineas[:maximo]):
        if i == maximo - 1 and len(lineas) > maximo:
            trozo = metricas.elidedText(texto[inicio:], Qt.ElideRight, ancho)
        else:
            trozo = texto[inicio:inicio + largo].rstrip()
        p.drawText(QRect(x, y, ancho, alto), Qt.AlignLeft | Qt.AlignVCenter, trozo)
        y += alto + 1
    return y


def fuente(base, pixeles, negrita=False):
    f = QFont(base)
    f.setPixelSize(pixeles)
    f.setBold(negrita)
    return f


class DelegadoTarjeta(QStyledItemDelegate):
    """Pinta una tarjeta: la miniatura arriba (o un ícono en gris), el nombre en negrita (2 líneas), la
    fecha o la descripción y, abajo, la carpeta. Bajo el mouse se sombrea; el fijado lleva una chincheta."""

    def sizeHint(self, opcion, indice):                      # noqa: N802
        return QSize(*ui.TARJETA)

    def paint(self, p, opcion, indice):
        t = indice.data(ROL_TARJETA)
        ancho, alto = ui.TARJETA
        r = QRect(0, 0, ancho, alto)
        r.moveCenter(opcion.rect.center())
        encima = bool(opcion.state & QStyle.State_MouseOver)
        elegida = bool(opcion.state & QStyle.State_Selected) and bool(opcion.state & QStyle.State_HasFocus)
        p.save()
        p.fillRect(r, QColor(colores.INTERFAZ_HOVER if encima else colores.INTERFAZ_FONDO))

        # La miniatura, o el ícono en gris
        franja = QRect(r.x() + 1, r.y() + 1, r.width() - 2, ui.ALTO_MINIATURA)
        imagen = miniaturas.pixmap(t.miniatura)
        if imagen is not None:
            p.fillRect(franja, QColor(colores.FONDO_VISTA))
            destino = QRect(QPoint(0, 0), imagen.size().scaled(franja.size(), Qt.KeepAspectRatio))
            destino.moveCenter(franja.center())
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawPixmap(destino, imagen)
        else:
            p.fillRect(franja, QColor(colores.INICIO_MINIATURA))
            caja = QRect(0, 0, 64, 64)
            caja.moveCenter(franja.center())
            icono(t.icono, colores.ICONO_DESHABILITADO).paint(p, caja)
        p.setPen(QPen(QColor(colores.INTERFAZ_BORDE), 1))
        p.drawLine(franja.left(), franja.bottom() + 1, franja.right(), franja.bottom() + 1)
        if t.fijado:
            caja = QRect(franja.right() - 25, franja.top() + 5, 20, 20)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(colores.INTERFAZ_ACTIVO_BORDE), 1))
            p.setBrush(QColor(colores.INTERFAZ_FONDO))
            p.drawEllipse(caja)
            p.setBrush(Qt.NoBrush)
            icono("chincheta").paint(p, caja.adjusted(3, 3, -3, -3))
            p.setRenderHint(QPainter.Antialiasing, False)

        # Los textos
        color = colores.INTERFAZ_TEXTO if t.existe else colores.INTERFAZ_DESHABILITADO
        x, w = r.x() + RELLENO, r.width() - 2 * RELLENO
        y = franja.bottom() + 12
        y = _lineas(p, fuente(opcion.font, ui.TAMANO_TEXTO_INICIO_PX, True), t.nombre, x, y, w, 2, color)
        detalle = indice.data(ROL_DETALLE) or ""
        _lineas(p, fuente(opcion.font, ui.TAMANO_DETALLE_INICIO_PX), detalle, x, y + 4, w,
                1 if t.lugar else 2, color if t.existe else colores.INTERFAZ_DESHABILITADO)
        if t.lugar:
            fila = QRect(x, r.bottom() - 30, w, 18)
            icono("carpeta", colores.INTERFAZ_DESHABILITADO).paint(p, QRect(fila.x(), fila.y() + 1, 16, 16))
            f = fuente(opcion.font, ui.TAMANO_DETALLE_INICIO_PX - 1)
            p.setFont(f)
            p.setPen(QColor(colores.INTERFAZ_DESHABILITADO))
            texto = QFontMetrics(f).elidedText(t.lugar, Qt.ElideRight, w - 22)
            p.drawText(fila.adjusted(22, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, texto)

        borde = colores.INTERFAZ_ACTIVO_BORDE if (encima or elegida) else colores.INTERFAZ_BORDE
        p.setPen(QPen(QColor(borde), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r.adjusted(0, 0, -1, -1))
        p.restore()


# ---------------------------------------------------------------- Las dos vistas
class _Atajos:
    """Lo común a las dos vistas: un clic abre, Enter abre, Supr pide quitar y el clic derecho pide el menú.
    Con el mouse sobre una tarjeta o una fila, el puntero es una mano (se puede hacer clic). Las señales
    (abrir, menu y suprimir) las declara cada vista: Qt solo las reconoce en una clase de Qt."""

    def _preparar(self):
        self.setMouseTracking(True)
        self.viewport().setAttribute(Qt.WA_Hover)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setFrameShape(QFrame.NoFrame)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda pos: self.menu.emit(self.indexAt(pos), self.viewport().mapToGlobal(pos)))
        self.clicked.connect(self.abrir)
        self.entered.connect(lambda _: self.viewport().setCursor(Qt.PointingHandCursor))
        self.viewportEntered.connect(lambda: self.viewport().unsetCursor())

    def _tecla(self, evento):
        """True si la atendió (Enter o Supr sobre la fila actual)."""
        actual = self.currentIndex()
        if actual.isValid() and evento.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.abrir.emit(actual)
            return True
        if actual.isValid() and evento.key() == Qt.Key_Delete:
            self.suprimir.emit(actual)
            return True
        return False


class VistaTarjetas(QListView, _Atajos):
    """Las tarjetas en cuadrícula, de izquierda a derecha y de arriba abajo, con su separación."""
    abrir = Signal(QModelIndex)
    menu = Signal(QModelIndex, QPoint)
    suprimir = Signal(QModelIndex)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("tarjetas_inicio")
        self.setViewMode(QListView.IconMode)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setFlow(QListView.LeftToRight)
        self.setWrapping(True)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        ancho, alto = ui.TARJETA
        self.setGridSize(QSize(ancho + ui.SEPARACION_TARJETAS, alto + ui.SEPARACION_TARJETAS))
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(30)
        self.setItemDelegate(DelegadoTarjeta(self))
        self._preparar()

    def keyPressEvent(self, evento):                         # noqa: N802
        if not self._tecla(evento):
            super().keyPressEvent(evento)


class VistaLista(QTreeView, _Atajos):
    """Las mismas tarjetas en columnas (Nombre, Última apertura, Modificado, Tamaño y Carpeta). Un clic en un
    título pide ordenar por esa columna (orden_pedido); el mismo título otra vez invierte el sentido."""
    abrir = Signal(QModelIndex)
    menu = Signal(QModelIndex, QPoint)
    suprimir = Signal(QModelIndex)
    orden_pedido = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("lista_inicio")
        self.setRootIsDecorated(False)
        self.setItemsExpandable(False)
        self.setUniformRowHeights(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setIconSize(ICONO_PEQUENO)
        self.setSortingEnabled(False)                        # el orden lo maneja FiltroTarjetas
        titulos = self.header()
        titulos.setSectionsClickable(True)
        titulos.setSortIndicatorShown(True)
        titulos.setStretchLastSection(True)
        titulos.sectionClicked.connect(self._titulo)
        self._preparar()

    def setModel(self, modelo):                              # noqa: N802
        super().setModel(modelo)
        for columna, ancho in enumerate((380, 290, 290, 90)):
            self.setColumnWidth(columna, ancho)

    def _titulo(self, columna):
        if columna in ORDEN_DE_COLUMNA:
            self.orden_pedido.emit(ORDEN_DE_COLUMNA[columna])

    def marcar_orden(self, orden, descendente):
        """La flecha del título de la columna por la que se ordena (o ninguna, si no es una columna)."""
        columna = next((c for c, o in ORDEN_DE_COLUMNA.items() if o == orden), -1)
        self.header().setSortIndicator(columna, Qt.DescendingOrder if descendente else Qt.AscendingOrder)

    def keyPressEvent(self, evento):                         # noqa: N802
        if not self._tecla(evento):
            super().keyPressEvent(evento)
