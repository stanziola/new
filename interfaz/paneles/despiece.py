"""El despiece de una viga en la pestaña Diseño (desde el 2026-12-10, solo la viga elegida: pedido del usuario) y
en el plano en PDF (interfaz/plano_viga.py): una elevación esquemática dibujada con QPainter, en grises, con el
acero en color (colores.ACERO y ACERO_BASTON). `dibujar` pinta en cualquier QPainter (la pantalla o el PDF).

- Las columnas, en gris, con sus caras (modelo/diseno_viga.caras); la viga, de nodo a nodo, en el orden de la
  viga continua (una quebrada se dibuja estirada).
- Las corridas, de punta a punta (arriba y abajo), con su cantidad y número; los bastones de arriba desde el
  nodo hasta su corte, con su largo desde la cara; los de abajo, centrados entre las caras.
- El largo necesario de cada bastón (modelo/diseno_viga.largos_necesarios), en trazos: gris si el bastón
  alcanza, rojo (colores.NO_CUMPLE) si se queda corto.
- Los estribos, unas rayas por zona con su texto ("E#4@11"), y debajo de cada claro su elemento y ℓn.
- La viga elegida va resaltada (un fondo gris claro); un clic en otro claro emite `elegida` con su ID.

Es solo dibujo: no calcula nada que no esté en modelo/.
"""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from configuracion import colores, formato
from modelo import concreto as cc

ALTO = 200                             # alto del dibujo (px)
ALTO_VIGA = 84                         # alto de la viga dibujada (px): la escala vertical no es la horizontal
MARGEN = 14                            # px a los lados
SEPARACION_ESTRIBOS_MIN_PX = 4         # con estribos más juntos en pantalla, se dibujan cada tantos


def _que_quepa(p, ancho, *textos):
    """El primero de los textos que cabe en ancho (px) con la letra del pintor, o "" si ninguno."""
    medida = p.fontMetrics()
    return next((x for x in textos if medida.horizontalAdvance(x) <= ancho), "")


class Tramo:
    """Lo que se dibuja de un claro: su barra, largo, caras (desde su nodo i), si va al revés en la cadena,
    su sección (la aplicada o la que se está editando) y sus largos necesarios (o None)."""

    def __init__(self, eid, largo, xi, xj, al_reves, concreto, necesarios=None):
        self.eid, self.largo, self.xi, self.xj, self.al_reves = eid, largo, xi, xj, al_reves
        self.concreto, self.necesarios = concreto, necesarios

    def x(self, local):
        """Del x desde el nodo i de la barra al x a lo largo del dibujo (desde el inicio del claro)."""
        return self.largo - local if self.al_reves else local

    def lado(self, lado):
        """El lado del dibujo ("izq" o "der") del extremo i o j de la barra."""
        return {"i": "der", "j": "izq"}[lado] if self.al_reves else {"i": "izq", "j": "der"}[lado]


