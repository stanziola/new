"""Pestaña Diseño (Propiedades): el diseño de una viga de concreto del modelo 3D.

- Arriba, lo que manda: Mu+, Mu− y Vu entre las caras de las columnas, cada uno con su combinación; las
  capacidades φMn+, φMn− y φVn; el D/C de flexión y de cortante; y la deflexión por carga muerta
  (modelo/diseno_viga.disenar_vigas, con las 13 combinaciones de resistencia).
- Debajo, la lista de comprobaciones de la hoja de SMath del usuario y las que le faltaban, cada una con
  su cláusula del ACI 318-19 (verde cumple, rojo no, gris informativa; el detalle al pasar el mouse).
- Abajo, el acero de esta viga editable (barras de abajo y de arriba, corridas, estribo, separación en
  los extremos y en el centro, distancia de extremos y ramas): Aplicar pone otra sección de viga solo en esta barra (un paso de Deshacer). No borra el
  análisis: b y h no cambian y el acero no entra en la rigidez (0.35Ig fija), así que solo se vuelve a
  diseñar. Para cambiar todas las vigas de una sección: Definir → Secciones.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFormLayout, QGroupBox, QLabel, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

from configuracion import colores, formato
from interfaz import textos
from interfaz.paneles.comprobaciones import ArbolComprobaciones, estado, tabla_resumen
from interfaz.paneles.comunes import CampoNumero
from interfaz.paneles.formularios import campo_seccion, lista_barras
from modelo import concreto as cc


def _dc(valor):
    """El D/C con dos decimales, en rojo si pasa de 1."""
    texto = f"{valor:.2f}"
    return f"<span style='color:{colores.NO_CUMPLE}'>{texto}</span>" if valor > 1 + 1e-9 else texto


class PestanaDisenoViga(QWidget):
    viga_editada = Signal(int, object)           # (ID de la barra, datos de la viga: los de cc.CAMPOS_VIGA)
    fragiles_cambiado = Signal(bool)             # todas las vigas: sostienen elementos que se dañan (ℓn/480)

    def __init__(self, parent=None):
        super().__init__(parent)
        contenido = QWidget()
        diseno = QVBoxLayout(contenido)
        self.titulo = QLabel()
        self.titulo.setWordWrap(True)
        self.titulo.setTextFormat(Qt.RichText)
        self.resumen = QLabel()
        self.resumen.setTextFormat(Qt.RichText)
        self.resumen.setWordWrap(True)
        self.arbol = ArbolComprobaciones()

        caja = QGroupBox("Acero de esta viga")
        forma = QFormLayout(caja)
        self.barra, self.barra_sup = lista_barras(), lista_barras()
        self.n = CampoNumero(minimo=2, maximo=40, entero=True)
        self.n_sup = CampoNumero(minimo=2, maximo=40, entero=True)
        self.corridas = CampoNumero(minimo=0, maximo=40, entero=True)
        self.corridas.setToolTip("Barras de arriba que siguen en todo el claro: las de ρ' en λΔ = ξ/(1 + 50ρ')")
        self.estribo = lista_barras("Sin estribos")
        self.s_estribo = campo_seccion(0.01, 2.0)
        self.s_estribo.setToolTip("Separación de los estribos en las zonas de los extremos (desde cada cara)")
        self.s_centro = campo_seccion(0.01, 2.0)
        self.s_centro.setToolTip("Separación de los estribos en el centro, donde el cortante es menor.\n"
                                 "Igual a la de los extremos: estribos uniformes en toda la viga")
        self.zona = campo_seccion(0.01, 20.0)
        self.zona.setToolTip("Distancia desde cada cara de columna con la separación de los extremos.\n2h por defecto: "
                             "la zona de aros de pórtico especial (ACI 318-19 §18.6.4.1(a)).\nLas comprobaciones dicen "
                             "la que hace falta")
        self.ramas = CampoNumero(minimo=2, maximo=12, entero=True)
        self.ramas.setToolTip("Ramas (patas) de cada estribo: 2 = un estribo cerrado; con más, ganchos sobre barras "
                              "de adentro. Av = ramas × área del estribo")
        for nombre, control in (("Barra abajo", self.barra), ("Barras abajo", self.n),
                                ("Barra arriba", self.barra_sup), ("Barras arriba", self.n_sup),
                                ("Corridas arriba", self.corridas), ("Estribo", self.estribo),
                                ("Separación en los extremos", self.s_estribo), ("Separación en el centro", self.s_centro),
                                ("Distancia de extremos", self.zona), ("Ramas del estribo", self.ramas)):
            forma.addRow(nombre, control)
        self.estribo.currentIndexChanged.connect(self._estribo_cambiado)
        self._centro_igual = True             # estribos uniformes: el centro sigue a los extremos
        self.s_estribo.cambiado.connect(self._s_cambiada)
        self.s_centro.cambiado.connect(self._centro_cambiado)
        self.aplicar = QPushButton("Aplicar a esta viga")
        self.aplicar.setToolTip("Pone otra sección de viga, con este acero, solo en esta barra (un paso de Deshacer) "
                                "y la vuelve a diseñar sin volver a analizar.\nTodas las vigas de una sección: "
                                "Definir → Secciones")
        self.aplicar.clicked.connect(self._aplicar)
        forma.addRow(self.aplicar)
        self.caja = caja
        self.fragiles = QCheckBox("Sostienen elementos que se dañan (ℓn/480; si no, ℓn/240)")
        self.fragiles.setToolTip("Para todas las vigas del modelo: el límite de λΔ·ΔD de la Tabla 24.2.2 (tabiques "
                                 "o acabados que se dañan con deflexiones grandes). Se guarda con el modelo")
        self.fragiles.clicked.connect(lambda marcada: self.fragiles_cambiado.emit(bool(marcada)))
        caja_todas = QGroupBox("Todas las vigas")
        QVBoxLayout(caja_todas).addWidget(self.fragiles)
        self.caja_todas = caja_todas

        for w in (self.titulo, self.resumen):
            diseno.addWidget(w)
        diseno.addWidget(self.arbol, 1)
        diseno.addWidget(caja)
        diseno.addWidget(caja_todas)
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setWidget(contenido)
        fuera = QVBoxLayout(self)
        fuera.setContentsMargins(0, 0, 0, 0)
        fuera.addWidget(desplazable)
        self._eid = None
        self._concreto = None

    # ---------- Mostrar ----------
    def mostrar(self, modelo, eid, diseno=None, editable=True, pista=""):
        """La viga eid. diseno: su DisenoViga (None sin resultados: dice pista, como "Analiza (▶)…").
        Si su sección no es de viga, lo dice y no se puede editar."""
        self._eid = eid
        sec = modelo.secciones.get(modelo.elementos[eid].seccion)
        c = sec.concreto if sec is not None else None
        nombre = textos.nombre(sec, modelo) if sec is not None else "sin sección"
        if c is None or c.forma != "viga":
            self._concreto = None
            self.titulo.setText(f"<b>Elemento {eid}</b> — {nombre}")
            self.resumen.setText("Esta barra no tiene una sección de viga, así que no se diseña.<br>Asígnale una "
                                 "(Definir → Secciones → clic derecho en Concreto → Nueva viga…): b, h, las barras de "
                                 "abajo y de arriba y los estribos con su separación y sus ramas.")
            self.arbol.clear()
            self.caja.hide()
            self.caja_todas.setEnabled(False)
            return
        self._concreto = c
        self._poner_acero(c)
        self.caja.show()
        self.caja.setEnabled(editable)
        self.fragiles.setChecked(modelo.vigas_fragiles)
        self.caja_todas.setEnabled(editable)
        if diseno is None or diseno.error:
            self.titulo.setText(f"<b>Elemento {eid}</b> — {nombre}")
            self.resumen.setText(diseno.error if diseno is not None and diseno.error else pista)
            self.arbol.clear()
            return
        d = diseno
        self.titulo.setText(f"<b>Elemento {eid}</b> — {nombre} · {estado(d.comprobaciones)}")
        cantidad = formato.cantidad
        filas = [
            ("ℓn (entre caras)", cantidad(d.ln, "longitud"),
             f"caras a {cantidad(d.xi, 'longitud')} y {cantidad(d.largo - d.xj, 'longitud')} de los nodos"),
            ("Mu+ máximo", cantidad(d.mu_pos.valor, "momento"), d.mu_pos.detalle()),
            ("Mu− máximo", cantidad(d.mu_neg.valor, "momento"), d.mu_neg.detalle()),
            ("Vu máximo", cantidad(d.vu.valor, "fuerza"), d.vu.detalle()),
            ("φMn+ / φMn−", f"{cantidad(d.flexion_pos.phi_mn, 'momento')} / {cantidad(d.flexion_neg.phi_mn, 'momento')}",
             "Tabla 21.2.2: φ con εt en la capa de afuera"),
            *self._filas_cortante(d, cantidad),
            ("D/C flexión / cortante", f"{_dc(d.dc_flexion)} / {_dc(d.dc_cortante)}",
             "Mu/φMn (el mayor de + y −) y Vu/φVn"),
            ("Ma (carga muerta)", cantidad(d.ma.valor, "momento"), f"Ie = {d.ie / d.ig:.3f}·Ig"),
            ("ΔD inmediata / λΔ·ΔD", f"{cantidad(d.delta_d, 'desplazamiento')} / "
             f"{cantidad(d.delta_largo, 'desplazamiento')}", f"λΔ = {d.lambda_d:.3f}"),
        ]
        self.resumen.setText(tabla_resumen(filas))
        self.arbol.llenar(d.comprobaciones)

    @staticmethod
    def _filas_cortante(d, cantidad):
        """φVn de toda la viga o, con los estribos en zonas, de los extremos y del centro."""
        if len(d.zonas) < 2:
            return [("φVn = φ(Vc + Vs)", cantidad(d.phi_vn, "fuerza"),
                     f"Vc = {cantidad(d.vc, 'fuerza')} (Tabla 22.5.5.1 {d.ecuacion_vc}), Vs = {cantidad(d.vs, 'fuerza')}")]
        ext, cen = d.zonas[0], d.zonas[1]
        return [("φVn extremos / centro", f"{cantidad(ext.phi_vn, 'fuerza')} / {cantidad(cen.phi_vn, 'fuerza')}",
                 f"s = {cantidad(ext.s, 'seccion')} / {cantidad(cen.s, 'seccion')}; Vc = {cantidad(ext.vc, 'fuerza')}"),
                ("Vu en el centro", cantidad(cen.vu.valor, "fuerza"),
                 f"{cen.vu.detalle()}; distancia de extremos necesaria = {cantidad(d.zona_necesaria, 'seccion')}")]

    def _poner_acero(self, c):
        for caja, valor in ((self.n, c.nx), (self.n_sup, c.n_sup), (self.corridas, cc.corridas(c)),
                            (self.s_estribo, c.s_estribo or 0.15), (self.s_centro, c.s_centro or c.s_estribo or 0.15),
                            (self.zona, cc.zona_extremo(c)), (self.ramas, c.ramas or 2)):
            caja.poner(valor)
        self._centro_igual = not cc.tiene_zonas(c)
        for lista, numero, defecto in ((self.barra, c.barra, 6), (self.barra_sup, c.barra_sup, 6),
                                       (self.estribo, c.estribo, 0)):
            lista.blockSignals(True)
            i = lista.findData(numero)
            lista.setCurrentIndex(i if i >= 0 else lista.findData(defecto))
            lista.blockSignals(False)
        self._estribo_cambiado()

    def _s_cambiada(self, *_):
        """Con estribos uniformes, cambiar la separación cambia también la del centro."""
        if self._centro_igual:
            self.s_centro.poner(self.s_estribo.valor())

    def _centro_cambiado(self, *_):
        self._centro_igual = abs(self.s_centro.valor() - self.s_estribo.valor()) < 1e-6

    def _estribo_cambiado(self, *_):
        hay = bool(self.estribo.currentData())
        for campo_ in (self.s_estribo, self.s_centro, self.zona, self.ramas):
            campo_.setEnabled(hay)

    def _aplicar(self):
        if self._eid is None or self._concreto is None:
            return
        datos = cc.datos_viga(self._concreto)
        estribo = self.estribo.currentData() or 0
        n_sup, corridas = self.n_sup.valor(), self.corridas.valor()
        datos.update(n=self.n.valor(), barra=self.barra.currentData(), n_sup=n_sup,
                     barra_sup=self.barra_sup.currentData(), estribo=estribo,
                     s_estribo=self.s_estribo.valor() if estribo else 0.0, ramas=self.ramas.valor() if estribo else 2,
                     s_centro=self.s_centro.valor() if estribo else 0.0,
                     zona_extremo=self.zona.valor() if estribo else 0.0,
                     n_corridas=None if corridas >= n_sup else corridas)
        self.viga_editada.emit(self._eid, datos)

    def actualizar_unidades(self):
        for campo_ in self.findChildren(CampoNumero):
            campo_.actualizar_unidades()
