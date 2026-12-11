"""Panel de Propiedades (derecha): los datos de lo seleccionado, en unidades de pantalla.

- Muestra un nodo, un apoyo, una barra, una carga, un material o una sección. Una sección se ve con
  su dibujo y, si es de concreto, con los botones Ver 2D y Ver 3D del diagrama de interacción.
- Con la herramienta Apoyo activa muestra, en cambio, el panel para elegir el tipo de apoyo; con
  Asignar sección, la sección que se asigna; con Carga en nodo o Carga en barra, el panel con los
  valores de la carga.
- Con un análisis hecho, un nodo (y su apoyo) muestra sus desplazamientos y su reacción. Los
  diagramas de una barra están en el panel Diagrama (abajo), no aquí.
- En una barra, la sección se elige de la lista y sus medidas (b, h, barra, Nx, Ny) se pueden
  cambiar: eso crea (o reutiliza) otra sección solo para esa barra. La ventana hace el cambio.
  Con editable=False (modelo bloqueado por un análisis vigente, o un sistema de vigueta) esos
  controles quedan en gris.
- Editar un material o una sección (desde el Explorador o la ventana Definir) muestra aquí su
  formulario, con Guardar y Cancelar.
- Sin nada seleccionado, el panel queda vacío.
- Sin barra de desplazamiento horizontal: la columna Valor se ajusta al ancho del panel y lo que no
  cabe termina en "…" (el texto completo sale al pasar el mouse).

PanelPropiedades es el contenido; Propiedades es el panel acoplable que lo contiene. Con una columna
de concreto con refuerzo seleccionada aparecen dos pestañas, Datos e Interacción (su diagrama de
interacción); con una losa, Datos y Comprobaciones; con cualquier otra cosa no hay pestañas. La
ventana Definir usa otro PanelPropiedades a su derecha.
"""
import numpy as np
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QDockWidget, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QRadioButton,
                               QScrollArea, QSizePolicy, QTabWidget, QToolButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from calculo.diseno.viga import XI
from calculo.rigidez.barra import angulos
from configuracion import colores, formato
from configuracion import interfaz as ui
from configuracion.formato import FUERZAS, GDL_PANTALLA
from interfaz import textos
from interfaz.iconos import icono
from interfaz.paneles.comprobaciones import PestanaComprobaciones
from interfaz.paneles.diseno_columna import PestanaDisenoColumna
from interfaz.paneles.diseno_viga import PestanaDisenoViga
from interfaz.paneles.comunes import CampoNumero, Lista, a_la_izquierda
from interfaz.paneles.formularios import (BARRAS, FORMULARIOS, VistaSeccion, campo, campo_barras,
                                          campo_seccion)
from interfaz.textos import DIRECCION, UNIDAD_CARGA, donde, texto_carga
from interfaz.ventanas.interaccion import DiagramaInteraccion
from modelo import concreto as cc
from modelo import interaccion as puente
from modelo.analisis import carga_de_peso_propio
from modelo.apoyos import NOMBRES, TIPOS, describir, tipo_de
from modelo.estructura import CargaNodal


def aviso_acero(mat, portico_especial):
    """Aviso de la Tabla 20.2.2.4(a) del ACI 318-19 (PDF p. 378) para un acero de refuerzo, o "": fy
    para flexión y axial hasta 80 ksi en pórticos especiales y 100 ksi en los demás; en pórticos
    especiales, A706 (o A615 Grado 60 que cumpla §20.2.2.5(b), nota [2])."""
    ksi = mat.fy / cc.KSI
    avisos = []
    tope = 80 if portico_especial else 100
    if ksi > tope + 1e-9:
        avisos.append(f"fy > {tope} ksi: no se permite para flexión y axial"
                      + (" en pórticos especiales" if portico_especial else ""))
    if portico_especial and mat.norma == "A615":
        avisos.append("en pórticos especiales se pide A706, o A615 Grado 60 que cumpla §20.2.2.5(b)")
    if ksi > 60 + 1e-9:
        avisos.append("en estribos por cortante se toma fyt = 60 ksi")
    return "; ".join(avisos)


class PanelLosa(QWidget):
    """Herramienta Agregar losa: a qué losa va el paño (una nueva o una que ya existe), la vigueta y las
    viguetas del paño de referencia (si es nueva), y las cargas de área del paño. Después, clic en la
    primera viga de apoyo y en la de enfrente."""
    definir = Signal()                         # abrir Definir → Secciones (para crear la T)

    def __init__(self, parent=None):
        super().__init__(parent)
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        self.paso = QLabel()
        self.paso.setWordWrap(True)
        diseno.addWidget(self.paso)
        forma = QGridLayout()
        self.losa = Lista()
        self.vigueta = Lista()
        self.n = CampoNumero(minimo=1, maximo=1000, entero=True)
        self.n.poner(10)
        self.n.setToolTip("Viguetas en este paño (el de referencia de la losa nueva): s = ancho libre / n, y\n"
                          "esa separación vale para toda la losa (bf sale de s)")
        self.muerta = CampoNumero("carga_area", 0.0, 1e5)
        self.muerta.setToolTip("Carga muerta adicional sobre la losa: baldosas, topping, tabiques… (el peso\n"
                               "propio de la losa lo pone el programa con la vigueta)")
        self.viva = CampoNumero("carga_area", 0.0, 1e5)
        self.viva.setToolTip("Carga viva del paño (ASCE 7-05 Tabla 4-1): va a los casos de viva de la vigueta y,\n"
                             "con todos los paños cargados, al caso Carga viva del modelo 3D")
        definir = QPushButton("Definir…")
        definir.setToolTip("Definir → Secciones: crea la T de la vigueta (clic derecho en Concreto → Nueva T…)")
        definir.clicked.connect(self.definir.emit)
        filas = (("Losa", self.losa), ("Vigueta (T)", self.vigueta), ("Viguetas en el paño", self.n),
                 ("Muerta adicional", self.muerta), ("Viva", self.viva))
        for i, (texto, control) in enumerate(filas):
            forma.addWidget(QLabel(texto), i, 0)
            forma.addWidget(a_la_izquierda(control) if isinstance(control, Lista) else control, i, 1)
        forma.addWidget(definir, 1, 2)
        diseno.addLayout(forma)
        diseno.addStretch(1)
        self.losa.currentIndexChanged.connect(self._cambio_losa)

    def poner(self, modelo, losa, primera):
        """Llena las listas con el modelo; losa: la elegida (None = nueva); primera: la viga ya elegida."""
        self._modelo = modelo
        actual = losa if losa in modelo.losas else None
        self.losa.blockSignals(True)
        self.losa.clear()
        self.losa.addItem("Losa nueva", None)
        for lid, l in modelo.losas.items():
            self.losa.addItem(l.nombre, lid)
        self.losa.setCurrentIndex(max(0, self.losa.findData(actual)))
        self.losa.blockSignals(False)
        elegida = self.vigueta.currentData()
        self.vigueta.clear()
        for sid, sec in modelo.secciones.items():
            if sec.concreto is not None and sec.concreto.forma == "T":
                self.vigueta.addItem(textos.nombre(sec, modelo), sid)
        self.vigueta.setCurrentIndex(max(0, self.vigueta.findData(elegida)))
        self._cambio_losa()
        if not self.vigueta.count():
            self.paso.setText("Primero define la vigueta: una sección T (Definir → Secciones → clic derecho en "
                              "Concreto → Nueva T…)")
        elif primera is None:
            self.paso.setText("Clic sobre la primera viga de apoyo de las viguetas")
        else:
            self.paso.setText(f"Viga {primera} elegida: ahora clic sobre la viga de enfrente (paralela). "
                              "Esc cancela")

    def _cambio_losa(self, *_):
        nueva = self.losa.currentData() is None
        for control in (self.vigueta, self.n):
            control.setEnabled(nueva)

    def valores(self):
        return {"losa": self.losa.currentData(), "vigueta": self.vigueta.currentData(), "n": self.n.valor(),
                "muerta": self.muerta.valor(), "viva": self.viva.valor()}


