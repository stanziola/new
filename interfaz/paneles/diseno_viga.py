"""Pestaña Diseño (Propiedades): el diseño de una viga de concreto del modelo 3D y su acero, por partes.

Todo va en secciones que se despliegan (comunes.Desplegable; recuerdan cuáles quedaron abiertas):
- **Resumen**: lo que manda (Mu+, Mu− en cada cara y Vu, cada uno con su combinación), las capacidades con las
  corridas y con los bastones, el D/C y la deflexión por carga muerta (modelo/diseno_viga.disenar_vigas).
- **Comprobaciones**: la lista con su cláusula (verde cumple, rojo no, gris informativa).
- **Despiece**: la elevación de la viga elegida (despiece.VistaDespiece; desde el 2026-12-10, solo esa viga, no
  toda su viga continua: pedido del usuario), con lo que se está escribiendo (vista previa) y los largos
  necesarios en trazos, y **Guardar PDF…**: el detalle para el plano (interfaz/plano_viga.py).
- **Acero corrido**, **Bastones** y **Estribos**: el acero de esta viga, editable. Junto a cada bastón, cuántos
  y qué largo hacen falta (modelo/diseno_viga.largos_necesarios: hasta donde alcanzan las corridas + d o 12db,
  y al menos ℓd) y, junto a cada separación de estribos, la mayor que se permite y qué la manda; se
  recalculan mientras se escribe (modelo/armado_viga.reevaluar, sin volver a analizar).
- **Viga continua**: a cuál pertenece; unir las vigas elegidas (despiece continuo) o separarla.
Abajo: **Usar lo necesario** (llena bastones y estribos con lo que hace falta, redondeado), **Buscar el acero
que resiste** (modelo/armado_viga.buscar_armado, en las vigas elegidas y sus vigas continuas, con la barra
más gruesa que se permite) y **Aplicar**. En una viga continua, las corridas van a todos sus claros y los
bastones de un apoyo compartido, al claro vecino. Nada de esto borra el análisis: b y h no cambian y el acero
no entra en la rigidez (0.35Ig fija), así que solo se vuelve a diseñar.
"""
import math
from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from configuracion import colores, formato
from interfaz import textos
from interfaz.paneles.comprobaciones import ArbolComprobaciones, estado, tabla_resumen
from interfaz.paneles.comunes import CampoNumero, Desplegable, Lista
from interfaz.paneles.despiece import Tramo, VistaDespiece
from interfaz.paneles.formularios import campo_seccion, lista_barras
from modelo import concreto as cc
from modelo import vigas_continuas as vc

REDONDEO_LARGO = 0.05                  # m: "Usar lo necesario" redondea los largos hacia arriba
REDONDEO_S = 0.025                     # m: y las separaciones de estribos hacia abajo


def _dc(valor):
    """El D/C con dos decimales, en rojo si pasa de 1."""
    texto = f"{valor:.2f}"
    return f"<span style='color:{colores.NO_CUMPLE}'>{texto}</span>" if valor > 1 + 1e-9 else texto


def _gris(texto, rojo=False):
    color = colores.NO_CUMPLE if rojo else colores.INTERFAZ_TEXTO_SECUNDARIO
    return f"<span style='color:{color}'>{texto}</span>"


def _arriba(x, paso):
    return math.ceil(x / paso - 1e-9) * paso


def _abajo(x, paso):
    return math.floor(x / paso + 1e-9) * paso


def _etiqueta():
    e = QLabel()
    e.setTextFormat(Qt.RichText)
    e.setWordWrap(True)
    return e


