"""Diálogo de Configuración: cada cambio se aplica en el momento y se guarda.

- Abajo: Restablecer (vuelve todo a la personalización base), Exportar… (guarda toda la configuración en
  un .json, para otra PC o de respaldo) e Importar… (la reemplaza por la de un archivo así; pregunta antes y
  avisa lo que no sirve en esta versión), y Cerrar.
- Las pestañas se arman desde preferencias.PARAMETROS. La de Unidades es una tabla como la de
  Ftool: magnitud, unidad y decimales.
- Los valores con unidades se muestran en la unidad vigente, con la unidad al lado (CampoNumero).
  Si cambias una unidad, esos campos se vuelven a mostrar convertidos; el valor guardado (en
  unidades internas) no cambia.
- Los valores sí/no ("bool") son casillas.
- Los cambios se aplican con una pequeña espera (RETARDO_CONFIGURACION_MS): si escribes "125",
  no se redibuja con "1", "12" y "125", sino una sola vez.
- Un parámetro que depende de una casilla (Parametro.depende) queda en gris mientras esa casilla no
  tenga el valor que pide: por ejemplo, la escala fija de la deformada con la escala automática
  marcada (si no, parece que escribir 1 no hace nada).
"""
from pathlib import Path

from PySide6.QtCore import Signal, QTimer
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QDialog, QFileDialog, QFormLayout, QGridLayout,
                               QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QTabWidget,
                               QVBoxLayout, QWidget)

from configuracion import preferencias, unidades
from configuracion import interfaz as ui
from interfaz.paneles.comunes import CampoNumero, Lista

GRUPOS = ["Unidades", "Ejes", "Vista", "Interfaz", "Colores"]


class BotonColor(QPushButton):
    """Botón que muestra un color y abre el selector de colores al hacer clic."""
    cambiado = Signal(str)

    def __init__(self, color, parent=None):
        super().__init__(parent)
        self.poner_color(color)
        self.clicked.connect(self._elegir)

    def color(self):
        return self._color

    def poner_color(self, color):
        self._color = color
        muestra = QPixmap(28, 14)
        muestra.fill(QColor(color))
        self.setIcon(QIcon(muestra))
        self.setText(color.upper())

    def _elegir(self):
        nuevo = QColorDialog.getColor(QColor(self._color), self, "Elegir color")
        if nuevo.isValid() and nuevo.name() != self._color:
            self.poner_color(nuevo.name())
            self.cambiado.emit(nuevo.name())


