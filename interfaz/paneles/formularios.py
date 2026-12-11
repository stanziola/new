"""Formularios y dibujos de materiales y secciones (los usan Propiedades y la ventana Definir).

Cada formulario tiene la misma forma de uso (polimorfismo, como las herramientas):
- cargar(obj): pone los datos de un material o una sección que ya existe;
- valores(): diccionario con lo escrito, en unidades internas;
- error(): texto del problema si los datos no sirven, o None;
- refrescar(): vuelve a escribir lo calculado (E, G, nombre...) en las unidades vigentes.
Todo se muestra en las unidades de pantalla y se devuelve en las internas. Los números son
CampoNumero (paneles/comunes.py): la unidad va al lado, sin flechas.
Las medidas de la sección (b, h, d) usan la magnitud "seccion" (cm por defecto), no la longitud.
"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from configuracion import colores, formato
from interfaz import textos
from interfaz.paneles.comunes import CampoNumero, Lista
from modelo import interaccion as puente
from modelo import concreto as cc
from modelo.estructura import FY_DEFECTO, Concreto
from modelo.interaccion import diametro_barra, posiciones_barras

BARRAS = list(range(3, 12))              # números de barra que se ofrecen (#3 a #11)


# ---------------------------------------------------------------- Campos con unidades
def campo(magnitud, minimo, maximo):
    """CampoNumero en la unidad de pantalla de la magnitud (minimo y maximo en internas)."""
    return CampoNumero(magnitud, minimo, maximo)


def campo_seccion(minimo=0.01, maximo=10.0):
    """b, h o d: en la unidad de las dimensiones de sección (cm por defecto)."""
    return CampoNumero("seccion", minimo, maximo)


def campo_barras():
    """Nx o Ny: cantidad de barras, entero sin unidad."""
    return CampoNumero(minimo=2, maximo=30, entero=True)


# ---------------------------------------------------------------- Dibujo de la sección
class VistaSeccion(QWidget):
    """Dibujo a escala de la sección: el rectángulo, las barras y las cotas b y h, en grises."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 200)
        self.concreto = None

    def mostrar(self, concreto):
        self.concreto = concreto
        self.update()

    def paintEvent(self, _evento):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dibujar_seccion(p, self.concreto, self.width(), self.height())
        p.end()


def dibujar_seccion(p, c, ancho_px, alto_px):
    """Pinta la sección c a escala en p, en un rectángulo de ancho_px × alto_px desde (0, 0): la pantalla
    (VistaSeccion) o el plano en PDF (interfaz/plano_viga.py)."""
    p.fillRect(QRectF(0, 0, ancho_px, alto_px), QColor(colores.INTERFAZ_FONDO))
    es_t = c is not None and c.forma == "T"
    es_viga = c is not None and c.forma == "viga"
    if (c is None or c.forma not in ("rectangular", "T", "viga") or c.b <= 0 or c.h <= 0
            or (es_t and not (c.bf >= c.b and 0 < c.hf < c.h))):
        return
    margen = 34
    total = c.bf if es_t else c.b                     # ancho total (el ala, en la T)
    escala = min((ancho_px - 2 * margen) / total, (alto_px - 2 * margen) / c.h)
    ancho, alto = total * escala, c.h * escala
    x0, y0 = (ancho_px - ancho) / 2, (alto_px - alto) / 2
    centro_x, abajo = x0 + ancho / 2, y0 + alto        # eje de simetría y borde inferior, en pantalla
    zc = cc.centroide(c)
    p.setPen(QPen(QColor(colores.INTERFAZ_TEXTO), 1.5))
    p.setBrush(QColor(colores.INTERFAZ_HOVER))
    p.drawPolygon(QPolygonF([QPointF(centro_x + y * escala, abajo - (z + zc) * escala)
                             for y, z in cc.contorno(c)]))
    if es_viga:
        con_barras = c.nx >= 1 and c.recubrimiento > 0 and 2 * c.recubrimiento < min(c.b, c.h)
    elif es_t:
        con_barras = c.nx >= 1 and 0 < c.d < min(c.b / 2, c.h - c.hf)
    else:
        con_barras = c.nx >= 1 and c.ny >= 1 and 0 < c.d < min(c.b, c.h) / 2
    if con_barras:
        p.setBrush(QColor(colores.INTERFAZ_TEXTO))
        p.setPen(Qt.NoPen)
        for x, y, numero in posiciones_barras(c, con_numero=True):    # T y viga: abajo y arriba
            radio = max(diametro_barra(numero) * escala / 2, 2.0)
            p.drawEllipse(QPointF(centro_x + (x - c.b / 2) * escala, abajo - y * escala), radio, radio)
        if (es_t or es_viga) and c.estribo and c.recubrimiento > 0:     # el estribo (esquemático)
            de = diametro_barra(c.estribo)
            r = c.recubrimiento + de / 2                         # el eje del estribo
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(colores.INTERFAZ_TEXTO), max(de * escala, 1.0)))
            p.drawRect(QRectF(centro_x + (r - c.b / 2) * escala, abajo - (c.h - r) * escala,
                              (c.b - 2 * r) * escala, (c.h - 2 * r) * escala))
            if es_viga:                                          # los ganchos: las ramas de adentro
                for x in cc.ramas_viga(c)[1:-1]:
                    xp = centro_x + (x - c.b / 2) * escala
                    p.drawLine(QPointF(xp, abajo - r * escala), QPointF(xp, abajo - (c.h - r) * escala))
        elif c.forma == "rectangular" and c.estribo and cc.recubrimiento_columna(c) > 0:   # aro y ganchos
            de = diametro_barra(c.estribo)
            en_b, en_h = cc.ramas_columna(c)
            r = en_b[0]                                          # el eje del aro
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(colores.INTERFAZ_TEXTO), max(de * escala, 1.0)))
            p.drawRect(QRectF(centro_x + (r - c.b / 2) * escala, abajo - (c.h - r) * escala,
                              (c.b - 2 * r) * escala, (c.h - 2 * r) * escala))
            for x in en_b[1:-1]:                                 # paralelas a h
                xp = centro_x + (x - c.b / 2) * escala
                p.drawLine(QPointF(xp, abajo - r * escala), QPointF(xp, abajo - (c.h - r) * escala))
            for y in en_h[1:-1]:                                 # paralelas a b
                yp = abajo - y * escala
                p.drawLine(QPointF(centro_x + (r - c.b / 2) * escala, yp),
                           QPointF(centro_x + (c.b / 2 - r) * escala, yp))
    p.setPen(QPen(QColor(colores.INTERFAZ_DESHABILITADO), 1))
    p.drawText(QRectF(x0, y0 + alto + 4, ancho, margen - 8), Qt.AlignHCenter | Qt.AlignTop,
               f"{'bw' if es_t else 'b'} = {formato.cantidad(c.b, 'seccion')}")
    if es_t:
        p.drawText(QRectF(x0, y0 - margen + 4, ancho, margen - 8), Qt.AlignHCenter | Qt.AlignBottom,
                   f"bf = {formato.cantidad(c.bf, 'seccion')}  ·  hf = {formato.cantidad(c.hf, 'seccion')}")
    p.save()
    p.translate(x0 - 6, y0 + alto / 2)
    p.rotate(-90)
    p.drawText(QRectF(-alto / 2, -margen + 8, alto, margen - 8), Qt.AlignHCenter | Qt.AlignBottom,
               f"h = {formato.cantidad(c.h, 'seccion')}")
    p.restore()


