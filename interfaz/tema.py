"""Tema de la interfaz: solo blanco, negro y grises.

El estilo nativo de Windows 11 pinta en azul (su color de acento, #0067c0) el botón activo, el foco
y las selecciones, aunque nuestros colores sean grises. Con el estilo Fusion, en cambio, manda la
paleta de colores de la aplicación: basta con dársela en grises. La hoja de estilo agrega el
sombreado de los botones (al pasar el mouse, activo y presionado) y el aspecto de los menús.
Los árboles (explorador y Propiedades) usan cuadritos "+" y "−" unidos por líneas punteadas, en vez
de flechas: los dibuja EstiloArbol, una capa sobre Fusion que solo cambia ese dibujo.
Pestañas: la elegida va en blanco, más alta y con una línea oscura arriba; las demás, en un gris
más oscuro y más bajas. Así se distingue en cuál se está, también sobre un fondo blanco.
Listas desplegables: "combobox-popup: 0" hace que se abran debajo de su caja (Fusion las abre
encima, con la opción vigente sobre la caja, y pueden salir hacia arriba).
Pantalla de inicio: la barra lateral en un gris claro (colores.INICIO_BARRA) y la sección elegida en blanco con
una línea oscura a la izquierda, como las pestañas. Arriba, el logo (logo()); todo el texto, en la letra de
siempre. icono_programa() da el ícono de las ventanas y de la barra de tareas. Los dos salen de interfaz/logo/,
que genera scripts/logo.py (no se editan a mano).
Se puede volver a llamar después de cambiar colores en Configuración.
"""
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QProxyStyle, QStyle, QStyleFactory

from configuracion import colores as c
from configuracion import interfaz as ui

LADO_CUADRITO = 9                     # cuadrito del "+" y el "−", en píxeles
CARPETA_LOGO = Path(__file__).resolve().parent / "logo"   # el logo y el ícono de frameS (scripts/logo.py)


class EstiloArbol(QProxyStyle):
    """Fusion, pero las ramas de los árboles con "+"/"−" y líneas punteadas en vez de flechas."""

    def drawPrimitive(self, elemento, opcion, p, widget=None):
        if elemento != QStyle.PE_IndicatorBranch:
            super().drawPrimitive(elemento, opcion, p, widget)
            return
        r, estado = opcion.rect, opcion.state
        cx, cy = r.center().x(), r.center().y()
        p.save()
        p.setPen(QPen(QColor(c.INTERFAZ_ACTIVO_BORDE), 1, Qt.DotLine))
        if estado & QStyle.State_Sibling:          # la línea sigue hacia el hermano de abajo
            p.drawLine(cx, r.top(), cx, r.bottom())
        elif estado & QStyle.State_Item:           # último de su grupo: la línea termina aquí
            p.drawLine(cx, r.top(), cx, cy)
        if estado & QStyle.State_Item:             # tramo horizontal hacia el texto
            p.drawLine(cx, cy, r.right(), cy)
        if estado & QStyle.State_Children:         # tiene hijos: cuadrito con "+" o "−"
            m = LADO_CUADRITO // 2
            caja = QRect(cx - m, cy - m, LADO_CUADRITO - 1, LADO_CUADRITO - 1)
            p.setPen(QPen(QColor(c.INTERFAZ_DESHABILITADO), 1))
            p.setBrush(QColor(c.INTERFAZ_FONDO))
            p.drawRect(caja)
            p.setPen(QPen(QColor(c.INTERFAZ_TEXTO), 1))
            p.drawLine(QPoint(cx - m + 2, cy), QPoint(cx + m - 2, cy))
            if not estado & QStyle.State_Open:
                p.drawLine(QPoint(cx, cy - m + 2), QPoint(cx, cy + m - 2))
        p.restore()