class DialogoConfiguracion(QDialog):
    def __init__(self, ventana):
        super().__init__(ventana)
        self.ventana = ventana
        self.setWindowTitle("Configuración")
        self.resize(620, 560)
        self._controles = {}                       # Parametro -> control
        self._etiquetas = {}                       # Parametro -> su QLabel (para dejarla en gris)
        self._reloj = QTimer(self)
        self._reloj.setSingleShot(True)
        self._reloj.setInterval(ui.RETARDO_CONFIGURACION_MS)
        self._reloj.timeout.connect(self._aplicar)

        pestanas = QTabWidget()
        paginas = {}
        for grupo in GRUPOS:
            contenido = QWidget()
            paginas[grupo] = contenido
            desplazable = QScrollArea()
            desplazable.setWidgetResizable(True)
            desplazable.setWidget(contenido)
            pestanas.addTab(desplazable, grupo)
        por_clave = {p.clave: p for p in preferencias.PARAMETROS}

        # ---------- Unidades: tabla magnitud | unidad | decimales (como Ftool) ----------
        tabla = QGridLayout(paginas["Unidades"])
        for col, texto in enumerate(("Magnitud", "Unidad", "Decimales")):
            tabla.addWidget(QLabel(f"<b>{texto}</b>"), 0, col)
        for fila, magnitud in enumerate(unidades.UNIDADES, start=1):
            tabla.addWidget(QLabel(unidades.NOMBRES[magnitud]), fila, 0)
            for col, clave in ((1, f"unidades.{magnitud.upper()}"), (2, f"formato.DECIMALES_{magnitud.upper()}")):
                p = por_clave[clave]
                tabla.addWidget(self._registrar(p), fila, col)
        tabla.setRowStretch(len(unidades.UNIDADES) + 1, 1)

        # ---------- Las demás pestañas: una fila por parámetro ----------
        formularios = {g: QFormLayout(paginas[g]) for g in GRUPOS if g != "Unidades"}
        nota = QLabel("Los ejes y niveles de un modelo nuevo, desde el origen. Los del modelo abierto se cambian en "
                      "Definir → Ejes y niveles…")
        nota.setWordWrap(True)
        formularios["Ejes"].addRow(nota)

        for p in preferencias.PARAMETROS:
            if p.grupo in formularios:              # "Estado" (cómo quedó la vista) no sale aquí: lo guardan
                #                                     los botones de abajo, sus menús y Ver
                etiqueta = QLabel(p.etiqueta)
                formularios[p.grupo].addRow(etiqueta, self._registrar(p))
                self._etiquetas[p] = etiqueta

        # ---------- Abajo: Restablecer, Exportar e Importar a la izquierda; Cerrar a la derecha ----------
        restablecer = QPushButton("Restablecer")
        restablecer.setToolTip("Vuelve todo a la personalización base")
        restablecer.clicked.connect(self._restablecer)
        exportar = QPushButton("Exportar…")
        exportar.setToolTip("Guarda toda la configuración en un archivo: para llevarla a otra PC o como respaldo")
        exportar.clicked.connect(self._exportar)
        importar = QPushButton("Importar…")
        importar.setToolTip("Reemplaza la configuración por la de un archivo exportado")
        importar.clicked.connect(self._importar)
        salir = QPushButton("Cerrar")
        salir.clicked.connect(self.accept)
        abajo = QHBoxLayout()
        for boton in (restablecer, exportar, importar):
            boton.setAutoDefault(False)
            abajo.addWidget(boton)
        abajo.addStretch(1)
        abajo.addWidget(salir)

        diseno = QVBoxLayout(self)
        diseno.addWidget(pestanas)
        diseno.addLayout(abajo)
        self._mostrar_todo()

    # ---------- Controles ----------
    def _registrar(self, p):
        """Crea el control del parámetro y lo conecta: cada cambio se aplica."""
        if p.tipo == "entero":
            control = CampoNumero(minimo=p.minimo, maximo=p.maximo, entero=True)
            control.cambiado.connect(lambda *_, p=p: self._cambio(p))
        elif p.tipo == "real":
            control = CampoNumero(p.magnitud, p.minimo, p.maximo, decimales=p.decimales)
            control.cambiado.connect(lambda *_, p=p: self._cambio(p))
        elif p.tipo == "bool":
            control = QCheckBox()
            control.toggled.connect(lambda *_, p=p: self._cambio(p))
        elif p.tipo == "opcion":
            control = Lista()
            control.addItems(list(p.opciones))
            control.currentTextChanged.connect(lambda *_, p=p: self._cambio(p))
        elif p.tipo == "color":
            control = BotonColor(p.valor())
            control.cambiado.connect(lambda *_, p=p: self._cambio(p))
        else:
            raise ValueError(f"Tipo de parámetro sin control: {p.tipo}")
        self._controles[p] = control
        return control

    def _mostrar(self, p, control):
        """Pone en el control el valor vigente del parámetro, sin disparar un cambio."""
        control.blockSignals(True)
        valor = p.valor()
        if p.tipo in ("entero", "real"):
            control.actualizar_unidades()          # la unidad vigente (si tiene magnitud)
            control.poner(valor)                   # en unidades internas
        elif p.tipo == "bool":
            control.setChecked(bool(valor))
        elif p.tipo == "opcion":
            control.setCurrentText(valor)
        elif p.tipo == "color":
            control.poner_color(valor)
        control.blockSignals(False)

    def _mostrar_todo(self):
        for p, control in self._controles.items():
            self._mostrar(p, control)
        self._dependencias()

    def _dependencias(self):
        """Los parámetros que dependen de una casilla, en gris si no se usan con su valor vigente."""
        for p, control in self._controles.items():
            if p.depende is None:
                continue
            usado = preferencias.activo(p)
            control.setEnabled(usado)
            if p in self._etiquetas:
                self._etiquetas[p].setEnabled(usado)
            control.setToolTip("" if usado else "No se usa con el valor actual de la casilla de la que depende")

    # ---------- Cambios ----------
    def _leer(self, p, control):
        if p.tipo in ("entero", "real"):
            return control.valor()                 # ya en unidades internas
        if p.tipo == "bool":
            return control.isChecked()
        if p.tipo == "opcion":
            return control.currentText()
        return control.color()

    def _cambio(self, p):
        p.poner(self._leer(p, self._controles[p]))
        if p.modulo is unidades or p.nombre.startswith("DECIMALES_"):
            for otro, control in self._controles.items():      # cambió una unidad o sus decimales:
                if otro.magnitud:                              # se vuelve a mostrar lo que la usa
                    self._mostrar(otro, control)
        if p.tipo == "bool":
            self._dependencias()
        self._reloj.start()

    def _restablecer(self):
        preferencias.restablecer()
        self._mostrar_todo()
        self._reloj.start()

    # ---------- Exportar e importar ----------
    def _exportar(self):
        """Guarda toda la configuración (todos los valores) en un archivo .json."""
        sugerido = str(Path.home() / f"Configuración {ui.NOMBRE_PROGRAMA}.json")
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar configuración", sugerido, "Configuración (*.json)")
        if not ruta:
            return
        if not ruta.lower().endswith(".json"):
            ruta += ".json"
        try:
            cuantos = preferencias.exportar(ruta)
        except OSError as e:
            QMessageBox.warning(self, "Exportar configuración", f"No se pudo guardar:\n{e}")
            return
        QMessageBox.information(self, "Exportar configuración", f"Se guardaron {cuantos} valores en {Path(ruta).name}.")

    def _importar(self):
        """Reemplaza la configuración por la de un archivo exportado (o un preferencias.json). Primero se revisa
        el archivo: si no sirve, no cambia nada. Después se pregunta, se guarda y se aplica."""
        ruta, _ = QFileDialog.getOpenFileName(self, "Importar configuración", str(Path.home()),
                                              "Configuración (*.json)")
        if not ruta:
            return
        try:
            preferencias.leer_exportado(ruta)
        except ValueError as e:
            QMessageBox.warning(self, "Importar configuración", str(e))
            return
        respuesta = QMessageBox.question(
            self, "Importar configuración", f"Se reemplaza la configuración actual por la de {Path(ruta).name}. "
            "¿Seguir?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if respuesta != QMessageBox.Yes:
            return
        aplicadas, ignoradas = preferencias.importar(ruta)
        self._mostrar_todo()
        self._reloj.stop()
        self._aplicar()                                # se guarda y se aplica ya
        texto = f"Se aplicaron {aplicadas} valores de {Path(ruta).name}."
        if ignoradas:
            texto += (f"\n\nSe ignoraron {len(ignoradas)} que no sirven en esta versión: "
                      + ", ".join(ignoradas[:8]) + ("…" if len(ignoradas) > 8 else ""))
        QMessageBox.information(self, "Importar configuración", texto)

    def _aplicar(self):
        try:
            preferencias.guardar()
        except OSError as e:
            QMessageBox.warning(self, "Configuración", f"No se pudieron guardar las preferencias:\n{e}")
        self.ventana.aplicar_configuracion()

    def done(self, resultado):
        """Al cerrar (con Cerrar, Esc o la X), aplica lo que estuviera esperando."""
        if self._reloj.isActive():
            self._reloj.stop()
            self._aplicar()
        super().done(resultado)
