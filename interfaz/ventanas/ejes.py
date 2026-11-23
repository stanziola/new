"""Definir → Ejes y niveles: los ejes en X, los ejes en Y y los niveles del modelo, como el Grid System Data
y el Story Data de ETABS (Edit → Edit Stories and Grid Systems).

- Tres tablas lado a lado: Ejes en X (nombre y x), Ejes en Y (nombre e y) y Niveles (nombre y cota). Al lado de
  cada coordenada, la separación con la fila de arriba (en los niveles, la altura del piso), solo para leer.
- Las coordenadas se escriben en la unidad de longitud vigente.
- Agregar pone uno después del último, a la misma separación que los dos últimos (si hay uno solo, a la de
  Configuración → Ejes), con el nombre que le sigue; Eliminar quita el elegido.
- Generar… arma ejes y niveles parejos (cuántos y a qué separación, como el Quick Grid de ETABS) y Nombres
  automáticos los vuelve a nombrar en orden: X con letras (sin I ni O), Y con números y los niveles Base,
  Nivel 1, Nivel 2…
- Aceptar prueba los cambios (nombres sin repetir, coordenadas separadas al menos 1 mm) y los aplica en un
  solo paso de Deshacer. Los ejes no mueven nodos ni cambian el análisis: no lo borran.
"""
import copy

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from configuracion import colores, formato, unidades
from configuracion import interfaz as ui
from interfaz.paneles.comunes import CampoNumero
from modelo.ejes import Eje, Ejes, Nivel, letra, nombre_nivel, nombres_automaticos, numero, uniformes

TABLAS = (("x", "Ejes en X", "X", "Separación"),
          ("y", "Ejes en Y", "Y", "Separación"),
          ("z", "Niveles", "Cota", "Altura de piso"))
NOMBRE_SIGUIENTE = {"x": letra, "y": numero, "z": nombre_nivel}


def _leer(texto, que):
    """La coordenada escrita (en la unidad de pantalla, con coma o punto) en unidades internas."""
    limpio = texto.strip().replace(",", ".")
    try:
        return unidades.a_interna(float(limpio), "longitud")
    except ValueError:
        raise ValueError(f"{que}: «{texto.strip()}» no es un número") from None


def _escribir(valor):
    return formato.cantidad(valor, "longitud", con_unidad=False)