# ---------------------------------------------------------------- Materiales
class FormularioConcreto(QWidget):
    """Material de concreto: nombre y f'c; E y G se calculan y se muestran al lado.

    El nombre automático ("Concreto f'c 28 MPa", en la unidad vigente) se ve en gris dentro del
    campo: si se deja vacío, el material queda con nombre automático, que sigue al f'c y a las
    unidades. Lo que se escriba ahí es un nombre propio y se guarda tal cual."""

    def __init__(self, modelo, parent=None):
        super().__init__(parent)
        self.modelo = modelo
        self.nombre = QLineEdit()
        self.fc = campo("esfuerzo", 1000, 200000)                  # 1 a 200 MPa
        self.fc.poner(28000)
        self.gamma = campo("peso_unitario", 0.0, 100.0)            # peso propio (F/L³)
        self.gamma.poner(cc.GAMMA_CONCRETO)
        self.gamma.setToolTip("Peso unitario para el peso propio y para Ec (es el wc de la Ec. 19.2.2.1.a).\n"
                              "Concreto reforzado: 150 lb/ft³ = 23.56 kN/m³ (ASCE 7-05, Tabla C3-2)")
        self.e, self.g = QLabel(), QLabel()
        self.fc.cambiado.connect(self._actualizar)
        self.gamma.cambiado.connect(self._actualizar)
        forma = QFormLayout(self)
        forma.setContentsMargins(0, 0, 0, 0)
        forma.addRow("Nombre", self.nombre)
        forma.addRow("f'c", self.fc)
        etiqueta_e = QLabel("E (ACI 318-19 §19.2.2.1)")
        etiqueta_e.setToolTip("Ec = wc^1.5·33·√f'c (psi), con wc = γ entre 90 y 160 lb/ft³ (Ec. 19.2.2.1.a);\n"
                              "fuera de ese rango, 57 000·√f'c (Ec. 19.2.2.1.b)")
        forma.addRow(etiqueta_e, self.e)
        forma.addRow("G (ν = 0.2)", self.g)
        forma.addRow("γ (peso propio)", self.gamma)
        self._actualizar()

    def cargar(self, mat):
        self.fc.poner(mat.fc)
        self.gamma.poner(mat.gamma)
        automatico = mat.nombre == cc.nombre_material(mat.fc)
        self.nombre.setText("" if automatico else mat.nombre)
        self._actualizar()

    def _actualizar(self, *_):
        e, g = cc.modulos(self.fc.valor(), self.gamma.valor())
        self.e.setText(formato.cantidad(e, "esfuerzo"))
        self.g.setText(formato.cantidad(g, "esfuerzo"))
        self.nombre.setPlaceholderText(textos.nombre_concreto(self.fc.valor()))

    def refrescar(self):
        self._actualizar()

    def valores(self):
        return {"nombre": self.nombre.text(), "fc": self.fc.valor(), "gamma": self.gamma.valor()}

    def error(self):
        return None


class FormularioAcero(QWidget):
    """Acero de refuerzo: nombre, fy y norma (ASTM A615 o A706). Es es fijo (29 000 ksi, ACI 318-19
    §20.2.2.2) y se muestra al lado. Como en el concreto, el nombre automático ("Acero Grado 60 (fy
    414 MPa)") va en gris dentro del campo: vacío, sigue al fy. Lo usan las secciones de concreto para
    sus barras y sus estribos; cambiarlo aquí cambia todas esas secciones."""

    def __init__(self, modelo, parent=None):
        super().__init__(parent)
        self.modelo = modelo
        self.nombre = QLineEdit()
        self.fy = campo("esfuerzo", 100000, 1000000)                # 14.5 a 145 ksi
        self.fy.poner(FY_DEFECTO)
        self.fy.setToolTip("Fluencia especificada. Grado 60: 60 ksi = 414 MPa (lo usual en Panamá).\n"
                           "Máximos para diseño (ACI 318-19 Tabla 20.2.2.4(a)): flexión y axial, 80 ksi en pórticos\n"
                           "especiales y 100 ksi en los demás; estribos por cortante y torsión, 60 ksi")
        self.norma = Lista()
        for norma, texto in (("A615", "ASTM A615 (acero al carbono)"), ("A706", "ASTM A706 (baja aleación, soldable)")):
            self.norma.addItem(texto, norma)
        self.norma.setToolTip("ACI 318-19 §20.2.1.3. En pórticos especiales (SMF) se pide A706, o A615 Grado 60\n"
                              "que cumpla §20.2.2.5(b) (Tabla 20.2.2.4(a), nota [2])")
        self.es = QLabel()
        self.fy.cambiado.connect(self._actualizar)
        forma = QFormLayout(self)
        forma.setContentsMargins(0, 0, 0, 0)
        forma.addRow("Nombre", self.nombre)
        forma.addRow("fy", self.fy)
        forma.addRow("Norma", self.norma)
        etiqueta_es = QLabel("Es (ACI 318-19 §20.2.2.2)")
        etiqueta_es.setToolTip("Módulo de elasticidad del refuerzo: 29 000 000 psi, fijo")
        forma.addRow(etiqueta_es, self.es)
        self._actualizar()

    def cargar(self, mat):
        self.fy.poner(mat.fy)
        self.norma.setCurrentIndex(max(0, self.norma.findData(mat.norma or "A615")))
        self.nombre.setText("" if mat.nombre == cc.nombre_acero(mat.fy) else mat.nombre)
        self._actualizar()

    def _actualizar(self, *_):
        self.es.setText(formato.cantidad(cc.ES, "esfuerzo"))
        self.nombre.setPlaceholderText(textos.nombre_acero(self.fy.valor()))

    def refrescar(self):
        self._actualizar()

    def valores(self):
        return {"nombre": self.nombre.text(), "fy": self.fy.valor(), "norma": self.norma.currentData()}

    def error(self):
        return None