class VistaDespiece(QWidget):
    elegida = Signal(int)                      # clic en otro claro de la viga continua

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(ALTO)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.tramos = []
        self.actual = None
        self._cajas = []                       # [(x0, x1, eid)] en px, para el clic

    def poner(self, tramos, actual):
        self.tramos, self.actual = list(tramos), actual
        self.update()

    # ---------- Dibujo ----------
    def paintEvent(self, _evento):             # noqa: N802 (nombre de Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self.dibujar(p, self.width(), self.height(), QFont(self.font()))
        p.end()

    def dibujar(self, p, ancho_px, alto_px, letra):
        """Pinta el despiece en p, en un rectángulo de ancho_px × alto_px desde (0, 0), con la letra dada."""
        p.fillRect(QRectF(0, 0, ancho_px, alto_px), QColor(colores.INTERFAZ_FONDO))
        if not self.tramos:
            return
        total = sum(t.largo for t in self.tramos)
        escala = (ancho_px - 2 * MARGEN) / total
        y_arriba = 46
        y_abajo = y_arriba + ALTO_VIGA
        letra.setPointSizeF(max(7.0, letra.pointSizeF() - 1.5))
        p.setFont(letra)
        self._cajas = []
        inicio = MARGEN
        # Fondo del claro elegido y las columnas
        for t in self.tramos:
            x0, x1 = inicio, inicio + t.largo * escala
            if t.eid == self.actual and len(self.tramos) > 1:
                p.fillRect(QRectF(x0, 4, x1 - x0, alto_px - 8), QColor(colores.INTERFAZ_HOVER))
            self._cajas.append((x0, x1, t.eid))
            inicio = x1
        inicio = MARGEN
        for k, t in enumerate(self.tramos):
            izq = min(t.x(t.xi), t.x(t.xj))
            der = max(t.x(t.xi), t.x(t.xj))
            gris = QColor(colores.INTERFAZ_ACTIVO)
            for desde, hasta in ((0.0, izq), (der, t.largo)):
                if hasta - desde > 1e-6:
                    p.fillRect(QRectF(inicio + desde * escala, y_arriba - 18, (hasta - desde) * escala,
                                      ALTO_VIGA + 36), gris)
            inicio += t.largo * escala
        # La viga
        p.setPen(QPen(QColor(colores.INTERFAZ_TEXTO), 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(MARGEN, y_arriba, total * escala, ALTO_VIGA))
        inicio = MARGEN
        for t in self.tramos[:-1]:
            inicio += t.largo * escala
            p.setPen(QPen(QColor(colores.INTERFAZ_ACTIVO_BORDE), 1, Qt.DashLine))
            p.drawLine(QPointF(inicio, y_arriba - 18), QPointF(inicio, y_abajo + 18))
        # El acero
        inicio = MARGEN
        primero = self.tramos[0].concreto
        self._corrida(p, MARGEN, MARGEN + total * escala, y_arriba + 5, primero.n_sup, primero.barra_sup, arriba=True)
        self._corrida(p, MARGEN, MARGEN + total * escala, y_abajo - 7, primero.nx, primero.barra, arriba=False)
        for t in self.tramos:
            self._bastones(p, t, inicio, escala, y_arriba, y_abajo)
            self._estribos(p, t, inicio, escala, y_arriba, y_abajo)
            ancho = t.largo * escala
            texto = _que_quepa(p, ancho, f"Elem. {t.eid} · ℓn {formato.cantidad(t.xj - t.xi, 'longitud')}",
                               f"Elem. {t.eid}", str(t.eid))
            p.setPen(QColor(colores.INTERFAZ_TEXTO if t.eid == self.actual else colores.INTERFAZ_TEXTO_SECUNDARIO))
            p.drawText(QRectF(inicio, y_abajo + 30, ancho, 16), Qt.AlignHCenter, texto)
            inicio += t.largo * escala

    def _corrida(self, p, x0, x1, y, n, barra, arriba):
        p.setPen(QPen(QColor(colores.ACERO), 2.2))
        p.drawLine(QPointF(x0 + 3, y), QPointF(x1 - 3, y))
        p.setPen(QColor(colores.ACERO))
        texto = f"{n}#{barra} corridas"
        alto = 14
        caja = QRectF(x0 + 6, y - alto - 6 if arriba else y - alto - 2, x1 - x0 - 12, alto)
        p.drawText(caja, Qt.AlignLeft | Qt.AlignVCenter, texto)

    def _bastones(self, p, t, inicio, escala, y_arriba, y_abajo):
        c = t.concreto
        li, lj, linf = cc.largos_bastones(c, t.xi, t.xj)
        nec = t.necesarios or {}
        for lado, k, largo in (("i", c.bastones_i, li), ("j", c.bastones_j, lj)):
            necesario = nec.get(lado)
            corto = necesario is not None and k and largo < necesario.largo - 1e-6
            desde_nodo = 0.0 if lado == "i" else t.largo
            hasta = min(max(t.xi + largo, 0.0), t.largo) if lado == "i" else max(t.xj - largo, 0.0)
            y = y_arriba + 15
            if k:
                a, b = sorted((t.x(desde_nodo), t.x(hasta)))
                p.setPen(QPen(QColor(colores.ACERO_BASTON), 2.6))
                p.drawLine(QPointF(inicio + a * escala + 3, y), QPointF(inicio + b * escala - 1, y))
                texto = f"+{k}#{c.barra_sup} ({formato.cantidad(largo, 'longitud')})"
                # El de la izquierda pegado a su línea y el de la derecha una fila más abajo: no se enciman
                fila = y + 2 if t.lado(lado) == "izq" else y + 16
                self._texto_baston(p, inicio, escala, a, b, fila, texto, t.lado(lado), corto)
            if necesario is not None and necesario.largo > 0:
                fin = (t.xi + necesario.largo) if lado == "i" else (t.xj - necesario.largo)
                fin = min(max(fin, 0.0), t.largo)
                a, b = sorted((t.x(t.xi if lado == "i" else t.xj), t.x(fin)))
                color = colores.NO_CUMPLE if corto or (necesario.cantidad or 0) > k else colores.INTERFAZ_DESHABILITADO
                p.setPen(QPen(QColor(color), 1.2, Qt.DashLine))
                p.drawLine(QPointF(inicio + a * escala, y + 5), QPointF(inicio + b * escala, y + 5))
        necesario = nec.get("inf")
        medio = (t.xi + t.xj) / 2
        y = y_abajo - 15
        if c.bastones_inf:
            a, b = sorted((t.x(medio - linf / 2), t.x(medio + linf / 2)))
            corto = necesario is not None and linf < necesario.largo - 1e-6
            p.setPen(QPen(QColor(colores.ACERO_BASTON), 2.6))
            p.drawLine(QPointF(inicio + a * escala, y), QPointF(inicio + b * escala, y))
            texto = f"+{c.bastones_inf}#{c.barra} ({formato.cantidad(linf, 'longitud')})"
            self._texto_baston(p, inicio, escala, a, b, y - 16, texto, "centro", corto)
        if necesario is not None and necesario.largo > 0:
            a, b = sorted((t.x(medio - necesario.largo / 2), t.x(medio + necesario.largo / 2)))
            color = (colores.NO_CUMPLE if (c.bastones_inf and linf < necesario.largo - 1e-6)
                     or (necesario.cantidad or 0) > c.bastones_inf else colores.INTERFAZ_DESHABILITADO)
            p.setPen(QPen(QColor(color), 1.2, Qt.DashLine))
            p.drawLine(QPointF(inicio + a * escala, y - 5), QPointF(inicio + b * escala, y - 5))

    @staticmethod
    def _texto_baston(p, inicio, escala, a, b, y, texto, donde, corto):
        p.setPen(QColor(colores.NO_CUMPLE if corto else colores.ACERO_BASTON))
        largo_px = (b - a) * escala
        texto = _que_quepa(p, largo_px + 30, texto) or texto.split(" (")[0]     # sin el largo, si no cabe
        ancho = max(largo_px, p.fontMetrics().horizontalAdvance(texto) + 2)
        x = inicio + (a + b) / 2 * escala - ancho / 2
        if donde == "izq":
            x = inicio + a * escala + 4
        elif donde == "der":
            x = inicio + b * escala - ancho - 4
        alineado = {"izq": Qt.AlignLeft, "der": Qt.AlignRight}.get(donde, Qt.AlignHCenter)
        p.drawText(QRectF(x, y, ancho, 14), alineado | Qt.AlignVCenter, texto)

    def _estribos(self, p, t, inicio, escala, y_arriba, y_abajo):
        c = t.concreto
        if not c.estribo:
            return
        p.setPen(QPen(QColor(colores.INTERFAZ_ACTIVO_BORDE), 1))
        for x0, x1, s, _zona in cc.zonas_viga(c, t.xi, t.xj):
            if s <= 0:
                continue
            paso = s
            while paso * escala < SEPARACION_ESTRIBOS_MIN_PX:
                paso *= 2
            x = x0 + 0.05 if abs(x0 - t.xi) < 1e-9 else x0 + paso
            while x < x1 - 1e-9:
                xp = inicio + t.x(x) * escala
                p.drawLine(QPointF(xp, y_arriba + 2), QPointF(xp, y_abajo - 2))
                x += paso
        p.setPen(QColor(colores.INTERFAZ_TEXTO_SECUNDARIO))
        tramos = cc.zonas_viga(c, t.xi, t.xj)
        vistos = set()
        for x0, x1, s, zona in tramos:
            if zona in vistos and zona == "extremos":
                continue
            vistos.add(zona)
            a, b = sorted((t.x(x0), t.x(x1)))
            texto = _que_quepa(p, (b - a) * escala + 6, f"E#{c.estribo}@{formato.compacto(s, 'seccion')}",
                               f"@{formato.compacto(s, 'seccion')}")
            if texto:
                p.drawText(QRectF(inicio + a * escala - 3, y_abajo + 4, (b - a) * escala + 6, 14), Qt.AlignHCenter,
                           texto)

    # ---------- Clic ----------
    def mousePressEvent(self, evento):         # noqa: N802 (nombre de Qt)
        x = evento.position().x()
        for x0, x1, eid in self._cajas:
            if x0 <= x <= x1 and eid != self.actual:
                self.elegida.emit(eid)
                return
        super().mousePressEvent(evento)