class PanelApoyo(QWidget):
    """Elegir el tipo de apoyo. Las casillas de los ejes solo muestran lo que restringe cada tipo:
    no se marcan a mano, así solo se pueden asignar combinaciones con sentido."""
    cambiado = Signal(str)

    ICONOS = {"empotrado": "empotrado", "fijo": "apoyo_fijo", "libre": "libre"}

    def __init__(self, parent=None):
        super().__init__(parent)
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        indicacion = QLabel("Tipo de apoyo para los nodos elegidos (elígelos con un clic o una ventana):")
        indicacion.setWordWrap(True)
        diseno.addWidget(indicacion)
        self.grupo = QButtonGroup(self)
        self.opciones = {}
        for tipo in TIPOS:
            boton = QRadioButton(NOMBRES[tipo])
            boton.setIcon(icono(self.ICONOS[tipo]))
            boton.setIconSize(QSize(ui.TAMANO_ICONO, ui.TAMANO_ICONO))
            boton.toggled.connect(lambda activo, t=tipo: activo and self._elegido(t))
            self.grupo.addButton(boton)
            self.opciones[tipo] = boton
            diseno.addWidget(boton)
        diseno.addWidget(QLabel("Restringe:"))
        rejilla = QGridLayout()
        self.casillas = []
        for k, nombre in enumerate(GDL_PANTALLA):
            casilla = QCheckBox(nombre)
            casilla.setEnabled(False)              # solo informa
            rejilla.addWidget(casilla, k // 3, k % 3)
            self.casillas.append(casilla)
        diseno.addLayout(rejilla)
        diseno.addStretch(1)

    def poner(self, tipo):
        """Marca un tipo sin emitir `cambiado`."""
        self.blockSignals(True)
        self.opciones[tipo].setChecked(True)
        self._mostrar_casillas(tipo)
        self.blockSignals(False)

    def _mostrar_casillas(self, tipo):
        for casilla, restringido in zip(self.casillas, TIPOS[tipo]):
            casilla.setChecked(restringido)

    def _elegido(self, tipo):
        self._mostrar_casillas(tipo)
        self.cambiado.emit(tipo)


SIN_SECCION = 0                               # la opción "Sin sección" (los IDs de las secciones empiezan en 1)


class PanelAsignar(QWidget):
    """Herramienta Asignar sección: qué sección se asigna (con su dibujo y su material).

    Cada clic sobre una barra le asigna esta sección y, con ella, su material. Las secciones se
    crean, editan y eliminan en Definir → Secciones. La herramienta Elemento usa otro igual, con su
    propio texto y la opción "Sin sección" al final (sin_seccion=True): la sección de las barras nuevas."""
    cambiado = Signal(object)                  # ID de la sección elegida (SIN_SECCION: sin sección)
    definir = Signal()                         # pedir la ventana de Secciones

    def __init__(self, parent=None, indicacion=None, sin_seccion=False):
        super().__init__(parent)
        self._sin_seccion = sin_seccion
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        indicacion = QLabel(indicacion or "La sección para las barras elegidas (se asigna también su material). "
                                          "Elígelas con un clic o una ventana:")
        indicacion.setWordWrap(True)
        diseno.addWidget(indicacion)
        self.indicacion = indicacion
        self._texto = indicacion.text()
        self.lista = Lista()
        self.lista.currentIndexChanged.connect(self._elegida)
        diseno.addWidget(self.lista, 0, Qt.AlignLeft)
        self.dibujo = VistaSeccion()
        self.dibujo.setFixedHeight(210)
        diseno.addWidget(self.dibujo)
        self.material = QLabel()
        self.material.setWordWrap(True)
        diseno.addWidget(self.material)
        self.vacio = QLabel("Todavía no hay secciones.")
        diseno.addWidget(self.vacio)
        boton = QPushButton("Definir secciones…")
        boton.setToolTip("Crear, editar o eliminar secciones (Definir → Secciones)")
        boton.clicked.connect(self.definir.emit)
        fila = QHBoxLayout()
        fila.addWidget(boton)
        fila.addStretch(1)
        diseno.addLayout(fila)
        diseno.addStretch(1)
        self._modelo = None

    def poner(self, modelo, sid):
        """Llena la lista con las secciones del modelo y marca sid, sin emitir `cambiado`."""
        self._modelo = modelo
        self.lista.blockSignals(True)
        self.lista.clear()
        for s, sec in modelo.secciones.items():
            self.lista.addItem(textos.nombre(sec, modelo), s)
        if self._sin_seccion:
            self.lista.addItem("Sin sección", SIN_SECCION)
            self.lista.setItemData(self.lista.count() - 1, "La barra nace sin material ni sección (se ve en un gris "
                                                           "más claro): se asignan después", Qt.ToolTipRole)
        self.lista.setCurrentIndex(max(0, self.lista.findData(sid)))
        self.lista.blockSignals(False)
        hay = bool(modelo.secciones)
        self.lista.setVisible(hay or self._sin_seccion)
        self.vacio.setVisible(not hay)
        self._dibujar()

    def _elegida(self, *_):
        self._dibujar()
        self.cambiado.emit(self.lista.currentData())

    def _dibujar(self):
        modelo = self._modelo
        sec = modelo.secciones.get(self.lista.currentData()) if modelo is not None else None
        c = sec.concreto if sec is not None else None
        self.dibujo.mostrar(c if c is not None and c.forma in ("rectangular", "T", "viga") else None)
        self.dibujo.setVisible(sec is not None)
        mat = modelo.materiales.get(sec.material) if sec is not None else None
        self.material.setText(f"Material: {textos.nombre(mat)}" if mat else "")


class PanelCargaNodo(QWidget):
    """Valores de la carga en nodo: fuerzas y momentos globales, y si se suman o reemplazan."""

    def __init__(self, parent=None):
        super().__init__(parent)
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        indicacion = QLabel("Carga para los nodos elegidos (ejes globales):")
        indicacion.setWordWrap(True)
        diseno.addWidget(indicacion)
        rejilla = QGridLayout()
        self.campos = []
        for k, nombre in enumerate(FUERZAS):
            caja = campo("fuerza" if k < 3 else "momento", -1e9, 1e9)
            caja.poner(0.0)
            rejilla.addWidget(QLabel(nombre), k, 0)
            rejilla.addWidget(caja, k, 1)
            self.campos.append(caja)
        diseno.addLayout(rejilla)
        self.sumar = QRadioButton("Sumar a la que ya tiene")
        self.reemplazar = QRadioButton("Reemplazar la que tiene")
        self.reemplazar.setChecked(True)
        diseno.addWidget(self.sumar)
        diseno.addWidget(self.reemplazar)
        self.caso = QLabel()
        diseno.addWidget(self.caso)
        diseno.addStretch(1)

    def valores(self):
        return [c.valor() for c in self.campos]


class PanelCargaBarra(QWidget):
    """Valores de la carga en barra: tipo, valor (dos en la trapezoidal), dirección, distancias a y b
    y sumar o reemplazar.

    El tipo se elige con cuatro botones a la vista (uniforme, trapezoidal, puntual y momento
    concentrado), no con una lista: así se ve de entrada qué cargas hay. El activo queda sombreado."""

    TIPOS = (("uniforme", "Uniforme", "Carga uniforme, en toda la barra"),
             ("trapezoidal", "Trapezoidal", "Carga que va en línea recta de w1 en a a w2 en b (con w1 = w2, "
                                            "una uniforme parcial; con w1 = 0, una triangular)"),
             ("puntual", "Puntual", "Fuerza puntual, a una distancia a del nodo i"),
             ("momento", "Momento", "Momento concentrado, a una distancia a del nodo i"))
    NOTAS = {"uniforme": "El signo da el sentido: Z global negativo es hacia abajo.",
             "trapezoidal": "De w1 en a a w2 en b, en línea recta (a y b desde el nodo i; b = 0 es hasta el "
                            "nodo j). El signo da el sentido: Z global negativo es hacia abajo.",
             "puntual": "El signo da el sentido: Z global negativo es hacia abajo.",
             "momento": "Dirección: el eje alrededor del que gira el momento. El signo sigue la regla de "
                        "la mano derecha (el pulgar, hacia el lado positivo del eje)."}

    def __init__(self, parent=None):
        super().__init__(parent)
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.addWidget(QLabel("Carga para las barras elegidas:"))
        fila_tipo = QHBoxLayout()
        grupo = QButtonGroup(self)                 # uno activo a la vez
        self.botones_tipo = {}
        for tipo, nombre, ayuda in self.TIPOS:
            boton = QToolButton()
            boton.setIcon(icono(f"carga_{tipo}"))
            boton.setIconSize(QSize(ui.TAMANO_ICONO, ui.TAMANO_ICONO))
            boton.setText(nombre)
            boton.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            boton.setCheckable(True)
            boton.setToolTip(ayuda)
            boton.clicked.connect(lambda *_, t=tipo: self._cambio_tipo(t))
            grupo.addButton(boton)
            fila_tipo.addWidget(boton)
            self.botones_tipo[tipo] = boton
        fila_tipo.addStretch(1)
        diseno.addLayout(fila_tipo)
        rejilla = QGridLayout()
        self.direccion = Lista()
        for d in ("Z", "X", "Y", "x", "y", "z"):
            self.direccion.addItem(DIRECCION[d], d)
        self.a = campo("longitud", 0.0, 1e4)
        self.a.poner(0.0)
        self.b = campo("longitud", 0.0, 1e4)
        self.b.poner(0.0)
        self.b.setToolTip("Dónde termina la carga, desde el nodo i (0 = hasta el nodo j)")
        self.valor2 = campo("carga_lineal", -1e9, 1e9)
        self.valor2.poner(-10.0)
        self.etiqueta_valor = QLabel("Valor")
        self.etiqueta_valor2 = QLabel("w2 (en b)")
        self.etiqueta_b = QLabel("b (desde el nodo i)")
        self.valores_por_tipo = {}
        self.valor = None
        self._tipo_actual = None
        rejilla.addWidget(self.etiqueta_valor, 0, 0)
        rejilla.addWidget(self.etiqueta_valor2, 1, 0)
        rejilla.addWidget(self.valor2, 1, 1)
        rejilla.addWidget(QLabel("Dirección"), 2, 0)
        rejilla.addWidget(self.direccion, 2, 1, Qt.AlignLeft)
        rejilla.addWidget(QLabel("a (desde el nodo i)"), 3, 0)
        rejilla.addWidget(self.a, 3, 1)
        rejilla.addWidget(self.etiqueta_b, 4, 0)
        rejilla.addWidget(self.b, 4, 1)
        self._rejilla = rejilla
        diseno.addLayout(rejilla)
        self.nota = QLabel()
        self.nota.setWordWrap(True)
        diseno.addWidget(self.nota)
        self.sumar = QRadioButton("Sumar a las que ya tiene")
        self.reemplazar = QRadioButton("Reemplazar las que tiene")
        self.sumar.setChecked(True)
        diseno.addWidget(self.sumar)
        diseno.addWidget(self.reemplazar)
        self.caso = QLabel()
        diseno.addWidget(self.caso)
        diseno.addStretch(1)
        self._cambio_tipo("uniforme")

    def _cambio_tipo(self, tipo):
        """Otro tipo de carga: el campo del valor cambia de unidad (kN/m, kN o kN·m) y recuerda lo
        que se había escrito para cada tipo."""
        self.botones_tipo[tipo].setChecked(True)
        if tipo == self._tipo_actual:
            return
        if self.valor is not None:
            self.valores_por_tipo[self._tipo_actual] = self.valor.valor()
            self._rejilla.removeWidget(self.valor)
            self.valor.deleteLater()
        self.valor = campo(UNIDAD_CARGA[tipo], -1e9, 1e9)
        self.valor.poner(self.valores_por_tipo.get(tipo, -10.0))
        self._rejilla.addWidget(self.valor, 0, 1)
        self._tipo_actual = tipo
        self.a.setEnabled(tipo != "uniforme")
        trapezoidal = tipo == "trapezoidal"
        self.etiqueta_valor.setText("w1 (en a)" if trapezoidal else "Valor")
        for w in (self.etiqueta_valor2, self.valor2, self.etiqueta_b, self.b):
            w.setVisible(trapezoidal)
        self.nota.setText(self.NOTAS[tipo])

    def tipo(self):
        """El tipo elegido: "uniforme", "trapezoidal", "puntual" o "momento"."""
        return self._tipo_actual

    def valores(self):
        """(tipo, valor, dirección, a, valor2, b) en unidades internas. valor2 y b solo cuentan en la
        trapezoidal (b = None: hasta el nodo j)."""
        b = self.b.valor()
        return (self._tipo_actual, self.valor.valor(), self.direccion.currentData(), self.a.valor(),
                self.valor2.valor(), b if b > 0 else None)


class PanelGiro(QWidget):
    """Asignar → Barras → Giro α: el giro de la sección alrededor de su eje x local (en grados), para las
    barras elegidas (b sigue en y local y h en z local, ya girados)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        indicacion = QLabel("Giro α de la sección de las barras elegidas, alrededor de su eje x local (0° = h "
                            "vertical en una viga):")
        indicacion.setWordWrap(True)
        diseno.addWidget(indicacion)
        self.alfa = CampoNumero(minimo=-360.0, maximo=360.0, unidad="°")
        self.alfa.poner(0.0)
        fila = QHBoxLayout()
        fila.addWidget(QLabel("α"))
        fila.addWidget(self.alfa)
        fila.addStretch(1)
        diseno.addLayout(fila)
        diseno.addStretch(1)


def describir_liberaciones(lib):
    """"Articulada en i y en j (My, Mz)", "N en i, Mz en j" o "Ninguna"."""
    from modelo.estructura import FUERZAS_LOCALES
    if not lib or not any(lib):
        return "Ninguna"
    i = [FUERZAS_LOCALES[k] for k in range(6) if lib[k]]
    j = [FUERZAS_LOCALES[k] for k in range(6) if lib[k + 6]]
    if i == j:
        return f"{', '.join(i)} en i y en j"
    return "; ".join(p for p in ((f"{', '.join(i)} en i" if i else ""), (f"{', '.join(j)} en j" if j else "")) if p)


class PanelLiberaciones(QWidget):
    """Asignar → Barras → Liberaciones: qué fuerzas valen cero en cada extremo de las barras elegidas (como
    los releases de ETABS), en sus ejes locales. Atajos para articular (liberar My y Mz) en i, en j o en los
    dos. Se dibujan como una bolita junto al extremo liberado."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from modelo.estructura import FUERZAS_LOCALES
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        indicacion = QLabel("Liberaciones de las barras elegidas (ejes locales; marcada = esa fuerza vale cero en "
                            "ese extremo). Una barra no puede quedar suelta: N, V o T en los dos extremos se rechaza.")
        indicacion.setWordWrap(True)
        diseno.addWidget(indicacion)
        rejilla = QGridLayout()
        rejilla.addWidget(QLabel("Inicio (i)"), 0, 1)
        rejilla.addWidget(QLabel("Fin (j)"), 0, 2)
        self.casillas = [None] * 12
        for k, nombre in enumerate(FUERZAS_LOCALES):
            rejilla.addWidget(QLabel(nombre), k + 1, 0)
            for lado in (0, 1):
                casilla = QCheckBox()
                rejilla.addWidget(casilla, k + 1, lado + 1)
                self.casillas[k + 6 * lado] = casilla
        diseno.addLayout(rejilla)
        fila = QHBoxLayout()
        for texto, cuales in (("Articulada en i", (4, 5)), ("En j", (10, 11)), ("En las dos", (4, 5, 10, 11)),
                              ("Ninguna", ())):
            boton = QPushButton(texto)
            boton.setToolTip("Libera My y Mz (una articulación)" if cuales else "Sin liberaciones")
            boton.clicked.connect(lambda *_, c=cuales: self.poner([k in c for k in range(12)]))
            fila.addWidget(boton)
        fila.addStretch(1)
        diseno.addLayout(fila)
        diseno.addStretch(1)

    def poner(self, lib):
        for casilla, valor in zip(self.casillas, lib or [False] * 12):
            casilla.setChecked(bool(valor))

    def valores(self):
        return [c.isChecked() for c in self.casillas]


class PanelCargaArea(QWidget):
    """Asignar → Paños → Cargas de área: la muerta adicional y la viva de los paños elegidos."""

    def __init__(self, parent=None):
        super().__init__(parent)
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        indicacion = QLabel("Cargas de área de los paños elegidos (reemplazan las que tienen):")
        indicacion.setWordWrap(True)
        diseno.addWidget(indicacion)
        rejilla = QGridLayout()
        self.muerta = CampoNumero("carga_area", 0.0, 1e5)
        self.viva = CampoNumero("carga_area", 0.0, 1e5)
        self.muerta.poner(0.0)
        self.viva.poner(0.0)
        for k, (nombre, caja) in enumerate((("Muerta adicional", self.muerta), ("Viva", self.viva))):
            rejilla.addWidget(QLabel(nombre), k, 0)
            rejilla.addWidget(caja, k, 1)
        diseno.addLayout(rejilla)
        diseno.addStretch(1)


class PanelPropiedades(QWidget):
    ver_diagrama = Signal(int, str)            # ID de la sección y "2D" o "3D"
    asignar_seccion = Signal(int, object)      # ID de la barra y ID de la sección (o None)
    editar_seccion = Signal(int, object)       # ID de la barra y (material, b, h, d, barra, nx, ny)
    guardar_definicion = Signal(object)        # pedido: tipo, familia, modo, ident y valores
    cancelar_definicion = Signal()
    formulario_abierto = Signal()              # se abrió un formulario (Propiedades lo pone a la vista)
    losa_editada = Signal(int, object)         # ID de losa y {dato: valor} (n, referencia, ξ, sostenida…)
    pano_editado = Signal(int, float, float)   # ID de paño, muerta y viva (kN/m²)
    aplicar = Signal()                         # Asignar: "Aplicar a la selección"

    def __init__(self, parent=None):
        super().__init__(parent)
        diseno = QVBoxLayout(self)
        self.titulo = QLabel()
        self.dibujo = VistaSeccion()               # el dibujo de una sección
        self.dibujo.setFixedHeight(210)
        self.arbol = QTreeWidget()
        self.arbol.setColumnCount(2)
        self.arbol.setHeaderLabels(["Propiedad", "Valor"])
        self.arbol.setIndentation(14)
        self.arbol.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.arbol.setTextElideMode(Qt.ElideRight)
        self.arbol.setSelectionMode(QAbstractItemView.NoSelection)    # solo lectura: no se marcan filas
        self.arbol.setFocusPolicy(Qt.NoFocus)
        cabecera = self.arbol.header()
        cabecera.setStretchLastSection(True)
        cabecera.setSectionResizeMode(0, QHeaderView.Interactive)
        self.botones = QWidget()
        fila = QHBoxLayout(self.botones)
        fila.setContentsMargins(0, 0, 0, 0)
        for modo in ("2D", "3D"):
            boton = QPushButton(f"Ver {modo}")
            boton.setToolTip(f"Calcula y dibuja el diagrama de interacción {modo}")
            boton.clicked.connect(lambda *_, m=modo: self.ver_diagrama.emit(self._sid, m))
            fila.addWidget(boton)
        self.panel_apoyo = PanelApoyo()
        self.panel_asignar = PanelAsignar()
        self.panel_elemento = PanelAsignar(
            indicacion="Las barras nuevas llevan esta sección (y su material). Clic en el punto inicial y en el "
                       "final, o escribe sus coordenadas en la barra de comandos:", sin_seccion=True)
        self.panel_carga_nodo = PanelCargaNodo()
        self.panel_carga_barra = PanelCargaBarra()
        self.panel_losa = PanelLosa()
        self.panel_giro = PanelGiro()
        self.panel_area = PanelCargaArea()
        self.panel_liberaciones = PanelLiberaciones()
        # Asignar (menú): el formulario se aplica a lo elegido con este botón
        self.boton_aplicar = QPushButton("Aplicar a la selección")
        self.boton_aplicar.clicked.connect(self.aplicar.emit)
        self._crear_edicion()
        diseno.addWidget(self.titulo)
        diseno.addWidget(self.dibujo)
        diseno.addWidget(self.arbol, 1)
        for panel in (self.panel_apoyo, self.panel_asignar, self.panel_elemento, self.panel_carga_nodo,
                      self.panel_carga_barra, self.panel_losa, self.panel_giro, self.panel_area,
                      self.panel_liberaciones, self.edicion):
            diseno.addWidget(panel, 1)
        diseno.addWidget(self.boton_aplicar)
        diseno.addWidget(self.botones)
        self._sid = None
        self._pedido = None
        self._formulario = None
        self._caso = self._rc = None
        self._vaciar()

    # ---------- Estados ----------
    def _vaciar(self):
        """Todo oculto: lo que se va a mostrar se vuelve a encender."""
        for w in (self.titulo, self.dibujo, self.arbol, self.panel_apoyo, self.panel_asignar, self.panel_elemento,
                  self.panel_carga_nodo, self.panel_carga_barra, self.panel_losa, self.panel_giro, self.panel_area,
                  self.panel_liberaciones,
                  self.edicion, self.botones, self.boton_aplicar):
            w.hide()
        self.arbol.clear()
        self.titulo.setToolTip("")
        self._sid = None

    def mostrar_panel_losa(self, modelo, losa, primera):
        """Lo usa la herramienta Agregar losa."""
        self._vaciar()
        self.titulo.setText("Agregar losa de viguetas")
        self.titulo.show()
        self.panel_losa.poner(modelo, losa, primera)
        self.panel_losa.show()

    def mostrar_panel_apoyo(self, tipo):
        """Lo usa la herramienta Apoyo: en vez de los datos, el panel para elegir el tipo."""
        self._vaciar()
        self.titulo.setText("Apoyo")
        self.titulo.show()
        self.panel_apoyo.poner(tipo)
        self.panel_apoyo.show()

    def mostrar_panel_asignar(self, modelo, sid):
        """Lo usa la herramienta Asignar sección: la sección que se asigna con cada clic."""
        self._vaciar()
        self.titulo.setText("Asignar sección")
        self.titulo.show()
        self.panel_asignar.poner(modelo, sid)
        self.panel_asignar.show()

    def mostrar_panel_elemento(self, modelo, sid, titulo="Agregar elemento", texto=None):
        """Lo usan las herramientas Elemento y Columna: la sección de las barras nuevas."""
        self._vaciar()
        self.titulo.setText(titulo)
        self.titulo.show()
        self.panel_elemento.indicacion.setText(texto or self.panel_elemento._texto)
        self.panel_elemento.poner(modelo, sid)
        self.panel_elemento.show()

    def mostrar_panel_carga(self, tipo, nombre_caso):
        """Lo usan las herramientas de carga: el panel con los valores ("nodo" o "barra")."""
        self._vaciar()
        self.titulo.setText("Carga en nodos" if tipo == "nodo" else "Carga en barras")
        self.titulo.show()
        panel = self.panel_carga_nodo if tipo == "nodo" else self.panel_carga_barra
        panel.caso.setText(f"Caso: {nombre_caso}")
        panel.show()

    def mostrar_panel_giro(self):
        self._vaciar()
        self.titulo.setText("Giro α de la sección")
        self.titulo.show()
        self.panel_giro.show()

    def mostrar_panel_liberaciones(self):
        self._vaciar()
        self.titulo.setText("Liberaciones")
        self.titulo.show()
        self.panel_liberaciones.show()

    def mostrar_panel_area(self):
        self._vaciar()
        self.titulo.setText("Cargas de área")
        self.titulo.show()
        self.panel_area.show()

    def poner_aplicar(self, cuantos, que):
        """El botón de Asignar: "Aplicar a 3 barras" (en gris si no hay nada de ese tipo elegido)."""
        self.boton_aplicar.setText(f"Aplicar a {cuantos} {que}" if cuantos else f"Elige {que} (clic o ventana)")
        self.boton_aplicar.setEnabled(cuantos > 0)
        self.boton_aplicar.show()

    def actualizar_unidades(self):
        """Las unidades cambiaron: los campos (paneles de carga, formulario abierto) muestran el
        mismo valor en las nuevas, y el formulario vuelve a escribir lo calculado."""
        for campo_ in self.findChildren(CampoNumero):
            campo_.actualizar_unidades()
        if self._formulario is not None and self.editando():
            self._formulario.refrescar()

    # ---------- Ayudas ----------
    def _grupo(self, nombre):
        item = QTreeWidgetItem(self.arbol, [nombre])
        item.setFirstColumnSpanned(True)
        item.setExpanded(True)
        return item

    @staticmethod
    def _fila(padre, nombre, valor):
        item = QTreeWidgetItem(padre, [nombre, valor])
        item.setToolTip(1, valor)               # el texto completo, si no cabe

    def _fila_control(self, padre, nombre, control):
        """Una fila con un control en la columna Valor. Qt le da al control todo el ancho de la
        celda: una lista iría creciendo con el panel, así que va con un espacio estirable al lado
        (un CampoNumero ya lo trae)."""
        item = QTreeWidgetItem(padre, [nombre, ""])
        self.arbol.setItemWidget(item, 1, a_la_izquierda(control) if isinstance(control, Lista) else control)
        return control

    @staticmethod
    def _despues(senal, *args):
        """Emite la señal al volver al ciclo de eventos: el panel se rearma después del cambio, y no
        se puede borrar un control mientras todavía está atendiendo su propia señal."""
        QTimer.singleShot(0, lambda: senal.emit(*args))

    def _ver(self, titulo):
        self.titulo.setText(titulo)
        self.titulo.show()
        self.arbol.show()

    # ---------- Mostrar ----------
    def mostrar(self, modelo, item, caso=None, rc=None, editable=True):
        """item: ("nodo", id), ("apoyo", id), ("barra", id), ("carga", id), ("material", id),
        ("seccion", id) o None.

        caso: el caso activo, cuyas cargas se listan (None: no se listan, como en el modo
        Combinaciones); rc: los resultados que se muestran (de un caso o de una combinación), si hay
        análisis; editable: False deja en gris los controles que cambian el modelo."""
        self._vaciar()
        self._caso, self._rc = caso, rc
        tipo, ident = item if item else (None, None)
        if tipo == "nodo" and ident in modelo.nodos:
            self._nodo(modelo, ident)
        elif tipo == "apoyo" and ident in modelo.nodos and any(modelo.nodos[ident].apoyo):
            self._apoyo(modelo, ident)
        elif tipo == "barra" and ident in modelo.elementos:
            self._barra(modelo, ident, editable)
        elif tipo == "carga" and ident in modelo.cargas:
            self._carga(modelo, ident)
        elif tipo == "material" and ident in modelo.materiales:
            self._material(modelo, ident)
        elif tipo == "seccion" and ident in modelo.secciones:
            self._seccion(modelo, ident)
        elif tipo == "losa" and ident in getattr(modelo, "losas", {}):
            self._losa(modelo, ident, editable)
        elif tipo == "pano" and getattr(modelo, "losas", None) and modelo.losa_de_pano(ident) is not None:
            self._pano(modelo, ident, editable)
        self.arbol.resizeColumnToContents(0)

    def mostrar_varios(self, modelo, items):
        """Una selección de varias cosas: cuántas de cada tipo y, de las barras, la sección y el material si
        son los mismos en todas (si no, "varias"). Se asignan desde el menú Asignar."""
        self._vaciar()
        self._caso, self._rc = None, None
        nombres = {"nodo": ("nodo", "nodos"), "apoyo": ("apoyo", "apoyos"), "barra": ("barra", "barras"),
                   "carga": ("carga", "cargas"), "pano": ("paño", "paños"), "losa": ("losa", "losas")}
        cuenta = {}
        for tipo, _ident in items:
            cuenta[tipo] = cuenta.get(tipo, 0) + 1
        partes = [f"{n} {nombres.get(t, (t, t + 's'))[n != 1]}" for t, n in cuenta.items()]
        self._ver(f"{len(items)} elegidos")
        g = self._grupo("Selección")
        for t, n in cuenta.items():
            self._fila(g, nombres.get(t, (t, t))[1].capitalize(), str(n))
        barras = [ident for tipo, ident in items if tipo == "barra" and ident in modelo.elementos]
        if barras:
            g = self._grupo("Barras")
            columnas = sum(1 for e in barras if modelo.es_columna(e))
            self._fila(g, "Columnas", str(columnas))
            self._fila(g, "Vigas y otras", str(len(barras) - columnas))
            secciones = {modelo.elementos[e].seccion for e in barras}
            materiales = {modelo.elementos[e].material for e in barras}
            if len(secciones) == 1:
                sid = next(iter(secciones))
                sec = modelo.secciones.get(sid)
                self._fila(g, "Sección", textos.nombre(sec, modelo) if sec is not None else "sin sección")
            else:
                self._fila(g, "Sección", f"varias ({len(secciones)})")
            if len(materiales) == 1:
                mid = next(iter(materiales))
                mat = modelo.materiales.get(mid)
                self._fila(g, "Material", textos.nombre(mat, modelo) if mat is not None else "sin material")
            else:
                self._fila(g, "Material", f"varios ({len(materiales)})")
            largo = sum(modelo.nodos[modelo.elementos[e].ni].distancia(modelo.nodos[modelo.elementos[e].nj])
                        for e in barras)
            self._fila(g, "Largo total", formato.cantidad(largo, "longitud"))
        self.titulo.setToolTip(", ".join(partes))
        self.arbol.resizeColumnToContents(0)

    # ---------- Losas ----------
    def _losa(self, modelo, lid, editable=True):
        from modelo import losas as ml
        losa = modelo.losas[lid]
        self._ver(losa.nombre)
        r = ml.resumen(modelo, lid)
        g = self._grupo("Losa de viguetas")
        sec = modelo.secciones.get(losa.seccion)
        self._fila(g, "Vigueta", textos.nombre(sec, modelo) if sec else "—")
        self._fila(g, "Paños", ", ".join(map(str, losa.panos)) or "ninguno")
        if "error" in r:
            self._fila(g, "No se puede armar", r["error"])
            return
        self._fila(g, "Separación s", formato.cantidad(r["s"], "seccion"))
        self._fila(g, "bf (de s y la Tabla 6.3.2.1)", formato.cantidad(r["bf"], "seccion"))
        self._fila(g, "Peso propio de la losa", formato.cantidad(ml.peso_por_area(modelo, losa, r["s"]), "carga_area"))
        g = self._grupo("Editable")
        n = CampoNumero(minimo=1, maximo=1000, entero=True)
        n.poner(losa.n_viguetas)
        n.setToolTip("Viguetas en el paño de referencia: s = su ancho libre / n vale para toda la losa")
        n.terminado.connect(lambda: n.valor() != losa.n_viguetas
                            and self._despues(self.losa_editada, lid, {"n_viguetas": n.valor()}))
        self._fila_control(g, "Viguetas en el paño de referencia", n).setEnabled(editable)
        ref = Lista()
        for pid in losa.panos:
            ref.addItem(f"Paño {pid}", pid)
        ref.setCurrentIndex(max(0, ref.findData(ml.paño_referencia(losa))))
        ref.currentIndexChanged.connect(lambda *_: self._despues(self.losa_editada, lid, {"referencia": ref.currentData()}))
        self._fila_control(g, "Paño de referencia", ref).setEnabled(editable)
        xi = Lista()
        for meses, valor in sorted(XI.items()):
            xi.addItem(f"{valor:g} ({meses} meses{' o más' if meses == 60 else ''})", valor)
        xi.setCurrentIndex(max(0, xi.findData(losa.xi)))
        xi.setToolTip("ξ de la Tabla 24.2.4.1.3: duración de la carga sostenida")
        xi.currentIndexChanged.connect(lambda *_: self._despues(self.losa_editada, lid, {"xi": xi.currentData()}))
        self._fila_control(g, "ξ (deflexión diferida)", xi).setEnabled(editable)
        psi = CampoNumero(minimo=0.0, maximo=1.0, decimales=2)
        psi.poner(losa.sostenida)
        psi.setToolTip("Fracción de la viva que es sostenida (la carga de largo plazo es D + ψL).\n"
                       "0.5: la CC-2 de ASCE 7-05 (la de las combinaciones de servicio); 0: solo D")
        psi.terminado.connect(lambda: abs(psi.valor() - losa.sostenida) > 1e-12
                              and self._despues(self.losa_editada, lid, {"sostenida": psi.valor()}))
        self._fila_control(g, "Viva sostenida ψ", psi).setEnabled(editable)
        fragiles = QCheckBox("ℓ/480 (si no, ℓ/240)")
        fragiles.setChecked(losa.fragiles)
        fragiles.setToolTip("Tabla 24.2.2: si la losa sostiene elementos no estructurales que se dañan con\n"
                            "deflexiones grandes (tabiques de bloque), el límite es ℓ/480")
        fragiles.toggled.connect(lambda v: self._despues(self.losa_editada, lid, {"fragiles": bool(v)}))
        self._fila_control(g, "Sostiene elementos que se dañan", fragiles).setEnabled(editable)
        g = self._grupo("Franjas (sistemas de vigueta)")
        for f in r["franjas"]:
            self._fila(g, f.nombre, ", ".join(formato.cantidad(c, "longitud") for c in f.claros)
                       + f" · ancho {formato.cantidad(f.ancho, 'longitud')}")

    def _pano(self, modelo, pid, editable=True):
        from modelo import losas as ml
        lid = modelo.losa_de_pano(pid)
        losa = modelo.losas[lid]
        pano = losa.panos[pid]
        self._ver(f"Paño {pid} — {losa.nombre}")
        r = ml.resumen(modelo, lid)
        g = self._grupo("Paño")
        self._fila(g, "Losa", losa.nombre + (" (paño de referencia)" if ml.paño_referencia(losa) == pid else ""))
        self._fila(g, "Vigas de apoyo", f"{', '.join(map(str, pano.apoyo_a))} y {', '.join(map(str, pano.apoyo_b))}")
        if "error" not in r and pid in r["panos"]:
            datos = r["panos"][pid]
            geo = datos["geo"]
            self._fila(g, "Claro (de eje a eje)", formato.cantidad(geo.claro, "longitud"))
            self._fila(g, "ℓn (de cara a cara)", formato.cantidad(geo.claro_libre, "longitud"))
            self._fila(g, "Ancho (a lo largo de las vigas)", formato.cantidad(geo.u1 - geo.u0, "longitud"))
            laterales = [", ".join(map(str, x)) if x else "no hay (borde libre)" for x in (geo.lateral_0, geo.lateral_1)]
            self._fila(g, "Vigas laterales", f"{laterales[0]}; {laterales[1]}")
            self._fila(g, "Viguetas", str(len(datos["viguetas"])))
            if datos["bordes"] is not None:
                self._fila(g, "Distancia libre en los bordes",
                           " y ".join(formato.cantidad(b, "seccion") for b in datos["bordes"]))
        elif "error" in r:
            self._fila(g, "No se puede armar", r["error"])
        g = self._grupo("Cargas de área")
        muerta, viva = CampoNumero("carga_area", 0.0, 1e5), CampoNumero("carga_area", 0.0, 1e5)
        muerta.poner(pano.muerta)
        viva.poner(pano.viva)

        def cambio():
            if abs(muerta.valor() - pano.muerta) > 1e-12 or abs(viva.valor() - pano.viva) > 1e-12:
                self._despues(self.pano_editado, pid, muerta.valor(), viva.valor())
        muerta.terminado.connect(cambio)
        viva.terminado.connect(cambio)
        self._fila_control(g, "Muerta adicional", muerta).setEnabled(editable)
        self._fila_control(g, "Viva", viva).setEnabled(editable)

    def _nodo(self, modelo, nid):
        n = modelo.nodos[nid]
        self._ver(f"Nodo {nid}")
        g = self._grupo("Posición")
        for eje, valor in zip("XYZ", n.coords):
            self._fila(g, eje, formato.cantidad(valor, "longitud"))
        g = self._grupo("Apoyo")
        self._fila(g, "Tipo", describir(n.apoyo).capitalize())
        if tipo_de(n.apoyo) != "libre":
            for nombre, restringido in zip(GDL_PANTALLA, n.apoyo):
                self._fila(g, nombre, "restringido" if restringido else "libre")
        self._cargas(modelo, "nodo", nid)
        barras = modelo.elementos_conectados(nid)
        self._fila(self._grupo("Conexiones"), "Barras", ", ".join(map(str, barras)) or "ninguna")
        rc = self._rc
        if rc is not None and nid in rc.deformacion.desplazamientos:
            g = self._grupo(f"Desplazamientos ({rc.nombre})")
            g.setToolTip(0, "Del análisis con la inercia bruta Ig; las fuerzas y reacciones, del de resistencia "
                            "(0.70·Ig en columnas y 0.35·Ig en vigas de concreto)")
            for k, (nombre, valor) in enumerate(zip(GDL_PANTALLA, rc.deformacion.desplazamientos[nid])):
                self._fila(g, nombre, formato.cantidad(valor, "desplazamiento") if k < 3
                           else f"{formato.numero(valor, 6)} rad")
            self._reaccion(nid)

    def _reaccion(self, nid):
        rc = self._rc
        if rc is not None and nid in rc.res.reacciones:
            g = self._grupo(f"Reacción ({rc.nombre})")
            for k, (nombre, valor) in enumerate(zip(FUERZAS, rc.res.reacciones[nid])):
                self._fila(g, nombre, formato.cantidad(valor, "fuerza" if k < 3 else "momento"))

    def _apoyo(self, modelo, nid):
        """El apoyo de un nodo, como objeto aparte: se puede seleccionar y eliminar solo (Supr)."""
        n = modelo.nodos[nid]
        self._ver(f"Apoyo del nodo {nid}")
        g = self._grupo("Apoyo")
        self._fila(g, "Tipo", describir(n.apoyo).capitalize())
        for nombre, restringido in zip(GDL_PANTALLA, n.apoyo):
            self._fila(g, nombre, "restringido" if restringido else "libre")
        self._reaccion(nid)

    def _cargas(self, modelo, tipo, ident):
        """Las cargas del nodo o la barra en el caso activo (ninguna si se ve una combinación). En el
        caso de peso propio, la barra muestra el suyo, que es automático."""
        if self._caso is None or self._caso not in modelo.casos:
            return
        ids = modelo.cargas_en(tipo, ident, self._caso)
        propio = carga_de_peso_propio(modelo, ident, self._caso) if tipo == "barra" else None
        if ids or propio is not None:
            g = self._grupo(f"Cargas ({modelo.casos[self._caso].nombre})")
            if propio is not None:
                self._fila(g, "Peso propio (A·γ)", texto_carga(propio))
            for cid in ids:
                self._fila(g, f"Carga {cid}", texto_carga(modelo.cargas[cid]))

    def _carga(self, modelo, cid):
        c = modelo.cargas[cid]
        self._ver(f"Carga {cid}")
        g = self._grupo("Carga")
        self._fila(g, "Caso", modelo.casos[c.caso].nombre)
        self._fila(g, "En", donde(c))
        if isinstance(c, CargaNodal):
            for k, (nombre, valor) in enumerate(zip(FUERZAS, c.fuerzas)):
                self._fila(g, nombre, formato.cantidad(valor, "fuerza" if k < 3 else "momento"))
        else:
            self._fila(g, "Tipo", c.tipo)
            if c.tipo == "trapezoidal":
                self._fila(g, "w1 (en a)", formato.cantidad(c.valor, UNIDAD_CARGA[c.tipo]))
                self._fila(g, "w2 (en b)", formato.cantidad(c.valor2, UNIDAD_CARGA[c.tipo]))
            else:
                self._fila(g, "Valor", formato.cantidad(c.valor, UNIDAD_CARGA[c.tipo]))
            self._fila(g, "Dirección", DIRECCION[c.direccion])
            if c.tipo != "uniforme":
                self._fila(g, "a (desde el nodo i)", formato.cantidad(c.a, "longitud"))
            if c.tipo == "trapezoidal":
                self._fila(g, "b (desde el nodo i)", formato.cantidad(c.b, "longitud"))

    def _barra(self, modelo, eid, editable=True):
        el = modelo.elementos[eid]
        ni, nj = modelo.nodos[el.ni], modelo.nodos[el.nj]
        self._ver(f"Elemento {eid}")
        beta, gamma, largo = angulos(ni.coords, nj.coords)
        g = self._grupo("Geometría")
        self._fila(g, "Nodos", f"{el.ni} → {el.nj}")
        self._fila(g, "Longitud", formato.cantidad(largo, "longitud"))
        self._fila(g, "α (giro de la sección)", f"{el.alfa:g}°")
        self._fila(g, "Liberaciones", describir_liberaciones(el.liberaciones))
        self._fila(g, "β", f"{formato.numero(np.degrees(beta), 2)}°")      # sin "-0.00"
        self._fila(g, "γ", f"{formato.numero(np.degrees(gamma), 2)}°")
        if modelo.es_columna(eid):
            self._fila(g, "Tipo", "columna (vertical)")
        g = self._grupo("Material")
        if el.material is None:
            self._fila(g, "Material", "sin asignar")
        else:
            mat = modelo.materiales[el.material]
            self._fila(g, "Nombre", textos.nombre(mat))
            self._fila(g, "E", formato.cantidad(mat.e, "esfuerzo"))
            self._fila(g, "G", formato.cantidad(mat.g, "esfuerzo"))
        g = self._grupo("Sección")
        lista = Lista()
        lista.addItem("sin asignar", None)
        for sid, sec in modelo.secciones.items():
            lista.addItem(textos.nombre(sec, modelo), sid)
        lista.setCurrentIndex(max(0, lista.findData(el.seccion)))
        lista.currentIndexChanged.connect(
            lambda *_: self._despues(self.asignar_seccion, eid, lista.currentData()))
        lista.setEnabled(editable)
        self._fila_control(g, "Sección", lista)
        if el.seccion is None:
            self._cargas(modelo, "barra", eid)
            return
        sec = modelo.secciones[el.seccion]
        c = sec.concreto
        if c is not None and c.forma == "rectangular":
            self._medidas(g, eid, el, sec, editable)
        elif c is not None and c.forma == "T":                 # sus medidas se editan en Definir
            self._fila(g, "bw × h", f"{formato.cantidad(c.b, 'seccion', False)} × {formato.cantidad(c.h, 'seccion')}")
            self._fila(g, "bf × hf", f"{formato.cantidad(c.bf, 'seccion', False)} × {formato.cantidad(c.hf, 'seccion')}")
            self._fila(g, "Barras abajo", f"{c.nx} #{c.barra}  (se edita en Definir → Secciones)")
            self._fila(g, "Barras arriba", f"{c.n_sup} #{c.barra_sup}" if c.n_sup else "ninguna")
        elif c is not None and c.forma == "viga":              # su acero se edita en la pestaña Diseño
            self._fila(g, "b × h", f"{formato.cantidad(c.b, 'seccion', False)} × {formato.cantidad(c.h, 'seccion')}")
            self._filas_barras_viga(g, c)
            self._filas_estribos(g, c)
        self._fila(g, "A", formato.cantidad(sec.a, "area"))
        for nombre in ("iy", "iz", "j"):
            self._fila(g, nombre.capitalize() if nombre != "j" else "J", formato.cantidad(getattr(sec, nombre), "inercia"))
        self._cargas(modelo, "barra", eid)

    def _medidas(self, g, eid, el, sec, editable=True):
        """b, h, barra, Nx y Ny editables. Cambiar uno pide otra sección para esta barra."""
        c = sec.concreto
        b, h = campo_seccion(), campo_seccion()
        b.poner(c.b)
        h.poner(c.h)
        barra = Lista()
        for n in BARRAS:
            barra.addItem(f"#{n}", n)
        barra.setCurrentIndex(max(0, barra.findData(c.barra)))
        nx, ny = campo_barras(), campo_barras()
        nx.poner(c.nx)
        ny.poner(c.ny)
        material = sec.material if sec.material is not None else el.material

        def cambio(*_):
            nuevos = (material, b.valor(), h.valor(), c.d, barra.currentData(), nx.valor(), ny.valor(), c.fy)
            actuales = (material, c.b, c.h, c.d, c.barra, c.nx, c.ny, c.fy)
            if any(abs(x - y) > 1e-9 if isinstance(x, float) else x != y for x, y in zip(nuevos, actuales)):
                self._despues(self.editar_seccion, eid, nuevos + (c.acero,))     # con el mismo acero

        for nombre, caja in (("b", b), ("h", h), ("Barra", barra), ("Nx", nx), ("Ny", ny)):
            caja.setEnabled(editable)
            self._fila_control(g, nombre, caja)
        for caja in (b, h, nx, ny):
            caja.terminado.connect(cambio)
        barra.currentIndexChanged.connect(cambio)

    def _filas_barras_viga(self, g, c):
        """Las barras de una sección de viga: las corridas y los bastones (acero por partes)."""
        self._fila(g, "Barras abajo", f"{c.nx} #{c.barra} corridas"
                   + (f" +{c.bastones_inf} ({formato.cantidad(c.largo_inf, 'longitud')} centrados)"
                      if c.bastones_inf else ""))
        self._fila(g, "Barras arriba", f"{c.n_sup} #{c.barra_sup} corridas")
        if c.bastones_i or c.bastones_j:
            self._fila(g, "Bastones arriba", self._texto_bastones_arriba(c))

    @staticmethod
    def _texto_bastones_arriba(c):
        """«+3 #8 en i (1.45 m) y +3 en j (1.45 m)»: cuántos y su largo desde la cara (ℓn/3 si no se dio)."""
        def uno(k, largo, lado):
            return f"+{k} en {lado} (" + (formato.cantidad(largo, "longitud") if largo else "ℓn/3") + ")"
        partes = [uno(k, largo, lado) for k, largo, lado in ((c.bastones_i, c.largo_i, "i"),
                                                              (c.bastones_j, c.largo_j, "j")) if k]
        return f"#{c.barra_sup}: " + " y ".join(partes)

    def _filas_estribos(self, g, c):
        """Los estribos de una sección de viga: «#4 a 13.0 cm, 2 ramas» o, en zonas, con los nombres de la
        pestaña Diseño y de Nueva viga…: la separación en los extremos y en el centro (de un estribo al
        siguiente, a lo largo) y la distancia de extremos (desde cada cara de columna)."""
        if not c.estribo:
            self._fila(g, "Estribos", "sin estribos")
        elif not cc.tiene_zonas(c):
            self._fila(g, "Estribos", f"#{c.estribo} a {formato.cantidad(c.s_estribo, 'seccion')}, {c.ramas} ramas")
        else:
            self._fila(g, "Estribos", f"#{c.estribo}, {c.ramas} ramas")
            self._fila(g, "Separación en los extremos", formato.cantidad(c.s_estribo, "seccion"))
            self._fila(g, "Separación en el centro", formato.cantidad(c.s_centro, "seccion"))
            self._fila(g, "Distancia de extremos", formato.cantidad(cc.zona_extremo(c), "seccion")
                       + ("" if c.zona_extremo else " (2h)"))

    def _material(self, modelo, mid):
        mat = modelo.materiales[mid]
        familia = cc.familia_material(mat)
        self._ver(textos.nombre(mat))
        g = self._grupo("Material")
        self._fila(g, "Familia", cc.nombre_familia(familia))
        if familia == "acero":                    # acero de refuerzo: fy, norma y Es (fijo)
            grado = cc.grado_de(mat.fy)
            self._fila(g, "fy", formato.cantidad(mat.fy, "esfuerzo") + (f" (Grado {grado})" if grado else ""))
            self._fila(g, "Norma", f"ASTM {mat.norma}" if mat.norma else "—")
            self._fila(g, "Es (§20.2.2.2)", formato.cantidad(cc.ES, "esfuerzo"))
            aviso = aviso_acero(mat, modelo.portico_especial)
            if aviso:
                self._fila(g, "Aviso", aviso)
        else:
            if familia == "concreto":
                self._fila(g, "f'c", formato.cantidad(mat.fc, "esfuerzo"))
            self._fila(g, "E", formato.cantidad(mat.e, "esfuerzo"))
            self._fila(g, "G", formato.cantidad(mat.g, "esfuerzo"))
            if familia == "concreto":
                self._fila(g, "ν", f"{cc.POISSON:g}")
            self._fila(g, "γ (peso propio)", formato.cantidad(mat.gamma, "peso_unitario"))
        barras, secciones = cc.uso_material(modelo, mid)
        g = self._grupo("Uso")
        self._fila(g, "Barras", ", ".join(map(str, barras)) or "ninguna")
        self._fila(g, "Secciones", ", ".join(textos.nombre(modelo.secciones[s], modelo) for s in secciones)
                   or "ninguna")

    def _seccion(self, modelo, sid):
        sec = modelo.secciones[sid]
        self._ver(textos.nombre(sec, modelo))
        c = sec.concreto
        if c is not None and c.forma in ("rectangular", "T", "viga"):
            self.dibujo.mostrar(c)
            self.dibujo.show()
        g = self._grupo("Sección")
        self._fila(g, "Familia", cc.nombre_familia(cc.familia_seccion(sec)))
        mat = modelo.materiales.get(sec.material)
        self._fila(g, "Material", textos.nombre(mat) if mat else "sin material")
        self._fila(g, "A", formato.cantidad(sec.a, "area"))
        for nombre in ("iy", "iz", "j"):
            self._fila(g, nombre.capitalize() if nombre != "j" else "J", formato.cantidad(getattr(sec, nombre), "inercia"))
        self._fila(g, "Barras", ", ".join(map(str, cc.uso_seccion(modelo, sid))) or "ninguna")
        if c is None:
            return
        g = self._grupo("Concreto y refuerzo")
        if c.forma == "viga":                    # se diseña en la pestaña Diseño: sin diagrama de interacción
            self._fila(g, "Forma", "viga rectangular")
            self._fila(g, "b × h", f"{formato.cantidad(c.b, 'seccion', False)} × {formato.cantidad(c.h, 'seccion')}")
            self._fila(g, "Recubrimiento libre", formato.cantidad(c.recubrimiento, "seccion"))
            self._filas_estribos(g, c)
            self._fila(g, "f'c", formato.cantidad(c.fc, "esfuerzo"))
            mayor = cc.en_tramo(c, c.nx + c.bastones_inf, c.n_sup + max(c.bastones_i, c.bastones_j))
            for arriba in (False, True):
                _por_capa, capas = cc.capas_viga(mayor, arriba)
                dt, d = cc.peraltes_viga(c, arriba)
                lado, signo = ("arriba", "−") if arriba else ("abajo", "+")
                n, numero = (c.n_sup, c.barra_sup) if arriba else (c.nx, c.barra)
                texto = f"{n} #{numero} corridas" + (f" (con los bastones, {capas} capas)" if capas > 1 else "")
                self._fila(g, f"Barras {lado}", texto)
                if arriba and (c.bastones_i or c.bastones_j):
                    self._fila(g, "Bastones arriba", self._texto_bastones_arriba(c))
                if not arriba and c.bastones_inf:
                    self._fila(g, "Bastones abajo", f"+{c.bastones_inf} #{c.barra}, "
                                                    f"{formato.cantidad(c.largo_inf, 'longitud')} centrados")
                self._fila(g, f"As {lado} (corridas)",
                           formato.cantidad(cc.area_superior(c) if arriba else cc.area_inferior(c), "area"))
                self._fila(g, f"d{signo} (corridas, al centroide)", formato.cantidad(d, "seccion")
                           + (f"  ·  dt{signo} {formato.cantidad(dt, 'seccion')}" if abs(dt - d) > 1e-9 else ""))
            self._fila(g, "Acero (barras)", self._nombre_acero(modelo, c.acero, c.fy))
            if c.estribo:
                self._fila(g, "Acero (estribos)", self._nombre_acero(modelo, c.acero_estribo, c.fyt))
            return
        if c.forma == "T":                       # vigas y viguetas: sin diagrama de interacción
            yb = cc.centroide(c)
            self._fila(g, "Forma", "T")
            self._fila(g, "bw × h", f"{formato.cantidad(c.b, 'seccion', False)} × {formato.cantidad(c.h, 'seccion')}")
            self._fila(g, "bf × hf", f"{formato.cantidad(c.bf, 'seccion', False)} × {formato.cantidad(c.hf, 'seccion')}")
            self._fila(g, "yb (centroide, desde abajo)", formato.cantidad(yb, "seccion"))
            self._fila(g, "Recubrimiento libre", formato.cantidad(c.recubrimiento, "seccion"))
            self._fila(g, "Estribos", f"#{c.estribo} a {formato.cantidad(c.s_estribo, 'seccion')}"
                       if c.estribo else "sin estribos")
            self._fila(g, "f'c", formato.cantidad(c.fc, "esfuerzo"))
            self._fila(g, "Barras abajo", f"{c.nx} #{c.barra}")
            self._fila(g, "As abajo", formato.cantidad(cc.area_inferior(c), "area"))
            self._fila(g, "d+ (momento positivo)", formato.cantidad(cc.peralte_positivo(c), "seccion"))
            if c.n_sup:
                self._fila(g, "Barras arriba", f"{c.n_sup} #{c.barra_sup}")
                self._fila(g, "As arriba", formato.cantidad(cc.area_superior(c), "area"))
                self._fila(g, "d− (momento negativo)", formato.cantidad(cc.peralte_negativo(c), "seccion"))
            else:
                self._fila(g, "Barras arriba", "ninguna")
            self._fila(g, "Acero (barras)", self._nombre_acero(modelo, c.acero, c.fy))
            if c.estribo:
                self._fila(g, "Acero (estribos)", self._nombre_acero(modelo, c.acero_estribo, c.fyt))
            return
        if c.forma == "circular":
            self._fila(g, "Forma", "circular")
            self._fila(g, "D", formato.cantidad(c.D, "seccion"))
        else:
            self._fila(g, "Forma", "rectangular")
            self._fila(g, "b × h", f"{formato.cantidad(c.b, 'seccion', False)} × {formato.cantidad(c.h, 'seccion')}")
        self._fila(g, "d (al centro de las barras)", formato.cantidad(c.d, "seccion"))
        self._fila(g, "f'c", formato.cantidad(c.fc, "esfuerzo"))
        try:
            p = puente.propiedades(c)
        except ValueError as e:
            self._fila(g, "Datos inválidos", str(e))
            return
        self._fila(g, "Barras de refuerzo", f"{p['nbarras']} #{c.barra}")
        self._fila(g, "As", formato.cantidad(p["As_total"].to("m^2").magnitude, "area"))
        aviso = (puente.aviso_cuantia(p["cuantia"], modelo.portico_especial)
                 if puente.usada_en_columna(modelo, sid) else "")        # la regla es de columnas
        self._fila(g, "Cuantía ρ", f"{p['cuantia']:.2f} %" + (f": {aviso}" if aviso else ""))
        self._fila(g, "β1", f"{p['beta1']:.3f}")
        self._fila(g, "Acero", self._nombre_acero(modelo, c.acero, p["fy"].to("kN/m^2").magnitude))
        self._sid = sid
        self.botones.show()

    @staticmethod
    def _nombre_acero(modelo, acero, fy):
        """"Acero Grado 60 (fy 414 MPa)": el acero de la sección o, si no tiene (de antes), su fy."""
        mat = modelo.materiales.get(acero)
        return textos.nombre(mat) if cc.es_acero(mat) else f"fy {formato.cantidad(fy, 'esfuerzo')}"

    # ---------- Editar un material o una sección ----------
    def _crear_edicion(self):
        self.edicion = QWidget()
        diseno = QVBoxLayout(self.edicion)
        diseno.setContentsMargins(0, 0, 0, 0)
        self._desplazable = QScrollArea()
        self._desplazable.setWidgetResizable(True)
        self._desplazable.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._desplazable.setFrameShape(QScrollArea.NoFrame)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color: {colores.INTERFAZ_DESHABILITADO};")
        guardar = QPushButton("Guardar")
        guardar.setDefault(True)
        guardar.clicked.connect(self._guardar)
        cancelar = QPushButton("Cancelar")
        cancelar.clicked.connect(self.cancelar_definicion.emit)
        botones = QHBoxLayout()
        botones.addStretch(1)
        botones.addWidget(cancelar)
        botones.addWidget(guardar)
        diseno.addWidget(self._desplazable, 1)
        diseno.addWidget(self.error)
        diseno.addLayout(botones)

    def editar(self, modelo, pedido):
        """Muestra el formulario del pedido: {"tipo": "material"|"seccion", "familia": ...,
        "modo": "nuevo"|"editar"|"copiar", "ident": ID o None}."""
        self._vaciar()
        tipo, familia, modo, ident = pedido["tipo"], pedido["familia"], pedido["modo"], pedido["ident"]
        forma = pedido.get("forma")                       # la T y la viga tienen su propio formulario
        formulario = FORMULARIOS[(tipo, familia, forma) if forma in ("T", "viga") else (tipo, familia)](modelo)
        objeto = (modelo.materiales if tipo == "material" else modelo.secciones).get(ident)
        if objeto is not None:
            formulario.cargar(objeto)
            nombre = getattr(formulario, "nombre", None)
            # La copia de un nombre propio lleva "(copia)"; la de uno automático sigue automática
            if modo == "copiar" and isinstance(nombre, QLineEdit) and nombre.text():
                nombre.setText(f"{nombre.text()} (copia)")
        if modo == "editar":
            titulo = f"Editar: {textos.nombre(objeto, modelo)}"
        elif modo == "copiar":
            titulo = f"Copia de {textos.nombre(objeto, modelo)}"
        else:
            titulo = (("Nuevo material: " if tipo == "material" else "Nueva sección: ") + cc.nombre_familia(familia)
                      + (" T" if es_t else ""))
        self.titulo.setText(titulo)
        self.titulo.show()
        self._pedido, self._formulario = dict(pedido), formulario
        self._desplazable.setWidget(formulario)
        self.error.clear()
        self.edicion.show()
        self.formulario_abierto.emit()

    def editando(self):
        return self.edicion.isVisible()

    def mostrar_error(self, texto):
        self.error.setText(texto)

    def _guardar(self):
        error = self._formulario.error() if self._formulario else "Nada que guardar"
        if error:
            self.mostrar_error(error)
            return
        self.guardar_definicion.emit({**self._pedido, "valores": self._formulario.valores()})


class Propiedades(QDockWidget):
    """El panel acoplable de la derecha, "Propiedades": un PanelPropiedades (la pestaña "Datos") y,
    solo cuando aplica, la pestaña Interacción con el diagrama de interacción de la columna elegida
    (barra vertical de concreto con refuerzo), que se calcula al abrir la pestaña. Si no aplica, no hay
    pestañas a la vista. La primera pestaña se llama "Datos" para no repetir el nombre del panel
    (decisión del usuario, noviembre de 2026).

    Con la pestaña Interacción a la vista el panel necesita más ancho para que el diagrama se
    aprecie: avisa con `interaccion_a_la_vista` y la ventana lo ensancha, y lo devuelve a su ancho al
    volver a Datos (o al dejar de tener una columna elegida)."""
    interaccion_a_la_vista = Signal(bool)      # True: se abrió la pestaña Interacción; False: se dejó

    def __init__(self, parent=None):
        super().__init__("Propiedades", parent)
        self.setObjectName("propiedades")
        self.panel = PanelPropiedades()
        self.interaccion = DiagramaInteraccion(con_modo=True, con_barra=False)   # solo muestra: no edita
        self._activa = None
        # Que la pestaña no ensanche el panel al aparecer: toma el ancho que haya
        self.interaccion.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.comprobaciones = PestanaComprobaciones()
        self.diseno_viga = PestanaDisenoViga()
        self.diseno_columna = PestanaDisenoColumna()
        self.pestanas = QTabWidget()
        self.pestanas.setDocumentMode(True)
        self.pestanas.addTab(self.panel, "Datos")
        self.pestanas.setTabToolTip(0, "Los datos de lo seleccionado")
        self.pestanas.addTab(self.interaccion, "Interacción")
        self.pestanas.addTab(self.comprobaciones, "Comprobaciones")
        self.pestanas.addTab(self.diseno_viga, "Diseño")
        self.pestanas.addTab(self.diseno_columna, "Diseño")
        self.pestanas.setTabToolTip(1, "Diagrama de interacción (flexocompresión) de la sección de la "
                                       "columna elegida. Solo para columnas de concreto con refuerzo")
        self.pestanas.setTabToolTip(2, "Diseño de la vigueta de la losa: Mu, Vu, Ma y deflexiones de todos sus "
                                       "sistemas, y las comprobaciones del ACI 318-19 (verde cumple, rojo no)")
        self.pestanas.setTabToolTip(3, "Diseño de la viga elegida: flexión, cortante y deflexión por carga muerta con "
                                       "las 13 combinaciones (verde cumple, rojo no), y su acero editable")
        self.pestanas.setTabToolTip(4, "Estribos de la columna elegida: cortante en las dos direcciones (con Ve por "
                                       "capacidad en pórtico especial), confinamiento y separaciones (verde cumple, "
                                       "rojo no). Solo muestra: los estribos se cambian en Definir → Secciones")
        for indice in (1, 2, 3, 4):
            self.pestanas.setTabVisible(indice, False)
        self.pestanas.tabBar().hide()              # una sola pestaña: no hace falta mostrarla
        self.pestanas.currentChanged.connect(self._cambio_pestana)
        self.setWidget(self.pestanas)
        self._columna = None                       # sección de la columna elegida, o None
        self._barra = None                         # ID de esa columna
        self._puntos = None                        # función ID de barra -> puntos Pu–Mu (None: editando)
        self._con_interaccion = False              # hay una pestaña que no es Datos a la vista (panel ancho)
        self._pestana_preferida = 0                # la última pestaña que eligió el usuario
        self._cambiando = False                    # True mientras el programa (no el usuario) cambia la pestaña
        self._losa = None                          # (modelo, ID de losa, función ID -> DisenoLosa, editable) o None
        self._viga = None                          # (modelo, ID de la viga, función ID -> (DisenoViga, pista), editable)
        self._diseno_col = None                    # (modelo, ID de la columna, función ID -> (DisenoColumna, pista))
        self._elegidas = []                        # las barras elegidas (unir una viga continua, buscar el acero)
        # Atajos al contenido (la ventana los usa como si fueran del panel acoplable)
        p = self.panel
        self.ver_diagrama, self.asignar_seccion, self.editar_seccion = p.ver_diagrama, p.asignar_seccion, p.editar_seccion
        self.guardar_definicion, self.cancelar_definicion = p.guardar_definicion, p.cancelar_definicion
        self.arbol, self.panel_apoyo, self.panel_asignar, self.titulo = p.arbol, p.panel_apoyo, p.panel_asignar, p.titulo
        self.panel_elemento = p.panel_elemento
        self.panel_losa, self.losa_editada, self.pano_editado = p.panel_losa, p.losa_editada, p.pano_editado
        self.vigueta_editada = self.comprobaciones.vigueta_editada
        dv = self.diseno_viga
        self.vigas_editadas, self.unir_continua, self.separar_continua = (dv.vigas_editadas, dv.unir_continua,
                                                                          dv.separar_continua)
        self.buscar_armado, self.viga_elegida = dv.buscar_armado, dv.viga_elegida
        self.fragiles_cambiado = self.diseno_viga.fragiles_cambiado
        p.formulario_abierto.connect(self._sin_pestanas)

    # ---------- Lo que se muestra (siempre en la pestaña Datos, salvo una columna) ----------
    def mostrar(self, modelo, item, caso=None, rc=None, editable=True, puntos=None, activa=None, losa=None,
                diseno=None, viga=None, columna=None):
        """puntos: función que da los puntos Pu–Mu de una columna (ID de barra -> lista de Demanda),
        o None si no hay resultados a la vista. Se llama solo con la pestaña Interacción abierta.
        activa: clave de la combinación que se ve arriba (sus puntos van en rojo), o None.
        losa: (modelo principal, ID de losa) cuya vigueta se revisa en la pestaña Comprobaciones, o None;
        diseno: función ID de losa -> DisenoLosa (se llama solo con esa pestaña a la vista).
        viga: (función ID de barra -> (DisenoViga o None, pista), editable) para la pestaña Diseño de una
        viga, o None (la función se llama solo con esa pestaña a la vista).
        columna: función ID de barra -> (DisenoColumna o None, pista) para la pestaña Diseño de una columna."""
        self.panel.mostrar(modelo, item, caso, rc, editable)
        self._pestanas_de(modelo, item, editable, puntos, activa, losa, diseno, viga, [item] if item else [], columna)

    def mostrar_varios(self, modelo, items, principal=None, editable=True, puntos=None, activa=None, losa=None,
                       diseno=None, viga=None, columna=None):
        """Varias cosas elegidas: el resumen en Datos, y las pestañas Interacción, Comprobaciones y Diseño
        del principal (el último elegido), como dice `ventana.seleccion`. La selección es aditiva: un clic
        en otra columna la agrega, y antes eso escondía la pestaña con su diagrama."""
        self.panel.mostrar_varios(modelo, items)
        self._pestanas_de(modelo, principal, editable, puntos, activa, losa, diseno, viga, items, columna)

    def _pestanas_de(self, modelo, item, editable, puntos, activa, losa, diseno, viga=None, items=(), columna=None):
        """Las pestañas de item (lo elegido, o el principal de varios): Interacción con una columna,
        Comprobaciones con una losa y Diseño con una viga. items: todo lo elegido (las barras van a Diseño)."""
        self._puntos, self._activa = puntos, activa
        self._elegidas = [i[1] for i in items if i and i[0] == "barra"]
        self._losa = (losa[0], losa[1], diseno, editable) if losa is not None and diseno is not None else None
        self._viga = ((modelo, item[1], viga[0], viga[1]) if viga is not None and self._es_viga(modelo, item)
                      else None)
        seccion = self._seccion_columna(modelo, item)
        self._barra = item[1] if seccion is not None else None
        self._diseno_col = ((modelo, item[1], columna) if columna is not None and seccion is not None
                            and seccion.concreto.forma == "rectangular" else None)
        self._poner_columna(seccion)

    def _sin_pestanas(self, *_):
        """Solo Datos: un formulario o un panel de herramienta ocupan Propiedades."""
        self._losa = self._viga = self._diseno_col = None
        self._poner_columna(None)

    @staticmethod
    def _es_viga(modelo, item):
        """True si item es una barra que no es columna con sección de concreto rectangular o de viga (la
        rectangular, para decir en Diseño que le hace falta una de viga)."""
        if not item or item[0] != "barra" or item[1] not in modelo.elementos or modelo.es_columna(item[1]):
            return False
        sec = modelo.secciones.get(modelo.elementos[item[1]].seccion)
        return sec is not None and sec.concreto is not None and sec.concreto.forma in ("viga", "rectangular")

    def mostrar_panel_apoyo(self, tipo):
        self.panel.mostrar_panel_apoyo(tipo)
        self._sin_pestanas()

    def mostrar_panel_asignar(self, modelo, sid):
        self.panel.mostrar_panel_asignar(modelo, sid)
        self._sin_pestanas()

    def mostrar_panel_elemento(self, modelo, sid, titulo="Agregar elemento", texto=None):
        self.panel.mostrar_panel_elemento(modelo, sid, titulo, texto)
        self._sin_pestanas()

    def mostrar_panel_carga(self, tipo, nombre_caso):
        self.panel.mostrar_panel_carga(tipo, nombre_caso)
        self._sin_pestanas()

    def mostrar_panel_giro(self):
        self.panel.mostrar_panel_giro()
        self._sin_pestanas()

    def mostrar_panel_liberaciones(self):
        self.panel.mostrar_panel_liberaciones()
        self._sin_pestanas()

    def mostrar_panel_area(self):
        self.panel.mostrar_panel_area()
        self._sin_pestanas()

    def mostrar_panel_losa(self, modelo, losa, primera):
        self.panel.mostrar_panel_losa(modelo, losa, primera)
        self._sin_pestanas()

    def editar(self, modelo, pedido):
        self.panel.editar(modelo, pedido)

    def actualizar_unidades(self):
        self.panel.actualizar_unidades()
        self.comprobaciones.actualizar_unidades()
        self.diseno_viga.actualizar_unidades()
        self.diseno_columna.actualizar_unidades()
        if self.pestanas.currentIndex() == 1:      # solo si está a la vista (si no, se calcula al abrirla)
            self._ver_interaccion()
        self._ver_comprobaciones()
        self._ver_diseno_viga()
        self._ver_diseno_columna()

    # ---------- Pestaña Interacción ----------
    @staticmethod
    def _seccion_columna(modelo, item):
        """La sección (de concreto, con refuerzo) si item es una columna; si no, None."""
        if not item or item[0] != "barra" or item[1] not in modelo.elementos:
            return None
        sec = modelo.secciones.get(modelo.elementos[item[1]].seccion)
        if (sec is None or sec.concreto is None or sec.concreto.forma in ("T", "viga")   # sin diagrama
                or not modelo.es_columna(item[1])):
            return None
        return sec

    def _poner_columna(self, seccion):
        """Con una columna (su sección), aparece la pestaña Interacción; con una losa, Comprobaciones;
        sin ninguna, solo se ve Datos (sin barra de pestañas). Se abre la pestaña que el usuario eligió
        la última vez, si está; si eligió una de revisión y hay otra de revisión, esa (así se recorren
        columnas, vigas y losas mirando su revisión); si no, Datos."""
        self._columna = seccion
        visibles = {1: seccion is not None, 2: self._losa is not None, 3: self._viga is not None,
                    4: self._diseno_col is not None}
        self._cambiando = True                     # esconder la pestaña actual también la cambia
        try:
            for indice, ver in visibles.items():
                self.pestanas.setTabVisible(indice, ver)
            self.pestanas.tabBar().setVisible(any(visibles.values()))
            preferida = self._pestana_preferida
            if preferida in (3, 4) and not visibles.get(preferida) and visibles.get(7 - preferida):
                preferida = 7 - preferida          # Diseño de una viga ↔ Diseño de una columna
            if preferida != 0 and not visibles.get(preferida):
                preferida = next((i for i, ver in visibles.items() if ver), 0)
            self.pestanas.setCurrentIndex(preferida)
        finally:
            self._cambiando = False
        self._pestana_a_la_vista()

    def _cambio_pestana(self, *_):
        """El usuario eligió otra pestaña: se recuerda (al elegir otra cosa se vuelve a ella) y se muestra."""
        if self._cambiando:
            return                                 # la pone _poner_columna, que la muestra al terminar
        self._pestana_preferida = self.pestanas.currentIndex()
        self._pestana_a_la_vista()

    def _pestana_a_la_vista(self):
        """Primero se avisa (la ventana ensancha o devuelve el panel: todas las pestañas menos Datos lo
        ensanchan) y después se calcula lo que se ve, que así se dibuja ya con su tamaño."""
        visible = self.pestanas.currentIndex() != 0
        if visible != self._con_interaccion:
            self._con_interaccion = visible
            self.interaccion_a_la_vista.emit(visible)
        self._ver_interaccion()
        self._ver_comprobaciones()
        self._ver_diseno_viga()
        self._ver_diseno_columna()

    def _ver_diseno_columna(self):
        """Revisa (si hace falta) los estribos de las columnas, solo con su pestaña Diseño a la vista."""
        if self.pestanas.currentIndex() != 4 or self._diseno_col is None:
            return
        modelo, eid, funcion = self._diseno_col
        if eid in modelo.elementos:
            self.diseno_columna.mostrar(modelo, eid, funcion)

    def _ver_diseno_viga(self):
        """Diseña (si hace falta) las vigas, solo con la pestaña Diseño a la vista."""
        if self.pestanas.currentIndex() != 3 or self._viga is None:
            return
        modelo, eid, funcion, editable = self._viga
        if eid not in modelo.elementos:
            return
        self.diseno_viga.mostrar(modelo, eid, funcion, editable, self._elegidas)

    def _ver_comprobaciones(self):
        """Calcula (si hace falta) el diseño de la vigueta, solo con la pestaña a la vista."""
        if self.pestanas.currentIndex() != 2 or self._losa is None:
            return
        modelo, lid, diseno, editable = self._losa
        if lid not in modelo.losas:
            return
        self.comprobaciones.mostrar(modelo, lid, diseno(lid), editable)

    def _ver_interaccion(self):
        """Calcula (si hace falta) el diagrama, solo con la pestaña Interacción a la vista."""
        if self.pestanas.currentIndex() != 1 or self._columna is None:
            return
        try:
            if self._puntos is None:
                puntos, pista = None, "Analiza (▶) para ver los puntos Pu–Mu de las combinaciones"
            else:
                puntos = self._puntos(self._barra)
                pista = "" if puntos else "No hay puntos Pu–Mu para esta columna"
            self.interaccion.mostrar(self._columna, puntos=puntos, pista=pista, activa=self._activa)
        except ValueError as e:
            self.interaccion.mostrar_error(f"No se pudo calcular el diagrama: {e}")