class PestanaDisenoViga(QWidget):
    vigas_editadas = Signal(object)              # {ID de barra: datos de viga (cc.CAMPOS_VIGA y sus aceros)}
    unir_continua = Signal(object)               # [IDs de barra]: unirlas en una viga continua
    separar_continua = Signal(int)               # ID de una barra: separar su viga continua
    buscar_armado = Signal(object, int)          # ([IDs de barra], la barra más gruesa que se permite)
    viga_elegida = Signal(int)                   # clic en otro claro del despiece
    fragiles_cambiado = Signal(bool)             # todas las vigas: sostienen elementos que se dañan (ℓn/480)

    def __init__(self, parent=None):
        super().__init__(parent)
        contenido = QWidget()
        caja = QVBoxLayout(contenido)
        caja.setSpacing(2)
        self.titulo = _etiqueta()
        caja.addWidget(self.titulo)

        self.sec_resumen = Desplegable("Resumen", "viga.resumen", abierto=True)
        self.resumen = _etiqueta()
        QVBoxLayout(self.sec_resumen.cuerpo).addWidget(self.resumen)

        self.sec_comprobaciones = Desplegable("Comprobaciones", "viga.comprobaciones", abierto=True)
        self.arbol = ArbolComprobaciones()
        self.arbol.setMinimumHeight(220)
        QVBoxLayout(self.sec_comprobaciones.cuerpo).addWidget(self.arbol)

        self.sec_despiece = Desplegable("Despiece", "viga.despiece", abierto=True)
        self.despiece = VistaDespiece()
        self.despiece.elegida.connect(self.viga_elegida)
        self.nota_despiece = _etiqueta()
        self.pdf = QPushButton("Guardar PDF…")
        self.pdf.setToolTip("El detalle de esta viga para el plano: despiece, secciones en los apoyos y al centro "
                            "y la lista del acero (A4 horizontal), con el acero aplicado o el que se está escribiendo")
        self.pdf.clicked.connect(self._guardar_pdf)
        self._tramo = None
        capa = QVBoxLayout(self.sec_despiece.cuerpo)
        capa.addWidget(self.despiece)
        capa.addWidget(self.nota_despiece)
        fila_pdf = QHBoxLayout()
        fila_pdf.addStretch(1)
        fila_pdf.addWidget(self.pdf)
        capa.addLayout(fila_pdf)

        # ---- Acero corrido
        self.sec_corrido = Desplegable("Acero corrido", "viga.corrido", abierto=True)
        forma = QFormLayout(self.sec_corrido.cuerpo)
        self.barra, self.barra_sup = lista_barras(), lista_barras()
        self.n = CampoNumero(minimo=2, maximo=40, entero=True)
        self.n_sup = CampoNumero(minimo=2, maximo=40, entero=True)
        self.n.setToolTip("Barras de abajo que siguen de cara a cara (entran en los apoyos, §9.7.3.8.2)")
        self.n_sup.setToolTip("Barras de arriba que siguen en todo el claro: al menos 2 (§18.6.3.1); son las de ρ' en "
                              "λΔ = ξ/(1 + 50ρ')")
        for nombre, control in (("Barra abajo", self.barra), ("Corridas abajo", self.n),
                                ("Barra arriba", self.barra_sup), ("Corridas arriba", self.n_sup)):
            forma.addRow(nombre, control)

        # ---- Bastones
        self.sec_bastones = Desplegable("Bastones (acero por partes)", "viga.bastones", abierto=True)
        rejilla = QGridLayout(self.sec_bastones.cuerpo)
        rejilla.setHorizontalSpacing(8)
        for col, texto in enumerate(("", "Cantidad", "Largo", "Lo necesario")):
            if texto:
                rejilla.addWidget(QLabel(f"<i>{texto}</i>"), 0, col)
        self.bastones = {}
        for fila, (clave, nombre, ayuda) in enumerate((
                ("i", "Arriba en i", "Barras de arriba de más en el apoyo i, desde la cara (las mismas # que las "
                                     "corridas de arriba)"),
                ("j", "Arriba en j", "Barras de arriba de más en el apoyo j, desde la cara"),
                ("inf", "Abajo", "Barras de abajo de más, centradas entre las caras (no llegan a los apoyos); el "
                                 "largo es el total")), start=1):
            cantidad = CampoNumero(minimo=0, maximo=40, entero=True, cifras=4)
            largo = CampoNumero("longitud", 0.0, 50.0, cifras=7)
            nota = _etiqueta()
            nota.setMinimumWidth(120)
            for control in (cantidad, largo):
                control.setToolTip(ayuda)
            etiqueta = QLabel(nombre)
            etiqueta.setToolTip(ayuda)
            rejilla.addWidget(etiqueta, fila, 0)
            rejilla.addWidget(cantidad, fila, 1)
            rejilla.addWidget(largo, fila, 2)
            rejilla.addWidget(nota, fila, 3)
            self.bastones[clave] = (cantidad, largo, nota)
        rejilla.setColumnStretch(3, 1)
        self.nota_bastones = _etiqueta()
        rejilla.addWidget(self.nota_bastones, 4, 0, 1, 4)

        # ---- Estribos
        self.sec_estribos = Desplegable("Estribos", "viga.estribos", abierto=True)
        rejilla = QGridLayout(self.sec_estribos.cuerpo)
        rejilla.setHorizontalSpacing(8)
        self.estribo = lista_barras("Sin estribos")
        self.ramas = CampoNumero(minimo=2, maximo=12, entero=True, cifras=4)
        self.ramas.setToolTip("Ramas (patas) de cada estribo: 2 = un estribo cerrado; con más, ganchos sobre barras "
                              "corridas. Av = ramas × área del estribo")
        self.s_estribo = campo_seccion(0.01, 2.0)
        self.s_estribo.setToolTip("Separación en la zona de los extremos (desde cada cara)")
        self.s_centro = campo_seccion(0.01, 2.0)
        self.s_centro.setToolTip("Separación en el centro, donde el cortante es menor. Igual a la de los extremos: "
                                 "estribos uniformes")
        self.zona = campo_seccion(0.01, 20.0)
        self.zona.setToolTip("Distancia desde cada cara con la separación de los extremos. 2h por defecto: la zona "
                             "de aros de pórtico especial (§18.6.4.1(a))")
        self.max_ext, self.max_cen, self.nec_zona = _etiqueta(), _etiqueta(), _etiqueta()
        for fila, (nombre, control, nota) in enumerate((
                ("Estribo", self.estribo, None), ("Ramas", self.ramas, None),
                ("Separación en los extremos", self.s_estribo, self.max_ext),
                ("Separación en el centro", self.s_centro, self.max_cen),
                ("Distancia de extremos", self.zona, self.nec_zona))):
            rejilla.addWidget(QLabel(nombre), fila, 0)
            rejilla.addWidget(control, fila, 1)
            if nota is not None:
                rejilla.addWidget(nota, fila, 2)
        rejilla.setColumnStretch(2, 1)

        # ---- Viga continua
        self.sec_continua = Desplegable("Viga continua", "viga.continua", abierto=False)
        capa = QVBoxLayout(self.sec_continua.cuerpo)
        self.texto_continua = _etiqueta()
        self.unir = QPushButton("Unir las vigas elegidas")
        self.unir.setToolTip("Las vigas elegidas, unidas por nodos y con el mismo b × h, pasan a ser una viga "
                             "continua: las mismas corridas en todos los claros y los mismos bastones a los dos "
                             "lados de cada apoyo (despiece continuo). No cambia el análisis")
        self.separar = QPushButton("Separar")
        self.separar.setToolTip("Cada claro queda como una viga suelta, con el acero que tiene")
        fila = QHBoxLayout()
        fila.addWidget(self.unir)
        fila.addWidget(self.separar)
        fila.addStretch(1)
        capa.addWidget(self.texto_continua)
        capa.addLayout(fila)
        self.unir.clicked.connect(lambda: self.unir_continua.emit(list(self._elegidas)))
        self.separar.clicked.connect(lambda: self.separar_continua.emit(self._eid))

        # ---- Botones
        self.botones = QWidget()
        capa = QVBoxLayout(self.botones)
        capa.setContentsMargins(0, 6, 0, 0)
        fila = QHBoxLayout()
        self.necesario = QPushButton("Usar lo necesario")
        self.necesario.setToolTip("Pone en los campos los bastones y los estribos que hacen falta (largos redondeados "
                                  "hacia arriba a 5 cm y separaciones hacia abajo a 2.5 cm), sin tocar las corridas. "
                                  "Después, Aplicar")
        self.aplicar = QPushButton("Aplicar")
        self.aplicar.setToolTip("Pone otra sección de viga, con este acero, en esta barra (y lo que pide la continuidad "
                                "en sus vecinas): un paso de Deshacer. Se vuelve a diseñar sin volver a analizar")
        fila.addWidget(self.necesario)
        fila.addStretch(1)
        fila.addWidget(self.aplicar)
        capa.addLayout(fila)
        fila = QHBoxLayout()
        self.buscar = QPushButton("Buscar el acero que resiste")
        self.buscar.setToolTip("Busca el armado más económico que cumple lo que revisa el programa, con el mismo b × h, "
                               "en las vigas elegidas y sus vigas continuas (corridas, bastones y estribos). Un paso "
                               "de Deshacer")
        self.barra_maxima = Lista()
        for n in range(4, 12):
            self.barra_maxima.addItem(f"hasta #{n}", n)
        self.barra_maxima.setCurrentIndex(self.barra_maxima.findData(8))
        self.barra_maxima.setToolTip("La barra longitudinal más gruesa que se permite en la búsqueda")
        fila.addWidget(self.buscar)
        fila.addWidget(self.barra_maxima)
        fila.addStretch(1)
        capa.addLayout(fila)
        self.necesario.clicked.connect(self._usar_necesario)
        self.aplicar.clicked.connect(self._aplicar)
        self.buscar.clicked.connect(self._buscar)

        self.sec_todas = Desplegable("Todas las vigas", "viga.todas", abierto=False)
        self.fragiles = QCheckBox("Sostienen elementos que se dañan (ℓn/480; si no, ℓn/240)")
        self.fragiles.setToolTip("Para todas las vigas del modelo: el límite de λΔ·ΔD de la Tabla 24.2.2 (tabiques "
                                 "o acabados que se dañan con deflexiones grandes). Se guarda con el modelo")
        self.fragiles.clicked.connect(lambda marcada: self.fragiles_cambiado.emit(bool(marcada)))
        QVBoxLayout(self.sec_todas.cuerpo).addWidget(self.fragiles)

        for w in (self.sec_resumen, self.sec_comprobaciones, self.sec_despiece, self.sec_corrido, self.sec_bastones,
                  self.sec_estribos, self.sec_continua, self.botones, self.sec_todas):
            caja.addWidget(w)
        caja.addStretch(1)
        self._editables = (self.sec_corrido, self.sec_bastones, self.sec_estribos, self.botones)
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setWidget(contenido)
        fuera = QVBoxLayout(self)
        fuera.setContentsMargins(0, 0, 0, 0)
        fuera.addWidget(desplazable)

        self._modelo = self._eid = self._concreto = self._diseno = None
        self._funcion = None
        self._elegidas = []
        self._centro_igual = True             # estribos uniformes: el centro sigue a los extremos
        self._poniendo = False                # el programa llena los campos: no hay vista previa
        self._prueba = None                   # el DisenoViga de lo que se está escribiendo (armado_viga.reevaluar)
        for control in (self.n, self.n_sup, self.ramas, self.s_estribo, self.s_centro, self.zona,
                        *[w for trio in self.bastones.values() for w in trio[:2]]):
            control.cambiado.connect(self._vista_previa)
        for lista in (self.barra, self.barra_sup, self.estribo):
            lista.currentIndexChanged.connect(self._vista_previa)
        self.estribo.currentIndexChanged.connect(self._estribo_cambiado)
        self.s_estribo.cambiado.connect(self._s_cambiada)
        self.s_centro.cambiado.connect(self._centro_cambiado)

    # ---------- Mostrar ----------
    def mostrar(self, modelo, eid, funcion, editable=True, elegidas=()):
        """La viga eid. funcion: ID de barra -> (DisenoViga o None, pista) (sin resultados: dice la pista).
        elegidas: las barras elegidas (para unir una viga continua y para buscar el acero). Si la sección no es de
        viga, lo dice y no se puede editar."""
        self._modelo, self._eid, self._funcion = modelo, eid, funcion
        self._elegidas = [e for e in elegidas if e in modelo.elementos and not modelo.es_columna(e)]
        sec = modelo.secciones.get(modelo.elementos[eid].seccion)
        c = sec.concreto if sec is not None else None
        nombre = textos.nombre(sec, modelo) if sec is not None else "sin sección"
        self.fragiles.setChecked(modelo.vigas_fragiles)
        self.sec_todas.setEnabled(editable)
        if c is None or c.forma != "viga":
            self._concreto = self._diseno = None
            self.titulo.setText(f"<b>Elemento {eid}</b> — {nombre}")
            self.resumen.setText("Esta barra no tiene una sección de viga, así que no se diseña.<br>Asígnale una "
                                 "(Definir → Secciones → clic derecho en Concreto → Nueva viga…): b, h, las barras "
                                 "corridas y los bastones de abajo y de arriba y los estribos.")
            self.arbol.clear()
            for w in (self.sec_comprobaciones, self.sec_despiece, self.sec_continua, *self._editables):
                w.hide()
            return
        for w in (self.sec_comprobaciones, self.sec_despiece, self.sec_continua, *self._editables):
            w.show()
        self._concreto = c
        diseno, pista = funcion(eid)
        self._diseno = diseno if diseno is not None and not diseno.error else None
        self._poner_acero(c)
        for w in self._editables:
            w.setEnabled(editable)
        self.botones.setEnabled(True)            # Buscar sirve bloqueado (pregunta antes de aplicar); Aplicar no
        self.aplicar.setEnabled(editable)
        self._continua(modelo, eid, editable)
        if self._diseno is None:
            self.titulo.setText(f"<b>Elemento {eid}</b> — {nombre}")
            self.resumen.setText(diseno.error if diseno is not None and diseno.error else pista)
            self.arbol.clear()
            self.buscar.setEnabled(False)
        else:
            d = self._diseno
            self.titulo.setText(f"<b>Elemento {eid}</b> — {nombre} · {estado(d.comprobaciones)}")
            self.resumen.setText(tabla_resumen(self._filas(d)))
            self.arbol.llenar(d.comprobaciones)
            self.buscar.setEnabled(True)     # bloqueado, busca y pregunta si desbloquear antes de aplicar
        self.necesario.setEnabled(editable and self._diseno is not None)
        self._vista_previa()

    def _filas(self, d):
        cantidad = formato.cantidad
        c = d.concreto
        caras = [f"{cantidad(x.valor, 'momento')}" for x in (d.mu_neg_i, d.mu_neg_j)]
        con = (f"{cantidad(d.capacidad_pos[c.nx].phi_mn, 'momento')} / {cantidad(d.capacidad_neg[c.n_sup].phi_mn, 'momento')}")
        filas = [
            ("ℓn (entre caras)", cantidad(d.ln, "longitud"),
             f"caras a {cantidad(d.xi, 'longitud')} y {cantidad(d.largo - d.xj, 'longitud')} de los nodos"),
            ("Mu+ máximo", cantidad(d.mu_pos_max.valor, "momento"), d.mu_pos_max.detalle()),
            ("Mu− en la cara i / j", " / ".join(caras), " · ".join(x.detalle() for x in (d.mu_neg_i, d.mu_neg_j)
                                                                  if x.valor > 0)),
            ("Vu máximo", cantidad(d.vu.valor, "fuerza"), d.vu.detalle()),
        ]
        if d.mpr:                          # pórtico especial: el cortante por capacidad (§18.6.5)
            filas += [
                ("Mpr i / j (+ / −)", f"{cantidad(d.mpr['i+'], 'momento')} / {cantidad(d.mpr['i−'], 'momento')} · "
                 f"{cantidad(d.mpr['j+'], 'momento')} / {cantidad(d.mpr['j−'], 'momento')}",
                 "momento probable con 1.25fy y φ = 1, con las barras de cada cara (§18.6.5.1)"),
                ("Ve (por capacidad)", cantidad(d.ve.valor, "fuerza"),
                 f"(Mpr de signo contrario en las dos caras)/ℓn = {cantidad(max(d.ve_sismo), 'fuerza')} más el "
                 f"cortante de (1.2 + 0.2SDS)D + L; el de las 13 es {cantidad(float(max(d.v_max)), 'fuerza')}. "
                 + ("Vc = 0 en los extremos: " if d.vc_cero else "Vc no se anula: ") + escape(d.motivo_vc)
                 + " (§18.6.5.2)"),
            ]
        elif not d.entre_columnas and getattr(self._modelo, "portico_especial", False):
            filas.append(("Ve (por capacidad)", "no aplica", "a uno de sus nodos no llega una columna (alero o "
                          "cumbrera): se diseña con el Vu de las 13"))
        filas += [
            ("φMn+ / φMn− con las corridas", con, "Tabla 21.2.2: φ con εt en la capa de afuera"),
        ]
        if cc.tiene_bastones(c):
            mas_pos = d.capacidad_pos[d.mas_barras(False)].phi_mn
            mas_neg = d.capacidad_neg[d.mas_barras(True)].phi_mn
            filas.append(("φMn+ / φMn− con los bastones", f"{cantidad(mas_pos, 'momento')} / {cantidad(mas_neg, 'momento')}",
                          "donde están todas las barras de esa cara"))
        filas += [
            *self._filas_cortante(d, cantidad),
            ("D/C flexión / cortante", f"{_dc(d.dc_flexion)} / {_dc(d.dc_cortante)}",
             "el mayor Mu/φMn a lo largo de la viga (cada punto con las barras que tiene) y Vu/φVn"),
            ("Ma (carga muerta)", cantidad(d.ma.valor, "momento"), f"Ie = {d.ie / d.ig:.3f}·Ig"),
            ("ΔD inmediata / λΔ·ΔD", f"{cantidad(d.delta_d, 'desplazamiento')} / "
             f"{cantidad(d.delta_largo, 'desplazamiento')}", f"λΔ = {d.lambda_d:.3f}"),
        ]
        return filas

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

    def _continua(self, modelo, eid, editable):
        gid = vc.grupo_de(modelo, eid)
        vigas = [e for e in self._elegidas if cc_viga(modelo, e)]
        if gid is not None:
            barras = modelo.vigas_continuas[gid]
            texto = (f"Viga continua {gid}: elementos {', '.join(map(str, barras))} ({len(barras)} claros). Las "
                     "corridas son las mismas en todos y los bastones de cada apoyo compartido, a los dos lados.")
            self.sec_continua.poner_resumen(f"{len(barras)} claros")
        else:
            texto = ("Esta viga no está en una viga continua. Elige varias vigas unidas por nodos (con Seleccionar, "
                     "clic en cada una) y únelas: el acero seguirá de un claro al otro.")
            self.sec_continua.poner_resumen("suelta")
        self.texto_continua.setText(texto)
        self.unir.setText(f"Unir las {len(vigas)} vigas elegidas" if len(vigas) >= 2 else "Unir las vigas elegidas")
        self.unir.setEnabled(editable and len(vigas) >= 2)
        self.separar.setEnabled(editable and gid is not None)

    def _poner_acero(self, c):
        self._poniendo = True
        try:
            for caja, valor in ((self.n, c.nx), (self.n_sup, c.n_sup), (self.s_estribo, c.s_estribo or 0.15),
                                (self.s_centro, c.s_centro or c.s_estribo or 0.15), (self.zona, cc.zona_extremo(c)),
                                (self.ramas, c.ramas or 2)):
                caja.poner(valor)
            xi, xj = (self._diseno.xi, self._diseno.xj) if self._diseno is not None else (0.0, 3 * (c.largo_i or 1.0))
            li, lj, linf = cc.largos_bastones(c, xi, xj) if self._diseno is not None else (c.largo_i, c.largo_j,
                                                                                          c.largo_inf)
            for clave, k, largo in (("i", c.bastones_i, li), ("j", c.bastones_j, lj), ("inf", c.bastones_inf, linf)):
                self.bastones[clave][0].poner(k)
                self.bastones[clave][1].poner(largo)
            self._centro_igual = not cc.tiene_zonas(c)
            for lista, numero, defecto in ((self.barra, c.barra, 6), (self.barra_sup, c.barra_sup, 6),
                                           (self.estribo, c.estribo, 0)):
                lista.blockSignals(True)
                i = lista.findData(numero)
                lista.setCurrentIndex(i if i >= 0 else lista.findData(defecto))
                lista.blockSignals(False)
            self._estribo_cambiado()
        finally:
            self._poniendo = False

    # ---------- Lo que se escribe ----------
    def _datos(self):
        """Los datos de viga de los campos (cc.CAMPOS_VIGA y los aceros de la sección)."""
        datos = cc.datos_viga(self._concreto)
        estribo = self.estribo.currentData() or 0
        (bi, li, _), (bj, lj, _), (binf, linf, _) = (self.bastones[k] for k in ("i", "j", "inf"))
        datos.update(n=self.n.valor(), barra=self.barra.currentData(), n_sup=self.n_sup.valor(),
                     barra_sup=self.barra_sup.currentData(), estribo=estribo,
                     s_estribo=self.s_estribo.valor() if estribo else 0.0, ramas=self.ramas.valor() if estribo else 2,
                     s_centro=self.s_centro.valor() if estribo else 0.0,
                     zona_extremo=self.zona.valor() if estribo else 0.0,
                     bastones_i=bi.valor(), largo_i=li.valor() if bi.valor() else 0.0,
                     bastones_j=bj.valor(), largo_j=lj.valor() if bj.valor() else 0.0,
                     bastones_inf=binf.valor(), largo_inf=linf.valor() if binf.valor() else 0.0)
        if abs(datos["zona_extremo"] - 2 * datos["h"]) < 1e-9:
            datos["zona_extremo"] = 0.0
        return datos

    def _concreto_de(self, datos, base):
        """El Concreto (sin validar) de unos datos de viga, con el f'c, fy y fyt de la sección base."""
        return cc.concreto_viga(base.fc, fy=base.fy, fyt=base.fyt,
                                **{k: v for k, v in datos.items() if k in cc.CAMPOS_VIGA or k in ("acero",
                                                                                                  "acero_estribo")})

    def _vista_previa(self, *_):
        """El despiece y lo necesario con lo que se está escribiendo (sin aplicar)."""
        if self._poniendo or self._concreto is None or self._modelo is None:
            return
        try:
            datos = self._datos()
            editada = self._concreto_de(datos, self._concreto)
        except (ValueError, TypeError):
            return
        self._prueba = None
        if self._diseno is not None:
            from modelo.armado_viga import reevaluar
            try:
                self._prueba = reevaluar(self._modelo, self._diseno, editada)
            except (ValueError, KeyError, ZeroDivisionError, IndexError):
                self._prueba = None
        self._notas(editada)
        self._dibujar(datos)
        self._resumenes(editada)

    def _notas(self, c):
        """Junto a cada bastón y cada separación, lo que hace falta (en rojo si no alcanza)."""
        p = self._prueba
        cantidad = formato.cantidad
        if p is None:
            for _k, _l, nota in self.bastones.values():
                nota.setText("")
            for nota in (self.max_ext, self.max_cen, self.nec_zona):
                nota.setText("")
            self.nota_bastones.setText(_gris("Lo necesario sale del diseño: analiza (▶)."))
            return
        li, lj, linf = cc.largos_bastones(c, p.xi, p.xj)
        for clave, k, largo in (("i", c.bastones_i, li), ("j", c.bastones_j, lj), ("inf", c.bastones_inf, linf)):
            nec = p.necesarios.get(clave)
            nota = self.bastones[clave][2]
            if nec is None:
                nota.setText("")
                continue
            if nec.cantidad is None:
                nota.setText(_gris("ni con 2 capas alcanza", True))
                continue
            if not nec.cantidad and nec.largo <= 0:
                nota.setText(_gris("no hacen falta"))
                continue
            presentes = nec.presentes
            falta_k = (nec.cantidad or 0) > presentes
            falta_l = bool(k) and largo < nec.largo - 1e-6
            texto = f"{nec.cantidad or presentes} de {cantidad(nec.largo, 'longitud')}"
            if nec.cruza:
                texto += " (cruza)"
            nota.setText(_gris(texto, falta_k or falta_l or (nec.cruza and clave == "inf")))
            nota.setToolTip(nec.manda)
        self.nota_bastones.setText(_gris("Lo necesario: cuántos y de qué largo (desde la cara; abajo, el total). "
                                         "Pasa el mouse por encima para ver qué lo manda."))
        zonas = {z.zona: z for z in p.zonas}
        ext = zonas.get("extremos") or zonas.get("")
        cen = zonas.get("centro")
        for nota, z, s in ((self.max_ext, ext, c.s_estribo), (self.max_cen, cen, c.s_centro or c.s_estribo)):
            if z is None or not c.estribo or math.isinf(z.s_maxima):
                nota.setText("" if z is not None else _gris("(uniforme)"))
                continue
            nota.setText(_gris(f"máx {cantidad(z.s_maxima, 'seccion')} · {z.manda}", s > z.s_maxima * (1 + 1e-6)))
            nota.setToolTip("La mayor separación que se permite en la zona: la menor de la que pide Vu, la Tabla "
                            "9.7.6.2.2, la de Av,min y, en pórtico especial, §18.6.4.4 y §18.6.4.6")
        if cc.tiene_zonas(c) and len(p.zonas) > 1:
            self.nec_zona.setText(_gris(f"mín {cantidad(p.zona_minima, 'seccion')}",
                                        cc.zona_extremo(c) < p.zona_minima - 1e-9))
            self.nec_zona.setToolTip("Hasta donde |Vu| baja a φVn del centro (con las 13 combinaciones) y, en pórtico "
                                     "especial, 2h (§18.6.4.1(a))")
        else:
            self.nec_zona.setText("")

    def _resumenes(self, c):
        self.sec_corrido.poner_resumen(f"{c.nx}#{c.barra} abajo · {c.n_sup}#{c.barra_sup} arriba")
        partes = []
        if c.bastones_i:
            partes.append(f"+{c.bastones_i} i")
        if c.bastones_j:
            partes.append(f"+{c.bastones_j} j")
        if c.bastones_inf:
            partes.append(f"+{c.bastones_inf} abajo")
        self.sec_bastones.poner_resumen(" · ".join(partes) or "sin bastones")
        if c.estribo:
            s = formato.compacto(c.s_estribo, "seccion")
            if cc.tiene_zonas(c):
                s += "/" + formato.compacto(c.s_centro, "seccion")
            self.sec_estribos.poner_resumen(f"E#{c.estribo}@{s} · {c.ramas} ramas")
        else:
            self.sec_estribos.poner_resumen("sin estribos")

    def _dibujar(self, datos):
        """El despiece de la viga elegida con los datos que se escriben (pedido del usuario, 2026-12-10: solo
        ella, no toda su viga continua). Su sección sale de la viga continua (lo que pide la continuidad), como
        al aplicar."""
        from modelo.diseno_viga import caras
        from modelo.analisis import geometria
        modelo, eid = self._modelo, self._eid
        try:
            todos = vc.con_continuidad(modelo, {eid: datos})
        except (KeyError, ValueError):
            todos = {eid: datos}
        barras = vc.barras_de(modelo, eid)
        tramos = []
        for k, e in enumerate(barras):
            if e not in modelo.elementos or e != eid:
                continue
            base = vc.seccion(modelo, e)
            try:
                c = self._concreto_de(todos.get(e) or cc.datos_viga(base), base)
            except (ValueError, TypeError):
                c = base
            largo = geometria(modelo, e)[2]
            xi, xj = caras(modelo, e)
            al_reves = False
            if len(barras) > 1:
                vecino = barras[k + 1] if k + 1 < len(barras) else barras[k - 1]
                comun = ({modelo.elementos[e].ni, modelo.elementos[e].nj}
                         & {modelo.elementos[vecino].ni, modelo.elementos[vecino].nj})
                if comun:
                    nodo = comun.pop()
                    lado = "j" if modelo.elementos[e].nj == nodo else "i"
                    al_reves = (lado == "i") if k + 1 < len(barras) else (lado == "j")
            necesarios = None
            if e == eid and self._prueba is not None:
                necesarios = self._prueba.necesarios
            elif self._funcion is not None:
                d, _pista = self._funcion(e)
                if d is not None and not d.error and c == d.concreto:
                    necesarios = d.necesarios
            tramos.append(Tramo(e, largo, xi, xj, al_reves, c, necesarios))
        self.despiece.poner(tramos, eid)
        self._tramo = tramos[0] if tramos else None
        self.pdf.setEnabled(self._tramo is not None)
        self.nota_despiece.setText(_gris("Acero corrido en marrón y bastones en naranja; en trazos, el largo que hace "
                                         "falta (rojo si el bastón no llega o faltan barras)."))
        self.sec_despiece.poner_resumen(f"de {len(barras)} claros" if len(barras) > 1 else "")

    def _guardar_pdf(self):
        """Guarda el detalle de la viga para el plano (interfaz/plano_viga.exportar) y lo abre."""
        from pathlib import Path
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from interfaz import plano_viga
        if self._tramo is None:
            return
        ventana = self.window()
        ruta_modelo = getattr(ventana, "ruta", None)
        carpeta = Path(ruta_modelo).parent if ruta_modelo else Path.home()
        nombre = (f"{Path(ruta_modelo).stem} - " if ruta_modelo else "") + f"Viga {self._eid}.pdf"
        ruta, _ = QFileDialog.getSaveFileName(self, "Guardar el detalle de la viga", str(carpeta / nombre),
                                              "PDF (*.pdf)")
        if not ruta:
            return
        try:
            plano_viga.exportar(ruta, self._modelo, self._eid, self._tramo,
                                archivo=Path(ruta_modelo).name if ruta_modelo else None)
        except OSError as error:
            QMessageBox.warning(self, "Guardar PDF", f"No se pudo guardar el PDF:\n{error}\n\n"
                                "Si está abierto en otro programa, ciérrelo y vuelva a intentarlo.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(ruta))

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

    # ---------- Botones ----------
    def _usar_necesario(self):
        """Llena los bastones y los estribos con lo que hace falta (redondeado); las corridas no cambian."""
        p = self._prueba
        if p is None:
            return
        self._poniendo = True
        try:
            for clave in ("i", "j", "inf"):
                nec = p.necesarios.get(clave)
                cantidad, largo, _nota = self.bastones[clave]
                if nec is None or nec.cantidad is None:
                    continue
                if nec.largo <= 0 and not nec.cantidad:
                    if cantidad.valor() and clave == "inf":
                        cantidad.poner(0)
                    continue
                if nec.cantidad and nec.cantidad > cantidad.valor():
                    cantidad.poner(nec.cantidad)
                if cantidad.valor():
                    nuevo = (min(_arriba(nec.largo, REDONDEO_LARGO), _arriba(p.ln, REDONDEO_LARGO))
                             if clave != "inf" else min(_arriba(nec.largo, REDONDEO_LARGO), p.ln))
                    largo.poner(round(nuevo, 6))
            if self.estribo.currentData():
                zonas = {z.zona: z for z in p.zonas}
                ext = zonas.get("extremos") or zonas.get("")
                if ext is not None and not math.isinf(ext.s_maxima):
                    self.s_estribo.poner(round(max(_abajo(ext.s_maxima, REDONDEO_S), REDONDEO_S), 6))
                cen = zonas.get("centro")
                if cen is not None and not math.isinf(cen.s_maxima):
                    self.s_centro.poner(round(max(_abajo(cen.s_maxima, REDONDEO_S), self.s_estribo.valor()), 6))
                    self.zona.poner(round(_arriba(max(p.zona_minima, REDONDEO_LARGO), REDONDEO_LARGO), 6))
                elif self._centro_igual:
                    self.s_centro.poner(self.s_estribo.valor())
        finally:
            self._poniendo = False
        self._vista_previa()

    def _aplicar(self):
        if self._eid is None or self._concreto is None:
            return
        self.vigas_editadas.emit({self._eid: self._datos()})

    def _buscar(self):
        if self._eid is None:
            return
        barras = [e for e in self._elegidas if cc_viga(self._modelo, e)] or [self._eid]
        if self._eid not in barras:
            barras.append(self._eid)
        self.buscar_armado.emit(barras, int(self.barra_maxima.currentData()))

    def actualizar_unidades(self):
        for campo_ in self.findChildren(CampoNumero):
            campo_.actualizar_unidades()
        self._vista_previa()


def cc_viga(modelo, eid):
    """True si la barra es una viga con sección de viga (se diseña)."""
    from modelo.diseno_viga import seccion_viga
    return modelo is not None and seccion_viga(modelo, eid) is not None