def lista_aceros(modelo, lista):
    """Llena una Lista con los aceros de refuerzo del modelo (con su nombre en las unidades vigentes)
    y deja elegido el que estaba (o el primero)."""
    actual = lista.currentData()
    lista.blockSignals(True)
    lista.clear()
    for mid, m in modelo.materiales.items():
        if cc.es_acero(m):
            lista.addItem(textos.nombre(m), mid)
    i = lista.findData(actual)
    lista.setCurrentIndex(i if i >= 0 else 0)
    lista.blockSignals(False)


def _fy_de(modelo, acero):
    """El fy del acero elegido (o el de Grado 60 si todavía no hay ninguno)."""
    mat = modelo.materiales.get(acero)
    return mat.fy if cc.es_acero(mat) else FY_DEFECTO


class FormularioOtroMaterial(QWidget):
    """Material dado por E y G (familia "otros": los viejos, sin f'c)."""

    def __init__(self, modelo, parent=None):
        super().__init__(parent)
        self.modelo = modelo
        self.nombre = QLineEdit("Material")
        self.e = campo("esfuerzo", 1, 1e10)
        self.g = campo("esfuerzo", 1, 1e10)
        self.e.poner(200e6)
        self.g.poner(77e6)
        forma = QFormLayout(self)
        forma.setContentsMargins(0, 0, 0, 0)
        forma.addRow("Nombre", self.nombre)
        forma.addRow("E", self.e)
        forma.addRow("G", self.g)

    def cargar(self, mat):
        self.nombre.setText(mat.nombre)
        self.e.poner(mat.e)
        self.g.poner(mat.g)

    def refrescar(self):
        pass

    def valores(self):
        return {"nombre": self.nombre.text(), "e": self.e.valor(), "g": self.g.valor()}

    def error(self):
        return None


