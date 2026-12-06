"""La pantalla de inicio: el concepto de la de Civil 3D 2026, con la estética de frameS (blanco, negro y grises).

Distribución (las medidas salieron de una captura de Civil 3D):
- Barra lateral de ui.ANCHO_BARRA_INICIO en gris claro: el logo (interfaz/logo/frameS.svg), Abrir… ▾ y Nuevo ▾
  (BotonDividido) y las secciones Recientes, Ejemplos y Aprendizaje (la elegida en blanco, con una línea oscura
  a la izquierda, como las pestañas del programa).
- A la derecha, la sección elegida:
  - Recientes: lista o tarjetas, Ordenar por (Última apertura, Última modificación, Nombre o Tamaño) con su
    sentido (↓/↑), Buscar (sin importar tildes) y ⚙ (quitar los que no se encuentran, vaciar). Clic derecho:
    abrir, abrir como copia, abrir la ubicación, copiar la ruta, fijar y quitar de la lista (también Supr).
  - Ejemplos: los modelos de ejemplos/, que se abren como copia.
  - Aprendizaje: el plan de estudio y las notas de normas, con su lector.
Las tarjetas llevan la previsualización 3D limpia del modelo y solo su nombre (pedido del usuario); lo demás va en
el tooltip. Las previsualizaciones que faltan o quedaron viejas se dibujan en otro proceso (miniaturas.Generador)
y cada tarjeta se actualiza cuando la suya está lista.
La pantalla no sabe nada de la ventana del modelo: pide abrir o crear con señales, y las atiende
interfaz/aplicacion.py.
"""
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMenu, QMessageBox, QPushButton, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from configuracion import colores, formato
from configuracion import interfaz as ui
from interfaz.iconos import icono
from interfaz.inicio import aprendizaje, catalogo
from interfaz.inicio.aprendizaje import LectorMarkdown
from interfaz.inicio.miniaturas import Generador, vencida
from interfaz.inicio.tarjetas import (ROL_TARJETA, FiltroTarjetas, ModeloTarjetas, Tarjeta, VistaLista,
                                      VistaTarjetas, fuente)
from interfaz.ocupado import Indicador
from interfaz.paneles.comunes import Lista
from interfaz.tema import logo

ORDENES = (("Última apertura", "abierto"), ("Última modificación", "modificado"), ("Nombre", "nombre"),
           ("Tamaño", "tamano"))
SENTIDOS = {                     # el tooltip de ↓/↑: (descendente, ascendente)
    "abierto": ("Del más reciente al más antiguo", "Del más antiguo al más reciente"),
    "modificado": ("Del más reciente al más antiguo", "Del más antiguo al más reciente"),
    "nombre": ("De la Z a la A", "De la A a la Z"),
    "tamano": ("Del más grande al más pequeño", "Del más pequeño al más grande"),
}
RECIENTES, EJEMPLOS, APRENDIZAJE, LECTOR = range(4)
ARRIBA_BARRA = 54                # margen de arriba de la barra lateral (hasta el logo)
ARRIBA = 60                      # margen de arriba de las secciones (hasta su título)
ESPACIO_TITULO = 81              # del título de una sección a sus tarjetas (en Recientes ahí va su barra)
ALTO_BARRA = 30                  # la barra de Recientes (vista, Ordenar por, Buscar y ⚙)


def _sangria():
    """Las tarjetas van centradas en su celda (con media separación a cada lado): los títulos y las barras se
    corren lo mismo para que queden alineados con el borde de la primera tarjeta."""
    return ui.SEPARACION_TARJETAS // 2


def mostrar_en_explorador(ruta):
    """Abre la carpeta del archivo en el Explorador de Windows, con el archivo marcado."""
    ruta = os.path.normpath(ruta)
    if sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{ruta}"')
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(ruta)))