def _paleta():
    pal = QPalette()
    tonos = {
        QPalette.Window: c.INTERFAZ_FONDO,
        QPalette.WindowText: c.INTERFAZ_TEXTO,
        QPalette.Base: c.INTERFAZ_FONDO,
        QPalette.AlternateBase: c.INTERFAZ_HOVER,
        QPalette.Text: c.INTERFAZ_TEXTO,
        QPalette.PlaceholderText: c.INTERFAZ_DESHABILITADO,
        QPalette.Button: c.INTERFAZ_FONDO,
        QPalette.ButtonText: c.INTERFAZ_TEXTO,
        QPalette.BrightText: c.INTERFAZ_FONDO,
        QPalette.ToolTipBase: c.INTERFAZ_FONDO,
        QPalette.ToolTipText: c.INTERFAZ_TEXTO,
        QPalette.Highlight: c.INTERFAZ_ACTIVO,          # selecciones: gris claro, no azul
        QPalette.HighlightedText: c.INTERFAZ_TEXTO,
        QPalette.Accent: c.INTERFAZ_ACTIVO_BORDE,       # acento: gris, no azul
        QPalette.Link: c.INTERFAZ_TEXTO,
        QPalette.LinkVisited: c.INTERFAZ_TEXTO,
        QPalette.Light: c.INTERFAZ_FONDO,               # tonos que Fusion usa para relieves
        QPalette.Midlight: c.INTERFAZ_HOVER,
        QPalette.Mid: c.INTERFAZ_PRESIONADO,
        QPalette.Dark: c.INTERFAZ_ACTIVO_BORDE,
        QPalette.Shadow: c.INTERFAZ_DESHABILITADO,
    }
    for rol, color in tonos.items():
        pal.setColor(rol, QColor(color))
    for rol in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, rol, QColor(c.INTERFAZ_DESHABILITADO))
    return pal