# ---------------------------------------------------------------- Secciones
class FormularioSeccion(QWidget):
    """Sección rectangular de concreto: material, b, h, d, barra, Nx, Ny y el acero de sus barras (un
    material de Definir → Materiales, que da fy); sus estribos de columna (número, separación en la zona
    confinada lo y afuera, el largo lo, 0 = el mínimo de §18.7.5.1, las ramas paralelas a h y a b y su
    acero; o sin estribos), que revisa la pestaña Diseño de cada columna; nombre y propiedades calculadas
    (con el aviso si la cuantía se sale de sus límites); y el dibujo debajo, que se actualiza con cada cambio."""

    def __init__(self, modelo, parent=None):
        super().__init__(parent)
        self.modelo = modelo
        self.material = Lista()
        self.b, self.h, self.d = campo_seccion(), campo_seccion(), campo_seccion(0.005, 1.0)
        self.barra = Lista()
        for n in BARRAS:
            self.barra.addItem(f"#{n}", n)
        self.nx, self.ny = campo_barras(), campo_barras()
        self.acero = Lista()
        self.acero.setToolTip("El acero de refuerzo de las barras (Definir → Materiales → Acero de refuerzo): da fy")
        # Estribos de columna (los revisa la pestaña Diseño de cada columna)
        self.estribo = lista_barras("Sin estribos")
        self.s_lo = campo_seccion(0.01, 2.0)
        self.s_lo.setToolTip("Separación en la zona confinada lo, desde cada cara de viga (ACI 318-19 §18.7.5.3)")
        self.s_fuera = campo_seccion(0.01, 2.0)
        self.s_fuera.setToolTip("Separación en el resto de la columna (§18.7.5.5 en pórtico especial: 6 in y 6db).\n"
                                "Igual a la de lo: estribos uniformes")
        self.lo = campo_seccion(0.0, 20.0)
        self.lo.setToolTip("Largo de la zona confinada desde cada cara. 0 = automático: el mayor de h, ℓu/6 y 18 in\n"
                           "(§18.7.5.1), con el ℓu de cada columna")
        self.ramas = CampoNumero(minimo=2, maximo=40, entero=True)
        self.ramas.setToolTip("Ramas paralelas a h (resisten Vz, la cortante a lo largo de h): el aro da 2 y cada\n"
                              "gancho, una más, sobre una barra de las caras de arriba y abajo (hasta Nx)")
        self.ramas_b = CampoNumero(minimo=2, maximo=40, entero=True)
        self.ramas_b.setToolTip("Ramas paralelas a b (resisten Vy): el aro da 2 y cada gancho, una más, sobre una\n"
                                "fila de los costados (hasta Ny)")
        self.acero_estribo = Lista()
        self.acero_estribo.setToolTip("El acero de los estribos: da fyt (para cortante se toma como máximo 60 ksi y\n"
                                      "para el confinamiento, 100 ksi; ACI 318-19 Tabla 20.2.2.4(a))")
        self._centro_igual = True              # estribos uniformes: afuera sigue a lo
        self.nombre = QLabel()
        self.datos = QLabel()
        self.datos.setTextFormat(Qt.RichText)
        self.vista = VistaSeccion()
        forma = QFormLayout()
        forma.addRow("Material", self.material)
        forma.addRow("b (eje local y)", self.b)
        forma.addRow("h (eje local z)", self.h)
        forma.addRow("d (al centro de las barras)", self.d)
        forma.addRow("Barra", self.barra)
        forma.addRow("Nx (arriba y abajo)", self.nx)
        forma.addRow("Ny (filas)", self.ny)
        forma.addRow("Acero", self.acero)
        forma.addRow("Estribo", self.estribo)
        forma.addRow("Separación en lo", self.s_lo)
        forma.addRow("Separación fuera de lo", self.s_fuera)
        forma.addRow("lo (0 = automático)", self.lo)
        forma.addRow("Ramas paralelas a h", self.ramas)
        forma.addRow("Ramas paralelas a b", self.ramas_b)
        forma.addRow("Acero (estribos)", self.acero_estribo)
        forma.addRow("Nombre", self.nombre)
        forma.addRow(self.datos)
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.addLayout(forma)
        diseno.addWidget(self.vista, 1)
        self.s_lo.cambiado.connect(self._s_cambiada)
        self.s_fuera.cambiado.connect(self._fuera_cambiada)
        for caja in (self.b, self.h, self.d, self.nx, self.ny, self.s_lo, self.s_fuera, self.lo, self.ramas,
                     self.ramas_b):
            caja.cambiado.connect(self._actualizar)
        for combo in (self.material, self.barra, self.acero, self.estribo, self.acero_estribo):
            combo.currentIndexChanged.connect(self._actualizar)
        self.llenar_materiales()
        self.cargar_concreto(Concreto(forma="rectangular", fc=0, d=0.06, barra=6, b=0.4, h=0.4, nx=3, ny=3), None)

    def llenar_materiales(self):
        """Las listas de materiales: los concretos (Material) y los aceros de refuerzo (Acero)."""
        actual = self.material.currentData()
        self.material.blockSignals(True)
        self.material.clear()
        for mid, m in self.modelo.materiales.items():
            if m.fc is not None:
                self.material.addItem(textos.nombre(m), mid)
        i = self.material.findData(actual)
        self.material.setCurrentIndex(i if i >= 0 else 0)
        self.material.blockSignals(False)
        for lista in (getattr(self, "acero", None), getattr(self, "acero_estribo", None)):
            if lista is not None:
                lista_aceros(self.modelo, lista)

    @staticmethod
    def _elegir_acero(lista, acero):
        if acero is not None and lista.findData(acero) >= 0:
            lista.setCurrentIndex(lista.findData(acero))

    def cargar(self, sec):
        # El aviso de cuantía es la regla de columnas: solo si alguna columna usa esta sección
        sid = next((s for s, x in self.modelo.secciones.items() if x is sec), None)
        self._en_columna = sid is not None and puente.usada_en_columna(self.modelo, sid)
        self.cargar_concreto(sec.concreto, sec.material)

    def cargar_concreto(self, c, material):
        combos = (self.barra, self.material, self.acero, self.estribo, self.acero_estribo)
        for combo in combos:
            combo.blockSignals(True)
        self.b.poner(c.b)
        self.h.poner(c.h)
        self.d.poner(c.d)
        self.nx.poner(c.nx)
        self.ny.poner(c.ny)
        con = c.forma == "rectangular" and bool(c.estribo)
        self.s_lo.poner(c.s_estribo if con else 0.10)
        self.s_fuera.poner((c.s_centro or c.s_estribo) if con else 0.10)
        self.lo.poner(c.zona_extremo if con else 0.0)
        self.ramas.poner(c.ramas if con else 2)
        self.ramas_b.poner(c.ramas_b if con else 2)
        self._centro_igual = not (con and c.s_centro)
        self._elegir_acero(self.acero, c.acero)
        self._elegir_acero(self.acero_estribo, c.acero_estribo if c.acero_estribo is not None else c.acero)
        i = self.barra.findData(c.barra)
        self.barra.setCurrentIndex(i if i >= 0 else BARRAS.index(6))
        self.estribo.setCurrentIndex(max(self.estribo.findData(c.estribo if con else 0), 0))
        if material is not None and self.material.findData(material) >= 0:
            self.material.setCurrentIndex(self.material.findData(material))
        for combo in combos:
            combo.blockSignals(False)
        self._actualizar()

    def estribos(self):
        """Los estribos escritos, como los recibe cc.crear_seccion (None: sin estribos)."""
        numero = self.estribo.currentData() or 0
        if not numero:
            return None
        return {"estribo": numero, "s_estribo": self.s_lo.valor(), "s_centro": self.s_fuera.valor(),
                "zona_extremo": self.lo.valor(), "ramas": self.ramas.valor(), "ramas_b": self.ramas_b.valor(),
                "acero_estribo": self.acero_estribo.currentData()}

    def valores(self):
        acero = self.acero.currentData()
        return {"material": self.material.currentData(), "b": self.b.valor(), "h": self.h.valor(),
                "d": self.d.valor(), "barra": self.barra.currentData(), "nx": self.nx.valor(),
                "ny": self.ny.valor(), "acero": acero, "fy": _fy_de(self.modelo, acero), "estribos": self.estribos()}

    def _campos_estribos(self, v, crear=False):
        """Los campos de estribos del Concreto (cc._estribos_de_columna); ValueError si no sirven."""
        return cc._estribos_de_columna(self.modelo, v["estribos"], v["b"], v["h"], v["d"], v["barra"], v["nx"],
                                       v["ny"], v["acero"], v["fy"], crear=crear)

    def concreto(self):
        v = self.valores()
        mat = self.modelo.materiales.get(v["material"])
        try:
            estribos = self._campos_estribos(v)
        except ValueError:
            estribos = {}
        return Concreto(forma="rectangular", fc=mat.fc if mat else 0.0, d=v["d"], barra=v["barra"],
                        b=v["b"], h=v["h"], nx=v["nx"], ny=v["ny"], fy=v["fy"], acero=v["acero"], **estribos)

    def error(self):
        v = self.valores()
        if v["material"] is None:
            return "Primero crea un material de concreto"
        if not 0 < v["d"] < min(v["b"], v["h"]) / 2:
            return "d debe ser menor que la mitad de b y de h"
        try:
            puente.propiedades(self.concreto())
            self._campos_estribos(v, crear=True)
        except ValueError as e:
            return str(e)
        return None

    def _s_cambiada(self, *_):
        """Con estribos uniformes, cambiar la separación en lo cambia también la de afuera."""
        if self._centro_igual:
            self.s_fuera.poner(self.s_lo.valor())

    def _fuera_cambiada(self, *_):
        self._centro_igual = abs(self.s_fuera.valor() - self.s_lo.valor()) < 1e-6

    def refrescar(self):
        self.llenar_materiales()                 # los nombres de los materiales, en las unidades vigentes
        self._actualizar()

    def _actualizar(self, *_):
        v = self.valores()
        for campo_ in (self.s_lo, self.s_fuera, self.lo, self.ramas, self.ramas_b, self.acero_estribo):
            campo_.setEnabled(bool(v["estribos"]))
        estribos = {k: x for k, x in (v["estribos"] or {}).items() if k != "acero_estribo"}
        if estribos and abs(estribos["s_centro"] - estribos["s_estribo"]) < 1e-9:
            estribos["s_centro"] = 0.0
        self.nombre.setText(textos.nombre_rectangular(v["b"], v["h"], v["nx"], v["ny"], v["barra"], v["fy"],
                                                      **estribos))
        a, iy, iz, j = cc.propiedades_rectangulo(v["b"], v["h"])
        error = self.error()
        if error is None:
            p = puente.propiedades(self.concreto())
            aviso = (puente.aviso_cuantia(p["cuantia"], self.modelo.portico_especial)
                     if getattr(self, "_en_columna", False) else "")
            extra = (f"ρ = {p['cuantia']:.2f} %  ·  As = "
                     f"{formato.cantidad(p['As_total'].to('m^2').magnitude, 'area')}"
                     + (f"<br><b>ρ {aviso}</b>" if aviso else ""))
        else:
            extra = f"<span style='color:{colores.INTERFAZ_DESHABILITADO}'>{error}</span>"
        self.datos.setText(
            f"A = {formato.cantidad(a, 'area')}<br>Iy = {formato.cantidad(iy, 'inercia')}"
            f"<br>Iz = {formato.cantidad(iz, 'inercia')}<br>J = {formato.cantidad(j, 'inercia')}<br>{extra}")
        self.vista.mostrar(self.concreto())