class BotonDividido(QWidget):
    """Un botón con su menú aparte, como "Open… ▾" de Civil 3D: a la izquierda la acción (con el texto a la
    izquierda) y a la derecha la flecha, que abre el menú debajo de todo el botón."""
    ALTO = 36

    def __init__(self, texto, menu, parent=None):
        super().__init__(parent)
        self.menu = menu
        self.principal = QPushButton(texto)
        self.principal.setObjectName("boton_inicio")
        self.principal.setFont(fuente(self.principal.font(), ui.TAMANO_TEXTO_INICIO_PX))
        self.flecha = QToolButton()
        self.flecha.setObjectName("flecha_inicio")
        self.flecha.setIcon(icono("desplegar"))
        self.flecha.setIconSize(QSize(16, 16))
        self.flecha.setFixedSize(self.ALTO, self.ALTO)
        self.principal.setFixedHeight(self.ALTO)
        fila = QHBoxLayout(self)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(0)
        fila.addWidget(self.principal, 1)
        fila.addWidget(self.flecha)
        self.flecha.clicked.connect(self._desplegar)
        self.clicked = self.principal.clicked

    def _desplegar(self):
        self.menu.setMinimumWidth(self.width())
        self.menu.exec(self.mapToGlobal(QPoint(0, self.height())))