def _hoja_de_estilo():
    return f"""
        QToolBar {{ background: {c.INTERFAZ_FONDO}; border: none; spacing: 2px; padding: 3px; }}
        QToolBar#herramientas {{ border-right: 1px solid {c.INTERFAZ_BORDE}; }}
        QToolBar#definir {{ border-bottom: 1px solid {c.INTERFAZ_BORDE}; }}
        QWidget#titulo_panel {{ background: {c.INTERFAZ_HOVER}; border-bottom: 1px solid {c.INTERFAZ_BORDE}; }}
        QToolButton#cerrar_panel {{ border: none; border-radius: 3px; padding: 2px; }}
        QToolButton#cerrar_panel:hover {{ background: {c.INTERFAZ_ACTIVO}; }}
        QTreeWidget {{ border: none; }}
        QTreeView::item {{ padding: 1px 0px; }}
        QTreeView::item:selected {{ background: {c.INTERFAZ_SELECCION}; color: {c.INTERFAZ_TEXTO}; }}
        QComboBox {{ combobox-popup: 0; }}
        QTabWidget::pane {{ border: none; border-top: 1px solid {c.INTERFAZ_ACTIVO_BORDE}; top: -1px; }}
        QTabBar::tab {{ background: {c.INTERFAZ_PESTANA_INACTIVA}; border: 1px solid {c.INTERFAZ_ACTIVO_BORDE};
                        border-top: 2px solid {c.INTERFAZ_PESTANA_INACTIVA}; padding: 4px 12px;
                        margin-top: 3px; margin-right: -1px; color: {c.INTERFAZ_TEXTO}; }}
        QTabBar::tab:!selected:hover {{ background: {c.INTERFAZ_HOVER}; border-top-color: {c.INTERFAZ_HOVER}; }}
        QTabBar::tab:selected {{ background: {c.INTERFAZ_FONDO}; margin-top: 0px;
                                 border-top: 2px solid {c.INTERFAZ_TEXTO};
                                 border-bottom-color: {c.INTERFAZ_FONDO}; }}
        QMainWindow::separator {{ background: {c.INTERFAZ_ACTIVO_BORDE};
                                  width: {ui.ANCHO_SEPARADOR}px; height: {ui.ANCHO_SEPARADOR}px; }}
        QMainWindow::separator:hover {{ background: {c.INTERFAZ_DESHABILITADO}; }}
        QToolBar#barra_comandos {{ border-top: 1px solid {c.INTERFAZ_BORDE}; spacing: 8px; }}
        QToolBar::separator:horizontal {{ background: {c.INTERFAZ_BORDE}; width: 1px; margin: 3px 5px; }}
        QToolBar::separator:vertical {{ background: {c.INTERFAZ_BORDE}; height: 1px; margin: 5px 3px; }}
        QToolButton {{ background: transparent; border: 1px solid transparent;
                       border-radius: 4px; padding: 3px; }}
        QToolButton:hover {{ background: {c.INTERFAZ_HOVER}; }}
        QToolButton:checked {{ background: {c.INTERFAZ_ACTIVO}; border-color: {c.INTERFAZ_ACTIVO_BORDE}; }}
        QToolButton:pressed {{ background: {c.INTERFAZ_PRESIONADO}; }}
        QToolButton:disabled {{ background: transparent; border-color: transparent; }}
        QToolButton[popupMode="2"] {{ padding-right: 11px; }}
        QToolButton::menu-indicator {{ subcontrol-origin: padding; subcontrol-position: right center; }}
        QStatusBar {{ background: {c.INTERFAZ_FONDO}; color: {c.INTERFAZ_TEXTO};
                      border-top: 1px solid {c.INTERFAZ_BORDE}; }}
        QStatusBar::item {{ border: none; }}
        QMenuBar {{ background: {c.INTERFAZ_FONDO}; border-bottom: 1px solid {c.INTERFAZ_BORDE}; }}
        QMenuBar::item {{ background: transparent; padding: 4px 10px; }}
        QMenuBar::item:selected {{ background: {c.INTERFAZ_HOVER}; }}
        QMenuBar::item:pressed {{ background: {c.INTERFAZ_ACTIVO}; }}
        QMenu {{ background: {c.INTERFAZ_FONDO}; border: 1px solid {c.INTERFAZ_ACTIVO_BORDE}; padding: 3px; }}
        QMenu::item {{ padding: 4px 28px 4px 16px; }}
        QMenu::item:selected {{ background: {c.INTERFAZ_ACTIVO}; color: {c.INTERFAZ_TEXTO}; }}
        QMenu::item:disabled {{ color: {c.INTERFAZ_DESHABILITADO}; }}
        QMenu::separator {{ height: 1px; background: {c.INTERFAZ_BORDE}; margin: 4px 8px; }}
        QLineEdit {{ background: {c.INTERFAZ_FONDO}; border: 1px solid {c.INTERFAZ_ACTIVO_BORDE};
                     border-radius: 3px; padding: 2px 4px; selection-background-color: {c.INTERFAZ_ACTIVO};
                     selection-color: {c.INTERFAZ_TEXTO}; }}
        QLineEdit:focus {{ border-color: {c.INTERFAZ_TEXTO}; }}
        QLineEdit:disabled {{ color: {c.INTERFAZ_DESHABILITADO}; border-color: {c.INTERFAZ_BORDE}; }}
        QToolTip {{ background: {c.INTERFAZ_FONDO}; color: {c.INTERFAZ_TEXTO};
                    border: 1px solid {c.INTERFAZ_ACTIVO_BORDE}; padding: 3px; }}
        QFrame#inicio_barra {{ background: {c.INICIO_BARRA}; border-right: 1px solid {c.INTERFAZ_BORDE}; }}
        /* Vistas del modelo en mosaico (Configuración → Interfaz): la activa, con un borde oscuro y su título */
        QFrame#vista_modelo[mosaico="true"] {{ border: 1px solid {c.INTERFAZ_ACTIVO_BORDE}; }}
        QFrame#vista_modelo[mosaico="true"][activa="true"] {{ border: 2px solid {c.INTERFAZ_TEXTO}; }}
        QLabel#titulo_vista {{ background: {c.INTERFAZ_FONDO}; padding: 1px 6px; }}
        QFrame#vista_modelo[activa="true"] QLabel#titulo_vista {{ font-weight: bold; }}
        QStackedWidget#inicio_principal {{ background: {c.INTERFAZ_FONDO}; }}
        QPushButton#seccion_inicio {{ text-align: left; padding-left: 21px; border: none;
                                      border-left: 3px solid transparent; background: transparent; }}
        QPushButton#seccion_inicio:hover:!checked {{ background: {c.INTERFAZ_HOVER}; }}
        QPushButton#seccion_inicio:checked {{ background: {c.INTERFAZ_FONDO}; border-left-color: {c.INTERFAZ_TEXTO}; }}
        QPushButton#boton_inicio {{ text-align: left; padding-left: 16px; background: {c.INTERFAZ_FONDO};
                                    border: 1px solid {c.INTERFAZ_ACTIVO_BORDE}; }}
        QToolButton#flecha_inicio {{ background: {c.INTERFAZ_FONDO}; border: 1px solid {c.INTERFAZ_ACTIVO_BORDE};
                                     border-left: none; border-radius: 0px; padding: 0px; }}
        QPushButton#boton_inicio:hover, QToolButton#flecha_inicio:hover {{ background: {c.INTERFAZ_HOVER}; }}
        QPushButton#boton_inicio:pressed, QToolButton#flecha_inicio:pressed {{ background: {c.INTERFAZ_PRESIONADO}; }}
        QListView#tarjetas_inicio, QTreeView#lista_inicio, QTextBrowser#lector_inicio {{
            border: none; background: {c.INTERFAZ_FONDO}; }}
        QTreeView#lista_inicio::item {{ padding: 4px 0px; }}
        QTreeView#lista_inicio::item:hover {{ background: {c.INTERFAZ_HOVER}; }}
        QWidget#indicador_flotante {{ background: {c.INTERFAZ_FONDO}; border: 1px solid {c.INTERFAZ_ACTIVO_BORDE};
                                      border-radius: 6px; }}
    """