def lista_barras(con_ninguna=None):
    """Lista de números de barra (#3 a #11). con_ninguna: el texto de la opción 0 ("Sin estribos"...)."""
    lista = Lista()
    if con_ninguna:
        lista.addItem(con_ninguna, 0)
    for n in BARRAS:
        lista.addItem(f"#{n}", n)
    return lista


class FormularioSeccionT(QWidget):
    """Sección T de concreto (vigas y viguetas con su losa): material, bw, h, bf, hf, recubrimiento
    libre, estribo (número y separación, o sin estribos), barras de abajo (número y cuántas), barras
    de arriba (número y cuántas; 0 = sin acero arriba), el acero de las barras y el de los estribos
    (materiales de Definir: dan fy y fyt); nombre, propiedades (con el centroide yb y los peraltes d+ y
    d−) y el dibujo debajo. d sale del recubrimiento, como en el SMath: d = rec + d_estribo + db/2. Sin
    diagrama de interacción ni aviso de cuantía (es de vigas)."""

    def __init__(self, modelo, parent=None):
        super().__init__(parent)
        self.modelo = modelo
        self.material = Lista()
        self.bw, self.h, self.bf, self.hf = campo_seccion(), campo_seccion(), campo_seccion(), campo_seccion()
        self.rec = campo_seccion(0.005, 0.5)
        self.rec.setToolTip("Recubrimiento libre: del borde de concreto al estribo (o a la barra, sin estribos).\n"
                            "Viguetas no expuestas a la intemperie, #11 o menor: 3/4 in = 1.9 cm "
                            "(ACI 318-19 Tabla 20.5.1.3.1)")
        self.estribo = lista_barras("Sin estribos")
        self.s_estribo = campo_seccion(0.01, 2.0)
        self.s_estribo.setToolTip("Separación de los estribos a lo largo de la vigueta")
        self.barra = lista_barras()
        self.n = CampoNumero(minimo=1, maximo=30, entero=True)
        self.barra_sup = lista_barras()
        self.n_sup = CampoNumero(minimo=0, maximo=30, entero=True)
        self.n_sup.setToolTip("Barras de arriba (momento negativo, sobre los apoyos). 0 = sin acero arriba")
        self.acero = Lista()
        self.acero.setToolTip("El acero de las barras de abajo y de arriba (Definir → Materiales): da fy")
        self.acero_estribo = Lista()
        self.acero_estribo.setToolTip("El acero de los estribos: da fyt (para cortante se toma como máximo 60 ksi,\n"
                                      "ACI 318-19 Tabla 20.2.2.4(a))")
        self.nombre = QLabel()
        self.datos = QLabel()
        self.datos.setTextFormat(Qt.RichText)
        self.vista = VistaSeccion()
        forma = QFormLayout()
        forma.addRow("Material", self.material)
        forma.addRow("bw (alma, eje local y)", self.bw)
        forma.addRow("h (total, eje local z)", self.h)
        forma.addRow("bf (ancho del ala)", self.bf)
        forma.addRow("hf (espesor del ala)", self.hf)
        forma.addRow("Recubrimiento libre", self.rec)
        forma.addRow("Estribo", self.estribo)
        forma.addRow("Separación de estribos", self.s_estribo)
        forma.addRow("Barra abajo", self.barra)
        forma.addRow("Barras abajo", self.n)
        forma.addRow("Barra arriba", self.barra_sup)
        forma.addRow("Barras arriba", self.n_sup)
        forma.addRow("Acero (barras)", self.acero)
        forma.addRow("Acero (estribos)", self.acero_estribo)
        forma.addRow("Nombre", self.nombre)
        forma.addRow(self.datos)
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.addLayout(forma)
        diseno.addWidget(self.vista, 1)
        for caja in (self.bw, self.h, self.bf, self.hf, self.rec, self.s_estribo, self.n, self.n_sup):
            caja.cambiado.connect(self._actualizar)
        for combo in (self.material, self.barra, self.barra_sup, self.estribo, self.acero, self.acero_estribo):
            combo.currentIndexChanged.connect(self._actualizar)
        self.llenar_materiales()
        # La vigueta de la tarea: 15 × 45, ala 50 × 10, rec 3/4 in, sin estribos, 1 #6 abajo y 2 #5 arriba
        self.cargar_concreto(cc.concreto_T(0.0, 0.15, 0.45, 0.50, 0.10, 0.0, 6, 1, barra_sup=5, n_sup=2,
                                           rec=0.75 * 0.0254), None)

    llenar_materiales = FormularioSeccion.llenar_materiales
    _elegir_acero = staticmethod(FormularioSeccion._elegir_acero)     # sin self, como en FormularioSeccion

    def cargar(self, sec):
        self.cargar_concreto(sec.concreto, sec.material)

    def cargar_concreto(self, c, material):
        combos = (self.barra, self.barra_sup, self.estribo, self.material, self.acero, self.acero_estribo)
        for combo in combos:
            combo.blockSignals(True)
        for caja, valor in ((self.bw, c.b), (self.h, c.h), (self.bf, c.bf), (self.hf, c.hf),
                            (self.rec, c.recubrimiento), (self.s_estribo, c.s_estribo or 0.20),
                            (self.n, c.nx), (self.n_sup, c.n_sup)):
            caja.poner(valor)
        self._elegir_acero(self.acero, c.acero)
        self._elegir_acero(self.acero_estribo, c.acero_estribo if c.acero_estribo is not None else c.acero)
        for combo, numero, defecto in ((self.barra, c.barra, 6), (self.barra_sup, c.barra_sup or 5, 5),
                                       (self.estribo, c.estribo, 0)):
            i = combo.findData(numero)
            combo.setCurrentIndex(i if i >= 0 else combo.findData(defecto))
        if material is not None and self.material.findData(material) >= 0:
            self.material.setCurrentIndex(self.material.findData(material))
        for combo in combos:
            combo.blockSignals(False)
        self._actualizar()

    def valores(self):
        """Lo escrito, en unidades internas. "d" (de abajo al centro de las barras de abajo) sale del
        recubrimiento."""
        estribo = self.estribo.currentData() or 0
        c = cc.concreto_T(0.0, self.bw.valor(), self.h.valor(), self.bf.valor(), self.hf.valor(), 0.0,
                          self.barra.currentData(), self.n.valor(), rec=self.rec.valor(), estribo=estribo,
                          s_estribo=self.s_estribo.valor() if estribo else 0.0)
        acero, acero_estribo = self.acero.currentData(), self.acero_estribo.currentData()
        return {"material": self.material.currentData(), "bw": self.bw.valor(), "h": self.h.valor(),
                "bf": self.bf.valor(), "hf": self.hf.valor(), "d": c.d, "barra": self.barra.currentData(),
                "n": self.n.valor(), "fy": _fy_de(self.modelo, acero), "acero": acero,
                "acero_estribo": acero_estribo, "fyt": _fy_de(self.modelo, acero_estribo if acero_estribo else acero),
                "barra_sup": self.barra_sup.currentData(), "n_sup": self.n_sup.valor(), "rec": self.rec.valor(),
                "estribo": estribo, "s_estribo": c.s_estribo}

    @staticmethod
    def refuerzo(v):
        """Los datos extra de la T (para crear_seccion_T y las demás), desde valores()."""
        return {k: v[k] for k in ("barra_sup", "n_sup", "rec", "estribo", "s_estribo")}

    def concreto(self):
        v = self.valores()
        mat = self.modelo.materiales.get(v["material"])
        return cc.concreto_T(mat.fc if mat else 0.0, v["bw"], v["h"], v["bf"], v["hf"], v["d"], v["barra"],
                             v["n"], v["fy"], acero=v["acero"], acero_estribo=v["acero_estribo"], fyt=v["fyt"],
                             **self.refuerzo(v))

    def error(self):
        v = self.valores()
        if v["material"] is None:
            return "Primero crea un material de concreto"
        try:
            cc._validar_T(self.modelo, v["material"], self.concreto())
        except ValueError as e:
            return str(e)
        return None

    def refrescar(self):
        self.llenar_materiales()
        self._actualizar()

    def _actualizar(self, *_):
        v = self.valores()
        self.s_estribo.setEnabled(bool(v["estribo"]))
        self.barra_sup.setEnabled(v["n_sup"] > 0)
        self.nombre.setText(textos.nombre_T(v["bw"], v["h"], v["bf"], v["hf"], v["n"], v["barra"], v["fy"],
                                            v["barra_sup"] if v["n_sup"] else 0, v["n_sup"], v["estribo"],
                                            v["s_estribo"]))
        error = self.error()
        if error is None:
            c = self.concreto()
            a, iy, iz, j, yb = cc.propiedades_T(v["bw"], v["h"], v["bf"], v["hf"])
            arriba = (f"<br>As arriba = {formato.cantidad(cc.area_superior(c), 'area')}  ·  d− = "
                      f"{formato.cantidad(cc.peralte_negativo(c), 'seccion')}" if c.n_sup else "<br>Sin acero arriba")
            self.datos.setText(
                f"A = {formato.cantidad(a, 'area')}<br>yb = {formato.cantidad(yb, 'seccion')} (centroide, desde abajo)"
                f"<br>Iy = {formato.cantidad(iy, 'inercia')}<br>Iz = {formato.cantidad(iz, 'inercia')}"
                f"<br>J = {formato.cantidad(j, 'inercia')} (aproximada)"
                f"<br>As abajo = {formato.cantidad(cc.area_inferior(c), 'area')}  ·  d+ = "
                f"{formato.cantidad(cc.peralte_positivo(c), 'seccion')}{arriba}")
        else:
            self.datos.setText(f"<span style='color:{colores.INTERFAZ_DESHABILITADO}'>{error}</span>")
        self.vista.mostrar(self.concreto())