class PantallaInicio(QWidget):
    abrir_pedido = Signal(str, bool)          # (ruta, como copia)
    ejemplo_pedido = Signal(object)           # un catalogo.Ejemplo
    nuevo_pedido = Signal()                   # un modelo vacío
    cerrada = Signal()

    def __init__(self, recientes, parent=None):
        super().__init__(parent)
        self.recientes = recientes
        self._ejemplos = catalogo.catalogo()
        self.generador = Generador(self)          # dibuja las previsualizaciones en otro proceso
        self.generador.lista.connect(self._previsualizacion_lista)
        self.setWindowTitle(ui.NOMBRE_PROGRAMA)
        self.resize(*ui.TAMANO_VENTANA)
        fila = QHBoxLayout(self)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(0)
        fila.addWidget(self._barra())
        self.paginas = QStackedWidget()
        self.paginas.setObjectName("inicio_principal")
        fila.addWidget(self.paginas, 1)
        for pagina in (self._pagina_recientes(), self._pagina_ejemplos(), self._pagina_aprendizaje(),
                       self._pagina_lector()):
            self.paginas.addWidget(pagina)
        QShortcut(QKeySequence.Open, self, lambda: self._abrir_dialogo(False))
        QShortcut(QKeySequence.New, self, lambda: self.nuevo_pedido.emit())
        # El anillo de carga (interfaz/ocupado.py), al centro, mientras termina de cargar el 3D
        self.indicador = Indicador(2 * ui.TAMANO_ANILLO_PX, self, vertical=True, centrar_en=self.paginas)
        self.ir_a(RECIENTES)
        self.refrescar()

    # ---------- Barra lateral ----------
    def _barra(self):
        barra = QFrame()
        barra.setObjectName("inicio_barra")
        barra.setFixedWidth(ui.ANCHO_BARRA_INICIO)
        columna = QVBoxLayout(barra)
        columna.setContentsMargins(0, ARRIBA_BARRA, 0, 24)
        columna.setSpacing(0)
        arriba = QVBoxLayout()
        arriba.setContentsMargins(22, 0, 32, 0)
        arriba.setSpacing(8)
        nombre = QLabel()
        nombre.setPixmap(logo(ui.ALTO_LOGO_INICIO_PX, self.devicePixelRatioF()))
        nombre.setAccessibleName(ui.NOMBRE_PROGRAMA)        # lo que leen los lectores de pantalla
        arriba.addWidget(nombre)
        arriba.addSpacing(22)
        self.boton_abrir = BotonDividido("Abrir…", self._menu_abrir())
        self.boton_abrir.clicked.connect(lambda *_: self._abrir_dialogo(False))
        self.boton_abrir.principal.setToolTip("Abrir un modelo (Ctrl+O)")
        self.boton_abrir.flecha.setToolTip("Abrir… o abrir como copia")
        self.boton_nuevo = BotonDividido("Nuevo", self._menu_nuevo())
        self.boton_nuevo.clicked.connect(lambda *_: self.nuevo_pedido.emit())
        self.boton_nuevo.principal.setToolTip("Un modelo vacío (Ctrl+N)")
        self.boton_nuevo.flecha.setToolTip("Un modelo vacío o una copia de un ejemplo")
        arriba.addWidget(self.boton_abrir)
        arriba.addWidget(self.boton_nuevo)
        columna.addLayout(arriba)
        columna.addSpacing(32)
        self.secciones = QButtonGroup(self)
        for i, texto in ((RECIENTES, "Recientes"), (EJEMPLOS, "Ejemplos"), (APRENDIZAJE, "Aprendizaje")):
            boton = QPushButton(texto)
            boton.setObjectName("seccion_inicio")
            boton.setCheckable(True)
            boton.setFixedHeight(40)
            boton.setFont(fuente(boton.font(), ui.TAMANO_TEXTO_INICIO_PX))
            boton.setCursor(Qt.PointingHandCursor)
            self.secciones.addButton(boton, i)
            columna.addWidget(boton)
        self.secciones.idClicked.connect(self.ir_a)
        columna.addStretch(1)
        return barra

    def _menu_abrir(self):
        menu = QMenu(self)
        abrir = menu.addAction("Abrir…", lambda *_: self._abrir_dialogo(False))
        abrir.setShortcut(QKeySequence.Open)
        abrir.setShortcutContext(Qt.WidgetShortcut)          # el atajo lo atiende la pantalla: aquí solo se ve
        menu.addAction("Abrir como copia…", lambda *_: self._abrir_dialogo(True)).setToolTip(
            "Abre el modelo como «Sin título»: sirve de plantilla y el original no cambia")
        menu.setToolTipsVisible(True)
        return menu

    def _menu_nuevo(self):
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        vacio = menu.addAction("Modelo vacío", lambda *_: self.nuevo_pedido.emit())
        vacio.setShortcut(QKeySequence.New)
        vacio.setShortcutContext(Qt.WidgetShortcut)
        menu.addSeparator()
        titulo = menu.addAction("Copia de un ejemplo:")
        titulo.setEnabled(False)
        for ejemplo in self._ejemplos:
            accion = menu.addAction(ejemplo.nombre, lambda *_, e=ejemplo: self.ejemplo_pedido.emit(e))
            accion.setToolTip(ejemplo.descripcion)
        return menu

    def ir_a(self, pagina):
        self.paginas.setCurrentIndex(pagina)
        self.secciones.button(APRENDIZAJE if pagina == LECTOR else pagina).setChecked(True)

    # ---------- Secciones ----------
    def _pagina(self, titulo):
        """Una sección con su título arriba. Devuelve (página, columna)."""
        pagina = QWidget()
        columna = QVBoxLayout(pagina)
        columna.setContentsMargins(ui.MARGEN_INICIO - _sangria(), ARRIBA, 16, 0)
        columna.setSpacing(0)
        etiqueta = QLabel(titulo)
        etiqueta.setFont(fuente(etiqueta.font(), ui.TAMANO_TITULO_INICIO_PX))
        etiqueta.setContentsMargins(_sangria(), 0, 0, 0)
        columna.addWidget(etiqueta)
        return pagina, columna

    def _nota(self, texto):
        nota = QLabel(texto)
        nota.setFont(fuente(nota.font(), ui.TAMANO_DETALLE_INICIO_PX))
        nota.setStyleSheet(f"color: {colores.INTERFAZ_DESHABILITADO};")
        nota.setContentsMargins(_sangria(), 0, 0, 0)
        nota.setFixedHeight(22)
        return nota

    def _boton(self, nombre, ayuda, activable=False):
        boton = QToolButton()
        boton.setIcon(icono(nombre))
        boton.setIconSize(QSize(20, 20))
        boton.setToolTip(ayuda)
        boton.setCheckable(activable)
        return boton

    def _pagina_recientes(self):
        pagina, columna = self._pagina("Recientes")
        columna.addSpacing(29)
        barra = QHBoxLayout()
        barra.setContentsMargins(_sangria(), 0, 0, 0)
        barra.setSpacing(4)
        self.boton_lista = self._boton("vista_lista", "Ver como lista", activable=True)
        self.boton_tarjetas = self._boton("vista_tarjetas", "Ver como tarjetas", activable=True)
        grupo = QButtonGroup(self)
        grupo.addButton(self.boton_lista)
        grupo.addButton(self.boton_tarjetas)
        self.boton_lista.clicked.connect(lambda *_: self._ver_como("lista"))
        self.boton_tarjetas.clicked.connect(lambda *_: self._ver_como("tarjetas"))
        ordenar = QLabel("Ordenar por")
        ordenar.setFont(fuente(ordenar.font(), ui.TAMANO_DETALLE_INICIO_PX))
        self.lista_orden = Lista()
        self.lista_orden.setFont(fuente(self.lista_orden.font(), ui.TAMANO_DETALLE_INICIO_PX))
        for texto, clave in ORDENES:
            self.lista_orden.addItem(texto, clave)
        self.lista_orden.currentIndexChanged.connect(lambda *_: self._ordenar(self.lista_orden.currentData()))
        self.boton_sentido = self._boton("orden_descendente", "")
        self.boton_sentido.clicked.connect(lambda *_: self._ordenar(self.filtro.orden, not self.filtro.descendente))
        self.buscador = QLineEdit()
        self.buscador.setPlaceholderText("Buscar")
        self.buscador.setClearButtonEnabled(True)
        self.buscador.addAction(icono("buscar"), QLineEdit.LeadingPosition)
        self.buscador.setFixedSize(280, 28)
        self.buscador.setFont(fuente(self.buscador.font(), ui.TAMANO_DETALLE_INICIO_PX))
        self.buscador.textChanged.connect(self._buscar)
        self.boton_opciones = self._boton("engranaje", "Opciones de la lista de recientes")
        self.boton_opciones.clicked.connect(self._menu_opciones)
        barra.addWidget(self.boton_lista)
        barra.addWidget(self.boton_tarjetas)
        barra.addSpacing(12)
        barra.addWidget(ordenar)
        barra.addSpacing(6)
        barra.addWidget(self.lista_orden)
        barra.addWidget(self.boton_sentido)
        barra.addStretch(1)
        barra.addWidget(self.buscador)
        barra.addSpacing(6)
        barra.addWidget(self.boton_opciones)
        contenedor = QWidget()
        contenedor.setFixedHeight(ALTO_BARRA)
        contenedor.setLayout(barra)
        barra.setContentsMargins(_sangria(), 0, 0, 0)
        columna.addWidget(contenedor)
        columna.addSpacing(ESPACIO_TITULO - 29 - ALTO_BARRA)

        self.modelo_recientes = ModeloTarjetas(self)
        self.filtro = FiltroTarjetas(self)
        self.filtro.setSourceModel(self.modelo_recientes)
        self.tarjetas_recientes = VistaTarjetas()
        self.tarjetas_recientes.setModel(self.filtro)
        self.lista_recientes = VistaLista()
        self.lista_recientes.setModel(self.filtro)
        self.lista_recientes.setContentsMargins(_sangria(), 0, 0, 0)
        self.vacio = QLabel()
        self.vacio.setAlignment(Qt.AlignCenter)
        self.vacio.setFont(fuente(self.vacio.font(), ui.TAMANO_TEXTO_INICIO_PX))
        self.vacio.setStyleSheet(f"color: {colores.INTERFAZ_DESHABILITADO};")
        self.pila_recientes = QStackedWidget()
        for widget in (self.tarjetas_recientes, self.lista_recientes, self.vacio):
            self.pila_recientes.addWidget(widget)
        for vista in (self.tarjetas_recientes, self.lista_recientes):
            vista.abrir.connect(self._abrir_reciente)
            vista.menu.connect(self._menu_reciente)
            vista.suprimir.connect(lambda indice: self._quitar(indice.data(ROL_TARJETA).clave))
        self.lista_recientes.orden_pedido.connect(self._orden_por_columna)
        columna.addWidget(self.pila_recientes, 1)
        self._ordenar(self.recientes.orden, self.recientes.descendente, guardar=False)
        self._ver_como(self.recientes.vista, guardar=False)
        return pagina

    def _pagina_ejemplos(self):
        pagina, columna = self._pagina("Ejemplos")
        columna.addSpacing(26)
        columna.addWidget(self._nota("Se abren como copia («Sin título»): al guardar eliges dónde y el original "
                                     "no cambia."))
        columna.addSpacing(ESPACIO_TITULO - 26 - 22)
        self.modelo_ejemplos = ModeloTarjetas(self)
        self.modelo_ejemplos.poner([
            Tarjeta(clave=e, nombre=e.nombre, miniatura=self.recientes.miniatura(e.archivo),
                    ayuda=f"{e.descripcion}.\nSe abre como copia: al guardar eliges dónde y el original no cambia.")
            for e in self._ejemplos])
        self.tarjetas_ejemplos = VistaTarjetas()
        self.tarjetas_ejemplos.setModel(self.modelo_ejemplos)
        self.tarjetas_ejemplos.abrir.connect(lambda indice: self.ejemplo_pedido.emit(indice.data(ROL_TARJETA).clave))
        columna.addWidget(self.tarjetas_ejemplos, 1)
        return pagina

    def _pagina_aprendizaje(self):
        pagina, columna = self._pagina("Aprendizaje")
        columna.addSpacing(26)
        columna.addWidget(self._nota("Tu plan de estudio y las notas de normas de cada etapa (carpeta docs)."))
        columna.addSpacing(ESPACIO_TITULO - 26 - 22)
        tarjetas = []
        for ruta in aprendizaje.documentos():
            actualizado = datetime.fromtimestamp(ruta.stat().st_mtime)
            tarjetas.append(Tarjeta(clave=ruta, nombre=aprendizaje.titulo_corto(ruta), icono="documento",
                                    ayuda=f"{aprendizaje.titulo(ruta)}\nActualizado el {formato.fecha_corta(actualizado)}"
                                          f"\n{ruta.relative_to(aprendizaje.DOCS.parent)}"))
        self.modelo_aprendizaje = ModeloTarjetas(self)
        self.modelo_aprendizaje.poner(tarjetas)
        self.tarjetas_aprendizaje = VistaTarjetas()
        self.tarjetas_aprendizaje.setModel(self.modelo_aprendizaje)
        self.tarjetas_aprendizaje.abrir.connect(lambda indice: self.leer(indice.data(ROL_TARJETA).clave))
        columna.addWidget(self.tarjetas_aprendizaje, 1)
        return pagina

    def _pagina_lector(self):
        pagina = QWidget()
        columna = QVBoxLayout(pagina)
        columna.setContentsMargins(ui.MARGEN_INICIO - 4, ARRIBA - 6, 16, 0)
        columna.setSpacing(8)
        volver = QToolButton()
        volver.setIcon(icono("atras"))
        volver.setIconSize(QSize(18, 18))
        volver.setText("Aprendizaje")
        volver.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        volver.setFont(fuente(volver.font(), ui.TAMANO_TEXTO_INICIO_PX))
        volver.setToolTip("Volver a Aprendizaje (Esc)")
        volver.clicked.connect(lambda *_: self.ir_a(APRENDIZAJE))
        fila = QHBoxLayout()
        fila.addWidget(volver)
        fila.addStretch(1)
        columna.addLayout(fila)
        self.lector = LectorMarkdown()
        columna.addWidget(self.lector, 1)
        atajo = QShortcut(QKeySequence(Qt.Key_Escape), pagina, lambda: self.ir_a(APRENDIZAJE))
        atajo.setContext(Qt.WidgetWithChildrenShortcut)
        return pagina

    def leer(self, ruta):
        """Abre un documento de Aprendizaje en el lector."""
        self.lector.abrir(ruta)
        self.ir_a(LECTOR)

    # ---------- Recientes ----------
    def refrescar(self):
        """Pone al día los recientes (con lo que hay en el disco) y manda a dibujar las previsualizaciones que
        faltan o quedaron viejas."""
        self.modelo_recientes.poner([self._tarjeta(r) for r in self.recientes.leer_disco().lista])
        self._actualizar_vacio()
        self._previsualizacion_lista()
        self._pedir_previsualizaciones()

    def _pedir_previsualizaciones(self):
        """Las de los recientes que existen y las de los ejemplos, si faltan o el archivo es más nuevo que su
        imagen (se guardó después). Se dibujan en otro proceso: cada tarjeta se actualiza cuando está lista."""
        tareas = []
        for r in self.recientes.lista:
            destino = self.recientes.miniatura(r.ruta)
            if r.existe and vencida(r.ruta, destino):
                tareas.append({"fuente": r.ruta, "destino": str(destino)})
        for e in self._ejemplos:
            destino = self.recientes.miniatura(e.archivo)
            if vencida(e.archivo, destino):
                origen = {"funcion": e.funcion} if e.funcion else {"fuente": str(e.archivo)}
                tareas.append({**origen, "destino": str(destino)})
        if tareas:
            self.generador.pedir(tareas)

    def _previsualizacion_lista(self, *_):
        """Una previsualización nueva (o todas, al refrescar): se vuelven a pintar las tarjetas y la lista."""
        for vista in (self.tarjetas_recientes, self.lista_recientes, self.tarjetas_ejemplos, self.tarjetas_aprendizaje):
            vista.viewport().update()

    def _tarjeta(self, r):
        if r.existe:
            ayuda = (f"{r.ruta}\nÚltima apertura: {formato.fecha(r.abierto)}\nModificado: {formato.fecha(r.modificado)}"
                     f"\nTamaño: {formato.tamano_archivo(r.tamano)}")
        else:
            ayuda = f"{r.ruta}\nNo se encontró el archivo: se movió, se renombró o se borró (clic derecho → Quitar de la lista)"
        if r.fijado:
            ayuda += "\nFijado arriba"
        return Tarjeta(clave=r.ruta, nombre=r.nombre, ayuda=ayuda, miniatura=self.recientes.miniatura(r.ruta),
                       fijado=r.fijado, existe=r.existe, abierto=r.abierto, modificado=r.modificado,
                       tamano=r.tamano, carpeta=r.carpeta)

    def _actualizar_vacio(self):
        """Sin recientes (o sin ninguno que coincida con la búsqueda), un aviso en vez de la lista."""
        if self.modelo_recientes.rowCount() == 0:
            texto = "Todavía no hay proyectos recientes.\nUsa Abrir… o Nuevo, o empieza con un ejemplo."
        elif self.filtro.rowCount() == 0:
            texto = f"Ningún proyecto coincide con «{self.buscador.text().strip()}»."
        else:
            texto = None
        if texto:
            self.vacio.setText(texto)
            self.pila_recientes.setCurrentWidget(self.vacio)
        else:
            self.pila_recientes.setCurrentWidget(
                self.lista_recientes if self.recientes.vista == "lista" else self.tarjetas_recientes)

    def _ordenar(self, orden, descendente=None, guardar=True):
        """Ordena por orden ("abierto", "modificado", "nombre" o "tamano"). Sin sentido, el natural de cada
        una: las fechas y el tamaño de mayor a menor; el nombre de la A a la Z."""
        if descendente is None:
            descendente = orden != "nombre"
        self.filtro.ordenar(orden, descendente)
        i = self.lista_orden.findData(orden)
        if i != self.lista_orden.currentIndex():
            self.lista_orden.blockSignals(True)
            self.lista_orden.setCurrentIndex(i)
            self.lista_orden.blockSignals(False)
        self.boton_sentido.setIcon(icono("orden_descendente" if descendente else "orden_ascendente"))
        self.boton_sentido.setToolTip(SENTIDOS[orden][0 if descendente else 1])
        self.lista_recientes.marcar_orden(orden, descendente)
        if guardar:
            self.recientes.ver_como(orden=orden, descendente=descendente)

    def _orden_por_columna(self, orden):
        """Clic en un título de la lista: ordena por esa columna; si ya era esa, invierte el sentido."""
        if orden == self.filtro.orden:
            self._ordenar(orden, not self.filtro.descendente)
        else:
            self._ordenar(orden)

    def _ver_como(self, vista, guardar=True):
        self.boton_lista.setChecked(vista == "lista")
        self.boton_tarjetas.setChecked(vista == "tarjetas")
        if guardar:
            self.recientes.ver_como(vista=vista)
        self._actualizar_vacio()

    def _buscar(self, texto):
        self.filtro.buscar(texto)
        self._actualizar_vacio()

    def _abrir_reciente(self, indice):
        self.abrir_pedido.emit(indice.data(ROL_TARJETA).clave, False)

    def _menu_reciente(self, indice, posicion):
        if not indice.isValid():
            return
        t = indice.data(ROL_TARJETA)
        ruta = t.clave
        menu = QMenu(self)
        menu.addAction("Abrir", lambda *_: self.abrir_pedido.emit(ruta, False))
        menu.addAction("Abrir como copia", lambda *_: self.abrir_pedido.emit(ruta, True))
        menu.addSeparator()
        menu.addAction("Abrir ubicación del archivo", lambda *_: mostrar_en_explorador(ruta)).setEnabled(t.existe)
        menu.addAction("Copiar ruta", lambda *_: QApplication.clipboard().setText(ruta))
        menu.addSeparator()
        menu.addAction("Desfijar" if t.fijado else "Fijar arriba", lambda *_: self._fijar(ruta, not t.fijado))
        quitar = menu.addAction("Quitar de la lista", lambda *_: self._quitar(ruta))
        quitar.setShortcut(QKeySequence.Delete)
        quitar.setShortcutContext(Qt.WidgetShortcut)         # Supr lo atiende la vista: aquí solo se ve
        menu.exec(posicion)

    def _fijar(self, ruta, fijado):
        self.recientes.fijar(ruta, fijado)
        self.refrescar()

    def _quitar(self, ruta):
        self.recientes.quitar(ruta)
        self.refrescar()

    def _menu_opciones(self):
        menu = QMenu(self)
        menu.addAction("Quitar los que no se encuentran", lambda *_: self._quitar_inexistentes())
        menu.addAction("Vaciar la lista…", lambda *_: self._vaciar())
        boton = self.boton_opciones
        menu.exec(boton.mapToGlobal(QPoint(boton.width() - menu.sizeHint().width(), boton.height())))

    def _quitar_inexistentes(self):
        self.recientes.quitar_inexistentes()
        self.refrescar()

    def _vaciar(self):
        respuesta = QMessageBox.question(
            self, "Vaciar la lista", "¿Quitar todos los proyectos de la lista de recientes?\n\n"
            "Los fijados se quedan y los archivos no se tocan.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if respuesta == QMessageBox.Yes:
            self.recientes.vaciar()
            self.refrescar()

    # ---------- Abrir ----------
    def _abrir_dialogo(self, copia=False):
        ruta, _ = QFileDialog.getOpenFileName(self, "Abrir como copia" if copia else "Abrir modelo",
                                              self._carpeta(), "Modelos (*.json)")
        if ruta:
            self.abrir_pedido.emit(ruta, copia)

    def _carpeta(self):
        """Donde empieza el diálogo de Abrir: la carpeta del último proyecto abierto que siga existiendo."""
        for r in self.recientes.ultimos(len(self.recientes.lista)):
            if Path(r.carpeta).is_dir():
                return r.carpeta
        return str(Path.home())

    def closeEvent(self, evento):                            # noqa: N802
        self.generador.detener()
        self.cerrada.emit()
        super().closeEvent(evento)
