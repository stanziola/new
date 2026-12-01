"""Los diálogos del menú Editar (mover, replicar, extruir y dividir): piden los datos y devuelven un dict, o None
si se canceló. Las ediciones las hace modelo/edicion.py; la ventana las prueba en una copia y las aplica.

Las distancias se escriben en la unidad de longitud de pantalla (CampoNumero "longitud": valor() en m)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QRadioButton, QVBoxLayout, QWidget)

from interfaz import textos
from interfaz.paneles.comunes import CampoNumero, Lista


def _delta(formulario, valores=(0.0, 0.0, 0.0)):
    """Tres campos Δx, Δy, Δz en la unidad de longitud."""
    campos = []
    for eje, v in zip("xyz", valores):
        caja = CampoNumero("longitud", -1e5, 1e5)
        caja.poner(v)
        formulario.addRow(f"Δ{eje}", caja)
        campos.append(caja)
    return campos


class _Dialogo(QDialog):
    def __init__(self, padre, titulo, explicacion):
        super().__init__(padre)
        self.setWindowTitle(titulo)
        self.capa = QVBoxLayout(self)
        texto = QLabel(explicacion)
        texto.setWordWrap(True)
        self.capa.addWidget(texto)
        self.formulario = QFormLayout()
        self.capa.addLayout(self.formulario)

    def terminar(self):
        botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        self.capa.addWidget(botones)


def pedir_mover(padre, cuantos):
    d = _Dialogo(padre, "Mover", f"Mueve {cuantos} nodos (los elegidos y los de las barras elegidas). Las barras que "
                                 "no se eligieron se estiran y siguen unidas a los nodos que no se mueven.")
    campos = _delta(d.formulario)
    d.terminar()
    if d.exec() != QDialog.Accepted:
        return None
    return {"delta": [c.valor() for c in campos]}


def pedir_replicar(padre, niveles, cuantos):
    """niveles: [(Plano, texto)] para "a los niveles"."""
    d = _Dialogo(padre, "Replicar", f"Copia lo elegido ({cuantos} objetos). Las copias se unen a los nodos y las "
                                    "barras que ya estén en su lugar.")
    lineal = QRadioButton("Lineal: n copias, cada una a Δ de la anterior")
    a_niveles = QRadioButton("A los niveles marcados (en la misma planta)")
    grupo = QButtonGroup(d)
    for b in (lineal, a_niveles):
        grupo.addButton(b)
    lineal.setChecked(True)
    d.formulario.addRow(lineal)
    campos = _delta(d.formulario, (0.0, 0.0, 3.0))
    n = CampoNumero(minimo=1, maximo=200, entero=True)
    n.poner(1)
    d.formulario.addRow("Copias", n)
    d.formulario.addRow(a_niveles)
    lista = QListWidget()
    for plano, texto in niveles:
        fila = QListWidgetItem(texto)
        fila.setFlags(fila.flags() | Qt.ItemIsUserCheckable)
        fila.setCheckState(Qt.Unchecked)
        fila.setData(Qt.UserRole, plano.valor)
        lista.addItem(fila)
    lista.setMaximumHeight(120)
    d.formulario.addRow(lista)
    a_niveles.setEnabled(bool(niveles))
    apoyos = QCheckBox("Con sus apoyos")
    cargas = QCheckBox("Con sus cargas (en sus mismos casos)")
    d.formulario.addRow(apoyos)
    d.formulario.addRow(cargas)
    d.terminar()
    if d.exec() != QDialog.Accepted:
        return None
    cotas = [lista.item(i).data(Qt.UserRole) for i in range(lista.count())
             if lista.item(i).checkState() == Qt.Checked]
    return {"lineal": lineal.isChecked(), "delta": [c.valor() for c in campos], "n": int(n.valor()),
            "cotas": cotas, "apoyos": apoyos.isChecked(), "cargas": cargas.isChecked()}


def pedir_extruir(padre, modelo, cuantos, seccion=None):
    d = _Dialogo(padre, "Extruir nodos a barras", f"De cada uno de los {cuantos} nodos elegidos sale una cadena de "
                                                  "barras en la dirección Δ (por ejemplo, Δz = −3 m: columnas hacia "
                                                  "abajo).")
    campos = _delta(d.formulario, (0.0, 0.0, -3.0))
    n = CampoNumero(minimo=1, maximo=200, entero=True)
    n.poner(1)
    d.formulario.addRow("Barras en cada cadena", n)
    lista = Lista()
    for s, sec in modelo.secciones.items():
        lista.addItem(textos.nombre(sec, modelo), s)
    lista.addItem("Sin sección", None)
    if seccion is not None:
        lista.setCurrentIndex(max(0, lista.findData(seccion)))
    d.formulario.addRow("Sección", lista)
    d.terminar()
    if d.exec() != QDialog.Accepted:
        return None
    sid = lista.currentData()
    return {"delta": [c.valor() for c in campos], "n": int(n.valor()), "seccion": sid,
            "material": modelo.secciones[sid].material if sid in modelo.secciones else None}


def pedir_dividir(padre, cuantas):
    d = _Dialogo(padre, "Dividir barras", f"Divide las {cuantas} barras elegidas. Sus cargas se reparten y los paños "
                                          "que se apoyan en ellas pasan a las partes.")
    opciones = {}
    grupo = QButtonGroup(d)
    n = CampoNumero(minimo=2, maximo=200, entero=True)
    n.poner(2)
    x = CampoNumero("longitud", 0.0, 1e5)
    x.poner(1.0)
    for clave, texto, campo in (("partes", "En partes iguales", n), ("distancia", "A una distancia del nodo i", x),
                                ("nodos", "En los nodos que caen sobre ellas", None),
                                ("cruces", "Donde se cruzan entre sí (y en sus nodos)", None),
                                ("ejes", "En los ejes (vigas) y los niveles (columnas)", None)):
        boton = QRadioButton(texto)
        grupo.addButton(boton)
        opciones[clave] = boton
        if campo is not None:
            fila = QWidget()
            capa = QHBoxLayout(fila)
            capa.setContentsMargins(0, 0, 0, 0)
            capa.addWidget(boton)
            capa.addWidget(campo)
            capa.addStretch(1)
            d.formulario.addRow(fila)
        else:
            d.formulario.addRow(boton)
    opciones["partes"].setChecked(True)
    d.terminar()
    if d.exec() != QDialog.Accepted:
        return None
    modo = next(c for c, b in opciones.items() if b.isChecked())
    return {"modo": modo, "n": int(n.valor()), "x": x.valor()}
