"""Pestaña Diseño (Propiedades) de una columna: la revisión de sus estribos (modelo/diseno_columna.py, etapa 4).

Solo muestra, como la pestaña Interacción: los estribos son un dato de la sección y se cambian en Definir →
Secciones (con el modelo desbloqueado). En secciones que se despliegan (comunes.Desplegable):
- **Resumen**: ℓu y lo, el rango de Pu y, en cada dirección, Mpr, Ve, Vu, Vc, φVn y el D/C de cortante.
- **Comprobaciones**: la lista con su cláusula (verde cumple, rojo no, gris informativa).
- **Estribos**: los de la sección contra la separación máxima en lo y afuera, con lo que la manda.
"""
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget

from configuracion import colores, formato
from interfaz import textos
from interfaz.paneles.comprobaciones import ArbolComprobaciones, estado, tabla_resumen
from interfaz.paneles.comunes import Desplegable
from modelo.diseno_columna import DIRECCIONES, necesario


def _etiqueta():
    e = QLabel()
    e.setTextFormat(Qt.RichText)
    e.setWordWrap(True)
    return e


def _dc(valor):
    texto = f"{valor:.2f}"
    return f"<span style='color:{colores.NO_CUMPLE}'>{texto}</span>" if valor > 1 + 1e-9 else texto


class PestanaDisenoColumna(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        contenido = QWidget()
        caja = QVBoxLayout(contenido)
        caja.setSpacing(2)
        self.titulo = _etiqueta()
        caja.addWidget(self.titulo)
        self.sec_resumen = Desplegable("Resumen", "columna.resumen", abierto=True)
        self.resumen = _etiqueta()
        QVBoxLayout(self.sec_resumen.cuerpo).addWidget(self.resumen)
        self.sec_comprobaciones = Desplegable("Comprobaciones", "columna.comprobaciones", abierto=True)
        self.arbol = ArbolComprobaciones()
        self.arbol.setMinimumHeight(220)
        QVBoxLayout(self.sec_comprobaciones.cuerpo).addWidget(self.arbol)
        self.sec_estribos = Desplegable("Estribos", "columna.estribos", abierto=True)
        self.estribos = _etiqueta()
        QVBoxLayout(self.sec_estribos.cuerpo).addWidget(self.estribos)
        self.nota = _etiqueta()
        self.nota.setText(f"<span style='color:{colores.INTERFAZ_DESHABILITADO}'>Los estribos son de la sección: se "
                          "cambian en Definir → Secciones (con el modelo desbloqueado).</span>")
        for w in (self.sec_resumen, self.sec_comprobaciones, self.sec_estribos, self.nota):
            caja.addWidget(w)
        caja.addStretch(1)
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setWidget(contenido)
        fuera = QVBoxLayout(self)
        fuera.setContentsMargins(0, 0, 0, 0)
        fuera.addWidget(desplazable)
        self._ultimo = None

    def mostrar(self, modelo, eid, funcion):
        """La columna eid. funcion: ID de barra -> (DisenoColumna o None, pista)."""
        self._ultimo = (modelo, eid, funcion)
        sec = modelo.secciones.get(modelo.elementos[eid].seccion)
        nombre = textos.nombre(sec, modelo) if sec is not None else "sin sección"
        d, pista = funcion(eid)
        if d is None or d.error:
            self.titulo.setText(f"<b>Elemento {eid}</b> — {nombre}")
            texto = pista if d is None else d.error + (f".<br>{d.pista}" if d.pista else "")
            self.resumen.setText(texto)
            self.arbol.clear()
            self.estribos.setText("")
            for w in (self.sec_comprobaciones, self.sec_estribos):
                w.hide()
            return
        for w in (self.sec_comprobaciones, self.sec_estribos):
            w.show()
        self.titulo.setText(f"<b>Elemento {eid}</b> — {nombre} · {estado(d.comprobaciones)}")
        self.resumen.setText(tabla_resumen([(n, v, escape(t)) for n, v, t in self._filas(d)]))
        self.arbol.llenar(d.comprobaciones)
        self.estribos.setText(tabla_resumen([(n, v, escape(t)) for n, v, t in self._filas_estribos(d)]))
        self.sec_estribos.poner_resumen(f"D/C {d.dc_cortante:.2f}")

    @staticmethod
    def _filas(d):
        cantidad = formato.cantidad
        filas = [
            ("ℓu (entre caras)", cantidad(d.lu, "longitud"),
             f"caras a {cantidad(d.xi, 'longitud')} y {cantidad(d.largo - d.xj, 'longitud')} de los nodos (media viga)"),
            ("lo (zona confinada)", cantidad(d.lo, "longitud"), f"la mínima es {cantidad(d.lo_minima, 'longitud')} "
             "(h, ℓu/6 y 18 in, §18.7.5.1)"),
            ("Pu mínima / máxima", f"{cantidad(d.pu_min.valor, 'fuerza')} / {cantidad(d.pu_max.valor, 'fuerza')}",
             f"{d.pu_min.combinacion} / {d.pu_max.combinacion}"),
        ]
        for dr in d.direcciones.values():
            texto = DIRECCIONES[dr.eje]
            if d.especial and dr.ve > 0:
                filas.append((f"Ve, {texto}", cantidad(dr.ve, "fuerza"),
                              f"Mpr de la columna {cantidad(dr.mpr, 'momento')}; {dr.texto_ve}"))
            filas.append((f"Vu del análisis, {texto}", cantidad(dr.vu.valor, "fuerza"), dr.vu.detalle()))
            partes = " / ".join(cantidad(z.phi_vn, "fuerza") for z in dr.zonas)
            nombres = " / ".join("en lo" if z.zona == "confinada" else "afuera" for z in dr.zonas)
            vc = ", ".join(f"Vc {cantidad(z.vc, 'fuerza')}" for z in dr.zonas)
            filas.append((f"φVn {nombres}, {texto}", partes,
                          f"{vc}; {dr.ramas} ramas" + (f"; {dr.motivo_vc}" if dr.motivo_vc else "")))
        filas.append(("D/C cortante", _dc(d.dc_cortante), "el mayor Vu/φVn de las dos direcciones y las zonas"))
        return filas

    @staticmethod
    def _filas_estribos(d):
        cantidad = formato.cantidad
        c = d.concreto
        maximas = necesario(d, c)
        filas = [("Estribo", f"#{c.estribo}", f"{c.ramas} ramas paralelas a h y {c.ramas_b} paralelas a b; "
                  f"{d.apoyo['texto']}")]
        for zona, s in (("confinada", c.s_estribo), ("fuera", c.s_centro or c.s_estribo)):
            if zona not in maximas:
                continue
            tope, manda = maximas[zona]
            rojo = s > tope + 1e-9
            valor = cantidad(s, "seccion")
            if rojo:
                valor = f"<span style='color:{colores.NO_CUMPLE}'>{valor}</span>"
            filas.append((f"s {'en lo' if zona == 'confinada' else 'fuera de lo'}", valor,
                          f"la máxima es {cantidad(tope, 'seccion')}: la manda {manda}"))
        return filas

    def actualizar_unidades(self):
        if self._ultimo is not None and self.isVisible():
            self.mostrar(*self._ultimo)