class DialogoGenerar(QDialog):
    """Generar…: cuántos ejes y niveles, y a qué separación (todos desde el origen)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Generar ejes y niveles")
        formulario = QFormLayout(self)
        nota = QLabel("Reemplaza los ejes y niveles de las tablas por unos parejos, desde el origen:")
        nota.setWordWrap(True)
        formulario.addRow(nota)
        self.campos = {}
        for clave, texto, minimo, valor in (
                ("nx", "Ejes en X (A, B, C…)", 1, ui.REJILLA_LINEAS_X), ("dx", "Separación en X", None, ui.REJILLA_DISTANCIA_X),
                ("ny", "Ejes en Y (1, 2, 3…)", 1, ui.REJILLA_LINEAS_Y), ("dy", "Separación en Y", None, ui.REJILLA_DISTANCIA_Y),
                ("nz", "Niveles, contando la Base", 1, ui.REJILLA_LINEAS_Z), ("dz", "Altura de cada piso", None,
                                                                              ui.REJILLA_DISTANCIA_Z)):
            if minimo is not None:
                campo = CampoNumero(minimo=minimo, maximo=200, entero=True)
            else:
                campo = CampoNumero("longitud", 0.001, 1e6, decimales=3)
            campo.poner(valor)
            formulario.addRow(texto, campo)
            self.campos[clave] = campo
        botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        botones.button(QDialogButtonBox.Ok).setText("Generar")
        botones.button(QDialogButtonBox.Cancel).setText("Cancelar")
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        formulario.addRow(botones)

    def ejes(self):
        v = {clave: campo.valor() for clave, campo in self.campos.items()}
        return uniformes(v["nx"], v["dx"], v["ny"], v["dy"], v["nz"], v["dz"])


class DialogoEjes(QDialog):
    def __init__(self, ventana):
        super().__init__(ventana)
        self.ventana = ventana
        self.setWindowTitle("Ejes y niveles")
        self.resize(980, 480)
        u = unidades.simbolo("longitud")
        self.tablas = {}
        fila = QHBoxLayout()
        for clave, titulo, coordenada, separacion in TABLAS:
            caja = QVBoxLayout()
            caja.addWidget(QLabel(f"<b>{titulo}</b>"))
            tabla = QTableWidget(0, 3)
            tabla.setHorizontalHeaderLabels(["Nombre", f"{coordenada} ({u})", f"{separacion} ({u})"])
            tabla.verticalHeader().hide()
            tabla.setSelectionBehavior(QTableWidget.SelectRows)
            tabla.setSelectionMode(QTableWidget.SingleSelection)
            for columna in range(3):
                tabla.horizontalHeader().setSectionResizeMode(columna, QHeaderView.Stretch)
            tabla.itemChanged.connect(lambda *_, t=tabla: self._separaciones(t))
            caja.addWidget(tabla, 1)
            botones = QHBoxLayout()
            agregar, eliminar = QPushButton("Agregar"), QPushButton("Eliminar")
            for b in (agregar, eliminar):
                b.setAutoDefault(False)
                botones.addWidget(b)
            botones.addStretch(1)
            agregar.clicked.connect(lambda *_, c=clave: self._agregar(c))
            eliminar.clicked.connect(lambda *_, t=tabla: self._eliminar(t))
            caja.addLayout(botones)
            fila.addLayout(caja)
            self.tablas[clave] = tabla
        generar = QPushButton("Generar…")
        generar.setToolTip("Ejes y niveles parejos: cuántos y a qué separación (reemplaza las tablas)")
        generar.clicked.connect(self._generar)
        renombrar = QPushButton("Nombres automáticos")
        renombrar.setToolTip("Ordena y vuelve a nombrar: X con letras (sin I ni O), Y con números y los niveles Base, "
                             "Nivel 1, Nivel 2…")
        renombrar.clicked.connect(self._renombrar)
        cancelar, aceptar = QPushButton("Cancelar"), QPushButton("Aceptar")
        cancelar.clicked.connect(self.reject)
        aceptar.setDefault(True)
        aceptar.clicked.connect(self.accept)
        abajo = QHBoxLayout()
        for b in (generar, renombrar):
            b.setAutoDefault(False)
            abajo.addWidget(b)
        abajo.addStretch(1)
        abajo.addWidget(cancelar)
        abajo.addWidget(aceptar)
        nota = QLabel("Los ejes y niveles son del modelo: se ven en el dibujo, guían el snap y dan las vistas en "
                      "planta (un nivel) y en elevación (un eje). Cambiarlos no mueve los nodos.")
        nota.setWordWrap(True)
        diseno = QVBoxLayout(self)
        diseno.addWidget(nota)
        diseno.addLayout(fila, 1)
        diseno.addLayout(abajo)
        self._poner(copy.deepcopy(ventana.modelo.ejes).ordenar())

    # ---------- Tablas ----------
    def _poner(self, ejes):
        for clave, lista in (("x", ejes.x), ("y", ejes.y), ("z", ejes.niveles)):
            tabla = self.tablas[clave]
            tabla.blockSignals(True)
            tabla.setRowCount(0)
            for e in lista:
                self._fila(tabla, e.nombre, e.coordenada if clave != "z" else e.cota)
            tabla.blockSignals(False)
            self._separaciones(tabla)

    @staticmethod
    def _fila(tabla, nombre, valor):
        """Una fila al final (sin avisar a itemChanged mientras se arma: todavía le faltan celdas)."""
        bloqueada = tabla.blockSignals(True)
        fila = tabla.rowCount()
        tabla.insertRow(fila)
        tabla.setItem(fila, 0, QTableWidgetItem(nombre))
        tabla.setItem(fila, 1, QTableWidgetItem(_escribir(valor)))
        celda = QTableWidgetItem("")
        celda.setFlags(Qt.ItemIsEnabled)                        # solo para leer
        celda.setBackground(QBrush(QColor(colores.INTERFAZ_HOVER)))
        tabla.setItem(fila, 2, celda)
        tabla.blockSignals(bloqueada)
        return fila

    def _valores(self, tabla):
        """Las coordenadas de la tabla, en internas (None donde no hay un número)."""
        salida = []
        for fila in range(tabla.rowCount()):
            try:
                salida.append(_leer(tabla.item(fila, 1).text(), "coordenada"))
            except (ValueError, AttributeError):
                salida.append(None)
        return salida

    def _separaciones(self, tabla):
        """La columna de la separación con la fila de arriba (o la altura del piso)."""
        valores = self._valores(tabla)
        tabla.blockSignals(True)
        for fila, valor in enumerate(valores):
            anterior = valores[fila - 1] if fila else None
            texto = _escribir(valor - anterior) if valor is not None and anterior is not None else ""
            if tabla.item(fila, 2) is not None:
                tabla.item(fila, 2).setText(texto)
        tabla.blockSignals(False)

    def _agregar(self, clave):
        """Uno nuevo después del último, a la separación de los dos últimos, con el nombre que le sigue."""
        tabla = self.tablas[clave]
        valores = [v for v in self._valores(tabla) if v is not None]
        defecto = {"x": ui.REJILLA_DISTANCIA_X, "y": ui.REJILLA_DISTANCIA_Y, "z": ui.REJILLA_DISTANCIA_Z}[clave]
        if not valores:
            valor = 0.0
        elif len(valores) == 1:
            valor = valores[-1] + defecto
        else:
            valor = valores[-1] + (valores[-1] - valores[-2])
        nombres = {tabla.item(f, 0).text().strip() for f in range(tabla.rowCount())}
        i = tabla.rowCount()
        while NOMBRE_SIGUIENTE[clave](i) in nombres:
            i += 1
        fila = self._fila(tabla, NOMBRE_SIGUIENTE[clave](i), valor)
        self._separaciones(tabla)
        tabla.selectRow(fila)

    def _eliminar(self, tabla):
        filas = tabla.selectionModel().selectedRows()
        if filas:
            tabla.removeRow(filas[0].row())
            self._separaciones(tabla)

    def _generar(self):
        dialogo = DialogoGenerar(self)
        if dialogo.exec():
            self._poner(dialogo.ejes())

    def _renombrar(self):
        try:
            ejes = self.ejes(validar=False)
        except ValueError as e:
            QMessageBox.warning(self, "Ejes y niveles", str(e))
            return
        self._poner(nombres_automaticos(ejes))

    # ---------- Leer y aplicar ----------
    def ejes(self, validar=True):
        """Los ejes y niveles de las tablas (ValueError si algo no sirve)."""
        listas = {}
        for clave, titulo, _c, _s in TABLAS:
            tabla, lista = self.tablas[clave], []
            for fila in range(tabla.rowCount()):
                nombre = (tabla.item(fila, 0).text() if tabla.item(fila, 0) else "").strip()
                valor = _leer(tabla.item(fila, 1).text() if tabla.item(fila, 1) else "", f"{titulo}, fila {fila + 1}")
                lista.append(Nivel(nombre, valor) if clave == "z" else Eje(nombre, valor))
            listas[clave] = lista
        ejes = Ejes(listas["x"], listas["y"], listas["z"]).ordenar()
        if validar:
            ejes.validar()
        return ejes

    def accept(self):
        """Prueba los ejes y, si cambiaron, los pone en el modelo (un paso de Deshacer; el análisis sigue)."""
        for tabla in self.tablas.values():
            tabla.setCurrentItem(None)                         # cierra la celda que se estuviera editando
        try:
            nuevos = self.ejes()
        except ValueError as e:
            QMessageBox.warning(self, "Ejes y niveles", str(e))
            return
        modelo = self.ventana.modelo
        if nuevos.a_lista() == copy.deepcopy(modelo.ejes).ordenar().a_lista():
            super().accept()                                   # no cambió nada
            return
        self.ventana.antes_de_cambiar()
        modelo.ejes = nuevos
        super().accept()
        self.ventana.modelo_cambiado(f"Ejes y niveles: {len(nuevos.x)} en X, {len(nuevos.y)} en Y y "
                                     f"{len(nuevos.niveles)} niveles", invalida=False)