def aplicar_tema(app):
    """Pone el tema en blanco y negro a toda la aplicación (y lo actualiza si cambian los colores)."""
    from interfaz import fuentes
    fuentes.instalar(app)                  # la letra Outfit en Qt, matplotlib y VTK (pedido del usuario, 2026-12-10)
    app.setStyle(EstiloArbol(QStyleFactory.create("Fusion")))
    app.setPalette(_paleta())
    app.setStyleSheet(_hoja_de_estilo())


def icono_programa():
    """El ícono de frameS (interfaz/logo/frameS.ico, de 16 a 256 px): ventanas, diálogos y barra de tareas."""
    return QIcon(str(CARPETA_LOGO / "frameS.ico"))


def logo(alto_px, escala=1.0):
    """El logo de frameS (interfaz/logo/frameS.svg) en un QPixmap de alto_px píxeles de alto, con fondo
    transparente. escala es la de la pantalla (devicePixelRatio, 1.5 con 150 %): se dibuja con esos píxeles de
    más y se ve nítido. Sin el archivo, devuelve un QPixmap vacío (y la etiqueta queda en blanco, sin error)."""
    renderer = QSvgRenderer(str(CARPETA_LOGO / "frameS.svg"))
    caja = renderer.viewBoxF()
    if not renderer.isValid() or caja.height() <= 0:
        return QPixmap()
    ancho, alto = round(alto_px * caja.width() / caja.height() * escala), round(alto_px * escala)
    imagen = QPixmap(ancho, alto)
    imagen.fill(Qt.transparent)
    pintor = QPainter(imagen)
    pintor.setRenderHint(QPainter.Antialiasing)
    renderer.render(pintor, QRectF(0, 0, ancho, alto))       # en píxeles de la pantalla
    pintor.end()
    imagen.setDevicePixelRatio(escala)
    return imagen