class FormularioSeccionViga(QWidget):
    """Sección de viga rectangular: material, b, h, recubrimiento libre, estribo (número, separación en los
    extremos y en el centro, distancia de extremos, 2h por defecto, y ramas, o sin estribos), barras corridas de
    abajo y de arriba (número y cuántas; en capas, las que quepan en el ancho, §25.2), los bastones (acero por
    partes: arriba en cada apoyo, con su largo desde la cara, y abajo, centrados) y los aceros de las barras y
    de los estribos. Debajo, el nombre, las propiedades (con las capas y los peraltes dt y d de cada lado) y el
    dibujo. d sale del recubrimiento, como en el SMath. Sin diagrama de interacción: se diseña en la
    pestaña Diseño de cada viga."""

    def __init__(self, modelo, parent=None):
        super().__init__(parent)
        self.modelo = modelo
        self.material = Lista()
        self.b, self.h = campo_seccion(), campo_seccion()
        self.rec = campo_seccion(0.005, 0.5)
        self.rec.setToolTip("Recubrimiento libre: del borde de concreto al estribo.\n"
                            "Vigas no expuestas a la intemperie: 1.5 in = 3.8 cm (ACI 318-19 Tabla 20.5.1.3.1)")
        self.estribo = lista_barras("Sin estribos")
        self.s_estribo = campo_seccion(0.01, 2.0)
        self.s_estribo.setToolTip("Separación de los estribos en las zonas de los extremos (desde cada cara)")
        self.s_centro = campo_seccion(0.01, 2.0)
        self.s_centro.setToolTip("Separación de los estribos en el centro, donde el cortante es menor.\n"
                                 "Igual a la de los extremos: estribos uniformes en toda la viga")
        self.zona = campo_seccion(0.01, 20.0)
        self.zona.setToolTip("Distancia desde cada cara de columna con la separación de los extremos.\n2h por defecto "
                             "(sigue a h): la zona de aros de pórtico especial (ACI 318-19 §18.6.4.1(a))")
        self._zona_2h = True              # la zona sigue a h mientras no se escriba otra
        self.ramas = CampoNumero(minimo=2, maximo=12, entero=True)
        self.ramas.setToolTip("Ramas (patas) de cada estribo: 2 = un estribo cerrado; con más, ganchos que abrazan\n"
                              "barras de adentro. Av = ramas × área del estribo")
        self.barra = lista_barras()
        self.n = CampoNumero(minimo=2, maximo=40, entero=True)
        self.barra_sup = lista_barras()
        self.n_sup = CampoNumero(minimo=2, maximo=40, entero=True)
        self.n.setToolTip("Barras de abajo que siguen de cara a cara (entran en los apoyos, ACI 318-19 §9.7.3.8.2)")
        self.n_sup.setToolTip("Barras de arriba que siguen en todo el claro: al menos 2 (§18.6.3.1).\n"
                              "Son las de ρ' en λΔ = ξ/(1 + 50ρ') (ACI 318-19 Ec. 24.2.4.1.1)")
        # Bastones: cantidad y largo (arriba, desde la cara; 0 = ℓn/3. Abajo, el total, centrado)
        self.bastones = {}
        for clave, ayuda in (("i", "Barras de arriba de más en el apoyo i (las mismas # que las corridas de arriba),\n"
                                   "con su largo desde la cara. Largo 0 = ℓn/3. El largo necesario lo da la pestaña Diseño"),
                             ("j", "Barras de arriba de más en el apoyo j, con su largo desde la cara (0 = ℓn/3)"),
                             ("inf", "Barras de abajo de más, centradas entre las caras (no llegan a los apoyos),\n"
                                     "con su largo total")):
            cantidad = CampoNumero(minimo=0, maximo=40, entero=True, cifras=4)
            largo = CampoNumero("longitud", 0.0, 50.0)
            for control in (cantidad, largo):
                control.setToolTip(ayuda)
            self.bastones[clave] = (cantidad, largo)
        self.acero = Lista()
        self.acero.setToolTip("El acero de las barras de abajo y de arriba (Definir → Materiales): da fy")
        self.acero_estribo = Lista()
        self.acero_estribo.setToolTip("El acero de los estribos: da fyt (para cortante se toma como máximo 60 ksi,\n"
                                      "ACI 318-19 Tabla 20.2.2.4(a))")
        self.nombre = QLabel()
        self.datos = QLabel()
        self.datos.setTextFormat(Qt.RichText)
        self.vista = VistaSeccion()
        forma = QFormLayout()
        forma.addRow("Material", self.material)
        forma.addRow("b (ancho, eje local y)", self.b)
        forma.addRow("h (alto, eje local z)", self.h)
        forma.addRow("Recubrimiento libre", self.rec)
        forma.addRow("Estribo", self.estribo)
        forma.addRow("Separación en los extremos", self.s_estribo)
        forma.addRow("Separación en el centro", self.s_centro)
        forma.addRow("Distancia de extremos", self.zona)
        forma.addRow("Ramas del estribo", self.ramas)
        forma.addRow("Barra abajo", self.barra)
        forma.addRow("Corridas abajo", self.n)
        forma.addRow("Barra arriba", self.barra_sup)
        forma.addRow("Corridas arriba", self.n_sup)
        for clave, nombre in (("i", "Bastones arriba en i"), ("j", "Bastones arriba en j"), ("inf", "Bastones abajo")):
            fila = QHBoxLayout()
            fila.setSpacing(6)
            cantidad, largo = self.bastones[clave]
            fila.addWidget(cantidad)
            fila.addWidget(QLabel("de"))
            fila.addWidget(largo)
            fila.addStretch(1)
            forma.addRow(nombre, fila)
        forma.addRow("Acero (barras)", self.acero)
        forma.addRow("Acero (estribos)", self.acero_estribo)
        forma.addRow("Nombre", self.nombre)
        forma.addRow(self.datos)
        diseno = QVBoxLayout(self)
        diseno.setContentsMargins(0, 0, 0, 0)
        diseno.addLayout(forma)
        diseno.addWidget(self.vista, 1)
        self._centro_igual = True             # estribos uniformes: el centro sigue a los extremos
        self.h.cambiado.connect(self._h_cambiado)
        self.zona.cambiado.connect(self._zona_cambiada)
        self.s_estribo.cambiado.connect(self._s_cambiada)
        self.s_centro.cambiado.connect(self._centro_cambiado)
        for caja in (self.b, self.h, self.rec, self.s_estribo, self.s_centro, self.zona, self.ramas, self.n, self.n_sup,
                     *[w for par in self.bastones.values() for w in par]):
            caja.cambiado.connect(self._actualizar)
        for combo in (self.material, self.barra, self.barra_sup, self.estribo, self.acero, self.acero_estribo):
            combo.currentIndexChanged.connect(self._actualizar)
        self.llenar_materiales()
        # La viga del marco de la tarea (respaldo/VIGAS.sm): 40 × 70, rec 1.5 in, 5 #8 abajo, 6 #8 corridas arriba
        # y 2 #8 más en cada apoyo (ℓn/3), y estribos #4 de 2 ramas a 13 cm
        self.cargar_concreto(cc.concreto_viga(0.0, 0.40, 0.70, 5, 8, 6, 8, 1.5 * 0.0254, estribo=4, s_estribo=0.13,
                                              bastones_i=2, bastones_j=2), None)

    llenar_materiales = FormularioSeccion.llenar_materiales
    _elegir_acero = staticmethod(FormularioSeccion._elegir_acero)     # sin self, como en FormularioSeccion

    def cargar(self, sec):
        self.cargar_concreto(sec.concreto, sec.material)

    def cargar_concreto(self, c, material):
        combos = (self.barra, self.barra_sup, self.estribo, self.material, self.acero, self.acero_estribo)
        for combo in combos:
            combo.blockSignals(True)
        for caja, valor in ((self.b, c.b), (self.h, c.h), (self.rec, c.recubrimiento),
                            (self.s_estribo, c.s_estribo or 0.15), (self.s_centro, c.s_centro or c.s_estribo or 0.15),
                            (self.zona, cc.zona_extremo(c)), (self.ramas, c.ramas or 2), (self.n, c.nx),
                            (self.n_sup, c.n_sup)):
            caja.poner(valor)
        for clave, k, largo in (("i", c.bastones_i, c.largo_i), ("j", c.bastones_j, c.largo_j),
                                ("inf", c.bastones_inf, c.largo_inf)):
            self.bastones[clave][0].poner(k)
            self.bastones[clave][1].poner(largo)
        self._zona_2h = not c.zona_extremo
        self._centro_igual = not cc.tiene_zonas(c)
        self._elegir_acero(self.acero, c.acero)
        self._elegir_acero(self.acero_estribo, c.acero_estribo if c.acero_estribo is not None else c.acero)
        for combo, numero, defecto in ((self.barra, c.barra, 6), (self.barra_sup, c.barra_sup, 6),
                                       (self.estribo, c.estribo, 0)):
            i = combo.findData(numero)
            combo.setCurrentIndex(i if i >= 0 else combo.findData(defecto))
        if material is not None and self.material.findData(material) >= 0:
            self.material.setCurrentIndex(self.material.findData(material))
        for combo in combos:
            combo.blockSignals(False)
        self._actualizar()

    def valores(self):
        """Lo escrito, en unidades internas: los datos de cc.CAMPOS_VIGA, el material y los aceros."""
        estribo = self.estribo.currentData() or 0
        n_sup = self.n_sup.valor()
        acero, acero_estribo = self.acero.currentData(), self.acero_estribo.currentData()
        bastones = {}
        for clave in ("i", "j", "inf"):
            cantidad, largo = (w.valor() for w in self.bastones[clave])
            bastones[f"bastones_{clave}"], bastones[f"largo_{clave}"] = cantidad, (largo if cantidad else 0.0)
        return {"material": self.material.currentData(), "b": self.b.valor(), "h": self.h.valor(),
                "n": self.n.valor(), "barra": self.barra.currentData(), "n_sup": n_sup,
                "barra_sup": self.barra_sup.currentData(), "rec": self.rec.valor(), "estribo": estribo,
                "s_estribo": self.s_estribo.valor() if estribo else 0.0, "ramas": self.ramas.valor() if estribo else 2,
                "s_centro": self.s_centro.valor() if estribo else 0.0,
                "zona_extremo": self.zona.valor() if estribo else 0.0,
                **bastones, "acero": acero, "acero_estribo": acero_estribo,
                "fy": _fy_de(self.modelo, acero), "fyt": _fy_de(self.modelo, acero_estribo if acero_estribo else acero)}

    @staticmethod
    def datos_de(v):
        """Los datos de la viga (para crear_seccion_viga y las demás), desde valores()."""
        return {k: v[k] for k in (*cc.CAMPOS_VIGA, "acero", "acero_estribo", "fy")}

    def concreto(self):
        v = self.valores()
        mat = self.modelo.materiales.get(v["material"])
        return cc.concreto_viga(mat.fc if mat else 0.0, **{k: v[k] for k in cc.CAMPOS_VIGA}, fy=v["fy"],
                                acero=v["acero"], acero_estribo=v["acero_estribo"], fyt=v["fyt"])

    def error(self):
        v = self.valores()
        if v["material"] is None:
            return "Primero crea un material de concreto"
        try:
            cc._validar_viga(self.modelo, v["material"], self.concreto())
        except ValueError as e:
            return str(e)
        return None

    def refrescar(self):
        self.llenar_materiales()
        self._actualizar()

    def _h_cambiado(self, *_):
        """Con la distancia de extremos en 2h (la de por defecto), sigue a h."""
        if self._zona_2h:
            self.zona.poner(2 * self.h.valor())

    def _zona_cambiada(self, *_):
        self._zona_2h = abs(self.zona.valor() - 2 * self.h.valor()) < 1e-6

    def _s_cambiada(self, *_):
        """Con estribos uniformes, cambiar la separación cambia también la del centro."""
        if self._centro_igual:
            self.s_centro.poner(self.s_estribo.valor())

    def _centro_cambiado(self, *_):
        self._centro_igual = abs(self.s_centro.valor() - self.s_estribo.valor()) < 1e-6

    def _actualizar(self, *_):
        v = self.valores()
        for campo_ in (self.s_estribo, self.s_centro, self.zona, self.ramas):
            campo_.setEnabled(bool(v["estribo"]))
        self.nombre.setText(textos.nombre_viga(**{k: v[k] for k in cc.CAMPOS_VIGA}, fy=v["fy"]))
        error = self.error()
        if error is None:
            c = self.concreto()
            a, iy, iz, j = cc.propiedades_rectangulo(v["b"], v["h"])

            def lado(arriba):
                """As y d de las corridas y, con bastones, de todas las barras de esa cara (la sección mayor)."""
                mas = max(c.bastones_i, c.bastones_j) if arriba else c.bastones_inf
                texto = ""
                for nombre, s in (("corridas", c), ("con los bastones", cc.en_tramo(
                        c, c.nx + (0 if arriba else mas), c.n_sup + (mas if arriba else 0)))):
                    if nombre != "corridas" and not mas:
                        break
                    por_capa, capas = cc.capas_viga(s, arriba)
                    dt, d = cc.peraltes_viga(s, arriba)
                    area = cc.area_superior(s) if arriba else cc.area_inferior(s)
                    signo = "−" if arriba else "+"
                    en_capas = f" en {capas} capas ({por_capa} por capa)" if capas > 1 else ""
                    texto += (f"<br>As {'arriba' if arriba else 'abajo'} ({nombre}) = {formato.cantidad(area, 'area')}"
                              f"{en_capas}<br>&nbsp;&nbsp;d{signo} = {formato.cantidad(d, 'seccion')}"
                              + (f"  ·  dt{signo} = {formato.cantidad(dt, 'seccion')}" if capas > 1 else ""))
                return texto
            self.datos.setText(
                f"A = {formato.cantidad(a, 'area')}<br>Iy = {formato.cantidad(iy, 'inercia')}"
                f"<br>Iz = {formato.cantidad(iz, 'inercia')}<br>J = {formato.cantidad(j, 'inercia')}"
                + lado(False) + lado(True))
        else:
            self.datos.setText(f"<span style='color:{colores.INTERFAZ_DESHABILITADO}'>{error}</span>")
        self.vista.mostrar(self.concreto())


