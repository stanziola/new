"""Tabla de las derivas de piso por sismo (como la "Story Drifts" de ETABS), en unidades de pantalla.

Los números salen de modelo/deriva.py (ASCE 7-05 §12.8.6 y Tabla 12.12-1): aquí solo se convierten y se
muestran. Cumple en verde y no cumple en rojo (colores.CUMPLE y NO_CUMPLE, la excepción de color de la
interfaz, como la pestaña Comprobaciones).
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from configuracion import colores, formato, unidades
from modelo.deriva import derivas

COLUMNAS = ("Caso", "Piso", "hsx", "Dir.", "δxe", "δx = Cd·δxe/Ie", "Δ", "Δa/ρ", "Δ/(Δa/ρ)", "Cumple")


class VentanaDerivas(QWidget):
    """Una sola ventana, reutilizable: las derivas de todos los casos de sismo del último análisis."""

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle("Derivas de piso (sismo)")
        self.resize(980, 380)
        self.titulo = QLabel()
        self.titulo.setWordWrap(True)
        self.nota = QLabel()
        self.nota.setWordWrap(True)
        self.tabla = QTableWidget(0, len(COLUMNAS))
        self.tabla.verticalHeader().setVisible(False)
        copiar = QPushButton("Copiar")
        copiar.setToolTip("Copia la tabla para pegarla en Excel")
        copiar.clicked.connect(self.copiar)
        abajo = QHBoxLayout()
        abajo.addWidget(self.nota, 1)
        abajo.addWidget(copiar)
        diseno = QVBoxLayout(self)
        diseno.addWidget(self.titulo)
        diseno.addWidget(self.tabla, 1)
        diseno.addLayout(abajo)
        self._modelo = self._resultados = None

    def mostrar(self, modelo, resultados):
        self.refrescar(modelo, resultados)
        self.show()
        self.raise_()

    def refrescar(self, modelo, resultados):
        """Vuelve a calcular y mostrar (con otro análisis, otros datos del sismo u otras unidades)."""
        self._modelo, self._resultados = modelo, resultados
        m = modelo
        self.titulo.setText(
            f"Cd = {m.cd:g} · Ie = {m.importancia:g} · ρ = {m.rho:g} · Δa = {m.coef_deriva:.3f}·hsx · R = "
            f"{m.r_sismo:g} (informativo) · δxe del análisis agrietado, 0.35·Ig en vigas y 0.70·Ig en columnas "
            "(ASCE 7-05 §12.7.3(a)). Se cambian en Definir → Combinaciones de carga.")
        self.tabla.setRowCount(0)
        filas = derivas(m, resultados) if resultados else []
        if not resultados:
            self.nota.setText("Analiza (▶) para ver las derivas.")
            return
        if not any(c.tipo == "E" for c in m.casos.values()):
            self.nota.setText("No hay casos de sismo (tipo E).")
            return
        if not filas:
            self.nota.setText("Los casos de sismo no mueven la estructura en X ni en Y.")
            return
        desp = unidades.simbolo("desplazamiento")
        self.tabla.setHorizontalHeaderLabels([
            "Caso", "Piso", f"hsx ({unidades.simbolo('longitud')})", "Dir.", f"δxe ({desp})",
            f"δx = Cd·δxe/Ie ({desp})", f"Δ ({desp})", f"Δa/ρ ({desp})", "Δ/(Δa/ρ)", "Cumple"])
        for d in filas:
            fila = self.tabla.rowCount()
            self.tabla.insertRow(fila)
            textos = (d.nombre_caso, f"{d.piso} ({d.abajo} a {d.piso})", formato.cantidad(d.hsx, "longitud", False),
                      d.direccion, formato.cantidad(d.delta_xe, "desplazamiento", False),
                      formato.cantidad(d.delta_x, "desplazamiento", False),
                      formato.cantidad(d.deriva, "desplazamiento", False),
                      formato.cantidad(d.limite, "desplazamiento", False), f"{d.relacion:.3f}",
                      "Sí" if d.cumple else "No")
            color = QBrush(QColor(colores.CUMPLE if d.cumple else colores.NO_CUMPLE))
            for k, texto in enumerate(textos):
                celda = QTableWidgetItem(texto)
                celda.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                if 2 <= k <= 8 and k != 3:
                    celda.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if k >= 8:
                    celda.setForeground(color)
                self.tabla.setItem(fila, k, celda)
        self.tabla.resizeColumnsToContents()
        fallan = sum(not d.cumple for d in filas)
        resumen = (f"<span style='color:{colores.NO_CUMPLE}'><b>{fallan} piso{'s' if fallan != 1 else ''} no "
                   f"cumple{'n' if fallan != 1 else ''}</b></span>" if fallan
                   else f"<span style='color:{colores.CUMPLE}'><b>todos cumplen</b></span>")
        self.nota.setText(f"{resumen} · Δ = (δe,arriba − δe,abajo)·Cd/Ie ≤ Δa/ρ (§12.8.6, Tabla 12.12-1 y "
                          "§12.12.1.1). En cada nivel, el mayor desplazamiento de sus nodos (sin diafragma: "
                          "del lado seguro); sin P-Δ (§12.8.7).")

    def copiar(self):
        """Copia la tabla (con encabezados) separada por tabuladores, lista para pegar en Excel."""
        n = self.tabla.columnCount()
        filas = ["\t".join(self.tabla.horizontalHeaderItem(j).text() for j in range(n))]
        for i in range(self.tabla.rowCount()):
            filas.append("\t".join(self.tabla.item(i, j).text() if self.tabla.item(i, j) else "" for j in range(n)))
        QApplication.clipboard().setText("\n".join(filas))
