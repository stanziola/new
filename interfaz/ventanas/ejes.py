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
- Escribir ● Coordenadas ○ Separaciones (como ETABS): en separaciones se escribe la distancia con la fila de
  arriba (en los niveles, la altura del piso) y las coordenadas de abajo se corren solas; la primera fila
  sigue con su coordenada.
- Niveles similares: la columna "Similar a" lleva el nombre del nivel maestro (vacía: es maestro).
- «Mover los nodos con los ejes» (marcada por defecto, como el glue de ETABS): los nodos que estaban sobre un
  eje o un nivel que se movió pasan a su lugar nuevo (modelo/edicion.seguir_ejes); si eso deja algo que no
  sirve, se avisa y nada cambia.
- Aceptar prueba los cambios (nombres sin repetir, coordenadas separadas al menos 1 mm) y los aplica en un
  solo paso de Deshacer. Si solo cambian los ejes, el análisis sigue; si se movieron nodos, se borra.
"""
import copy

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QHeaderView, QLabel, QMessageBox, QPushButton, QRadioButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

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
            columnas = ["Nombre", f"{coordenada} ({u})", f"{separacion} ({u})"] + (["Similar a"] if clave == "z" else [])
            tabla = QTableWidget(0, len(columnas))
            tabla.setHorizontalHeaderLabels(columnas)
            tabla.verticalHeader().hide()
            tabla.setSelectionBehavior(QTableWidget.SelectRows)
            tabla.setSelectionMode(QTableWidget.SingleSelection)
            for columna in range(len(columnas)):
                tabla.horizontalHeader().setSectionResizeMode(columna, QHeaderView.Stretch)
            if clave == "z":
                tabla.horizontalHeaderItem(3).setToolTip("El nivel maestro al que se parece (vacío: es maestro). En "
                                                         "planta, con Similares, se dibuja y se elige en todo el grupo")
            tabla.itemChanged.connect(lambda item, t=tabla: self._cambio(t, item))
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
                      "planta (un nivel) y en elevación (un eje).")
        nota.setWordWrap(True)
        modos = QHBoxLayout()
        modos.addWidget(QLabel("Escribir:"))
        self.por_coordenadas = QRadioButton("Coordenadas")
        self.por_separaciones = QRadioButton("Separaciones")
        grupo = QButtonGroup(self)
        for b in (self.por_coordenadas, self.por_separaciones):
            grupo.addButton(b)
            modos.addWidget(b)
        self.por_coordenadas.setChecked(True)
        self.por_coordenadas.toggled.connect(lambda *_: self._poner_modo())
        modos.addStretch(1)
        self.mover_nodos = QCheckBox("Mover los nodos con los ejes")
        self.mover_nodos.setChecked(True)
        self.mover_nodos.setToolTip("Los nodos que están sobre un eje o un nivel que se mueve se mueven con él (las "
                                    "barras los siguen). Si no, los nodos se quedan donde están")
        modos.addWidget(self.mover_nodos)
        diseno = QVBoxLayout(self)
        diseno.addWidget(nota)
        diseno.addLayout(modos)
        diseno.addLayout(fila, 1)
        diseno.addLayout(abajo)
        self._poner(copy.deepcopy(ventana.modelo.ejes).ordenar())

    # ---------- Tablas ----------
    def _poner(self, ejes, originales=True):
        """Llena las tablas. originales: las filas vienen del modelo (recuerdan su coordenada de antes, para
        mover los nodos con ellas); las de Generar… son nuevas."""
        for clave, lista in (("x", ejes.x), ("y", ejes.y), ("z", ejes.niveles)):
            tabla = self.tablas[clave]
            tabla.blockSignals(True)
            tabla.setRowCount(0)
            for e in lista:
                valor = e.coordenada if clave != "z" else e.cota
                self._fila(tabla, e.nombre, valor, valor if originales else None, getattr(e, "similar_a", ""))
            tabla.blockSignals(False)
            self._separaciones(tabla)
        self._poner_modo()

    @staticmethod
    def _fila(tabla, nombre, valor, original=None, similar=""):
        """Una fila al final (sin avisar a itemChanged mientras se arma: todavía le faltan celdas). original:
        la coordenada que tenía en el modelo (None si es nueva)."""
        bloqueada = tabla.blockSignals(True)
        fila = tabla.rowCount()
        tabla.insertRow(fila)
        tabla.setItem(fila, 0, QTableWidgetItem(nombre))
        coordenada = QTableWidgetItem(_escribir(valor))
        coordenada.setData(Qt.UserRole, original)
        tabla.setItem(fila, 1, coordenada)
        tabla.setItem(fila, 2, QTableWidgetItem(""))
        if tabla.columnCount() > 3:
            tabla.setItem(fila, 3, QTableWidgetItem(similar))
        tabla.blockSignals(bloqueada)
        return fila

    def _separando(self):
        return self.por_separaciones.isChecked()

    def _poner_modo(self):
        """Qué se escribe: en coordenadas, la coordenada (la separación solo se lee); en separaciones, la
        separación (y la coordenada de la primera fila)."""
        gris = QBrush(QColor(colores.INTERFAZ_HOVER))
        for tabla in self.tablas.values():
            tabla.blockSignals(True)
            for fila in range(tabla.rowCount()):
                for columna, editable in ((1, not self._separando() or fila == 0),
                                          (2, self._separando() and fila > 0)):
                    celda = tabla.item(fila, columna)
                    if celda is None:
                        continue
                    banderas = Qt.ItemIsEnabled | Qt.ItemIsSelectable
                    celda.setFlags(banderas | Qt.ItemIsEditable if editable else banderas)
                    celda.setBackground(QBrush() if editable else gris)
            tabla.blockSignals(False)

    def _cambio(self, tabla, item):
        """Una celda cambió: en separaciones, las coordenadas de abajo se corren; si no, se rehacen las
        separaciones."""
        if item.column() == 2 and self._separando():
            self._coordenadas(tabla)
        elif item.column() == 1:
            if self._separando():
                self._coordenadas(tabla)
            else:
                self._separaciones(tabla)

    def _coordenadas(self, tabla):
        """En separaciones: cada coordenada = la de arriba + su separación."""
        tabla.blockSignals(True)
        try:
            anterior = None
            for fila in range(tabla.rowCount()):
                if fila == 0:
                    anterior = _leer(tabla.item(0, 1).text(), "coordenada")
                    continue
                try:
                    separacion = _leer(tabla.item(fila, 2).text(), "separación")
                except ValueError:
                    break
                anterior += separacion
                tabla.item(fila, 1).setText(_escribir(anterior))
        except (ValueError, AttributeError):
            pass
        finally:
            tabla.blockSignals(False)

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
        self._poner_modo()
        tabla.selectRow(fila)

    def _eliminar(self, tabla):
        filas = tabla.selectionModel().selectedRows()
        if filas:
            tabla.removeRow(filas[0].row())
            self._separaciones(tabla)

    def _generar(self):
        dialogo = DialogoGenerar(self)
        if dialogo.exec():
            self._poner(dialogo.ejes(), originales=False)

    def _renombrar(self):
        try:
            ejes = self.ejes(validar=False)
        except ValueError as e:
            QMessageBox.warning(self, "Ejes y niveles", str(e))
            return
        # Las filas siguen siendo las mismas (solo cambian de nombre y de orden): cada una conserva su coordenada
        # de antes, buscándola por lo escrito
        originales = {clave: {tabla.item(f, 1).text(): tabla.item(f, 1).data(Qt.UserRole)
                              for f in range(tabla.rowCount())} for clave, tabla in self.tablas.items()}
        self._poner(nombres_automaticos(ejes), originales=False)
        for clave, tabla in self.tablas.items():
            for fila in range(tabla.rowCount()):
                celda = tabla.item(fila, 1)
                celda.setData(Qt.UserRole, originales[clave].get(celda.text()))

    # ---------- Leer y aplicar ----------
    def ejes(self, validar=True):
        """Los ejes y niveles de las tablas (ValueError si algo no sirve)."""
        listas = {}
        for clave, titulo, _c, _s in TABLAS:
            tabla, lista = self.tablas[clave], []
            for fila in range(tabla.rowCount()):
                nombre = (tabla.item(fila, 0).text() if tabla.item(fila, 0) else "").strip()
                valor = _leer(tabla.item(fila, 1).text() if tabla.item(fila, 1) else "", f"{titulo}, fila {fila + 1}")
                if clave == "z":
                    similar = (tabla.item(fila, 3).text() if tabla.item(fila, 3) else "").strip()
                    lista.append(Nivel(nombre, valor, similar))
                else:
                    lista.append(Eje(nombre, valor))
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
        cambios = self.cambios() if self.mover_nodos.isChecked() else {}
        if cambios:
            from modelo import edicion
            try:
                edicion.seguir_ejes(copy.deepcopy(modelo), cambios)      # primero en una copia
            except ValueError as e:
                QMessageBox.warning(self, "Ejes y niveles", f"Los nodos no pueden seguir a los ejes: {e}\n\n"
                                                            "Desmarca «Mover los nodos con los ejes» o revisa las "
                                                            "coordenadas.")
                return
        self.ventana.antes_de_cambiar()
        modelo.ejes = nuevos
        movidos = 0
        if cambios:
            from modelo import edicion
            movidos = edicion.seguir_ejes(modelo, cambios)
        super().accept()
        texto = f"Ejes y niveles: {len(nuevos.x)} en X, {len(nuevos.y)} en Y y {len(nuevos.niveles)} niveles"
        self.ventana.modelo_cambiado(texto + (f"; {movidos} nodos movidos con ellos" if movidos else ""),
                                     invalida=movidos > 0)

    def cambios(self):
        """{0: [(x de antes, x nueva)], 1: [(y…)], 2: [(z…)]} de las filas que venían del modelo."""
        salida = {}
        for k, clave in enumerate(("x", "y", "z")):
            tabla, pares = self.tablas[clave], []
            for fila in range(tabla.rowCount()):
                original = tabla.item(fila, 1).data(Qt.UserRole)
                if original is None or tabla.item(fila, 1).text() == _escribir(original):
                    continue                                   # nueva, o no se tocó (el redondeo no mueve nodos)
                try:
                    pares.append((float(original), _leer(tabla.item(fila, 1).text(), "coordenada")))
                except ValueError:
                    continue
            if pares:
                salida[k] = pares
        return salida