class FormularioOtraSeccion(QWidget):
    """Sección dada por A, Iy, Iz y J (familia "otros": las viejas, sin refuerzo)."""

    def __init__(self, modelo, parent=None):
        super().__init__(parent)
        self.modelo = modelo
        self.nombre = QLineEdit("Sección")
        self.a = campo("area", 1e-8, 1e3)
        self.iy, self.iz, self.j = (campo("inercia", 1e-14, 1e3) for _ in range(3))
        for caja, valor in ((self.a, 0.04), (self.iy, 1.333e-4), (self.iz, 1.333e-4), (self.j, 2.25e-4)):
            caja.poner(valor)
        self.material = Lista()
        self.material.addItem("sin material", None)
        for mid, m in modelo.materiales.items():
            self.material.addItem(textos.nombre(m), mid)
        forma = QFormLayout(self)
        forma.setContentsMargins(0, 0, 0, 0)
        forma.addRow("Nombre", self.nombre)
        forma.addRow("A", self.a)
        forma.addRow("Iy", self.iy)
        forma.addRow("Iz", self.iz)
        forma.addRow("J", self.j)
        forma.addRow("Material", self.material)

    def cargar(self, sec):
        self.nombre.setText(sec.nombre)
        for caja, valor in ((self.a, sec.a), (self.iy, sec.iy), (self.iz, sec.iz), (self.j, sec.j)):
            caja.poner(valor)
        self.material.setCurrentIndex(max(0, self.material.findData(sec.material)))

    def refrescar(self):
        pass

    def valores(self):
        return {"nombre": self.nombre.text(), "a": self.a.valor(), "iy": self.iy.valor(),
                "iz": self.iz.valor(), "j": self.j.valor(), "material": self.material.currentData()}

    def error(self):
        return None


FORMULARIOS = {
    ("material", "concreto"): FormularioConcreto,
    ("material", "acero"): FormularioAcero,
    ("material", "otros"): FormularioOtroMaterial,
    ("seccion", "concreto"): FormularioSeccion,
    ("seccion", "concreto", "T"): FormularioSeccionT,
    ("seccion", "concreto", "viga"): FormularioSeccionViga,
    ("seccion", "otros"): FormularioOtraSeccion,
}
