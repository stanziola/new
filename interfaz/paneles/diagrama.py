"""Panel Diagrama (abajo del dibujo): lo que se ve arriba, para UNA barra.

Sigue a la barra de arriba: muestra el resultado que está prendido ahí (Deformada, Axial, Cortante,
Momento o Torsión), del caso o la combinación activos, para la barra seleccionada. No tiene listas
propias: lo que cambia lo que se ve es siempre la barra de arriba.
- En el eje horizontal, la distancia x desde el nodo i, de 0 a L (el eje x local). Así una columna
  también se ve acostada y cabe en un panel ancho.
- Con un diagrama (N, T o una fuerza por plano global: "M_YZ", "V_XZ"…, modelo/analisis.FUERZAS_GLOBALES):
  el valor en el eje vertical; los momentos del lado de la tracción (positivo hacia abajo, como el de una
  viga en 3D); N, V y T positivos hacia arriba. Momentos y cortantes van por PLANO GLOBAL (decisión del
  usuario, 2026-12-06); N y T no dependen de los ejes.
- Con Deformada: los desplazamientos de la barra en ejes GLOBALES, sin amplificar: Δx, Δy y Δz
  juntos (Total) o solo el elegido arriba.
- El título es corto ("Elemento 2 — Momento en el plano Y–Z"); el detalle (nodos, en qué plano o ejes va el
  resultado y de qué caso o combinación es) sale al pasar el mouse sobre él.
- A la derecha, solo el valor de lo que se está viendo en el corte, con nombres cortos (pedido del usuario,
  2026-12-10): M (o M máx y M mín con la envolvente; la combinación de cada uno, en el tooltip), +φMn, −φMn (o
  φVn) y D/C, nada más. El máximo y el mínimo de la barra no se listan: se ven en la curva.
- Con el momento o la cortante del plano de flexión fuerte de una viga diseñada (modelo/diseno_viga.py: el
  x–z local, analisis.eje_fuerte), o con el momento de un plano que contiene a una columna con diagrama de
  interacción, DOS gráficas lado a lado: a la izquierda «Resistencia» (el diagrama con +φMn y −φMn, en escalón
  con los bastones, o ±φVn, en líneas a trazos y sin rótulos, y las caras de las columnas; en pórtico especial,
  también ±Ve por capacidad, en trazo y punto) y a la derecha «D/C» a
  lo largo de la barra (Mu/φMn, Vu/φVn o el D/C P–M radial de la columna), pintada con el degradado del 3D
  (colores.degradado_dc), con el 1.0.
  En una viga, el D/C solo entre las caras (lo que se diseña); con la envolvente de diseño, el mayor de
  las 13 combinaciones. En el corte se lee también la capacidad y el D/C.
- Un deslizador (o el campo x) mueve el corte a lo largo de la barra. En una carga puntual justo en
  el corte, el valor es el de después de la carga. El corte se ve también en 3D: un punto verde
  sobre la barra (y una línea hasta la curva del diagrama), para saber en qué barra y en qué punto se
  lee (la señal `corte`; lo dibuja la ventana).
Los números salen de modelo/analisis.py (fuerzas_en, fuerzas_en_x y desplazamientos_globales), que
usa las fórmulas de calculo/rigidez/diagramas.py: aquí no hay fórmulas.
"""
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.collections import PolyCollection
from matplotlib.figure import Figure
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QDockWidget, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget

from configuracion import colores, formato, unidades
from configuracion import interfaz as ui
from interfaz.paneles.comunes import CampoNumero
from interfaz.textos import EJES_FUERZA, NOMBRE_FUERZA, SIMBOLO_FUERZA
from interfaz.vista3d.resultados import DEFORMADAS
from modelo.analisis import (contiene, desplazamientos_globales, eje_fuerte, envolvente_en_x, fuerzas_en,
                             fuerzas_en_x, geometria)
from modelo import concreto as cc
from modelo.diseno_viga import curva_dc, dc_a_lo_largo
from modelo.interaccion import dc_columna_en

NOMBRE = {"deformada": "Deformada total", "Dx": "Desplazamiento Δx", "Dy": "Desplazamiento Δy",
          "Dz": "Desplazamiento Δz", **NOMBRE_FUERZA}
# En qué ejes está cada resultado: va en el tooltip del título
EJES = EJES_FUERZA
GLOBALES = (("Dx", "Δx"), ("Dy", "Δy"), ("Dz", "Δz"))
SIMBOLO = dict(GLOBALES)


def magnitud_de(componente):
    return "fuerza" if componente == "N" or componente.startswith("V") else "momento"


def letra(resultado):
    """El nombre corto de lo que se ve: "M" o "V" (sin el plano: va en el título), "N" o "T"."""
    return resultado[0] if resultado[:2] in ("M_", "V_") else SIMBOLO_FUERZA[resultado]


def _texto_dc(valor):
    """El D/C para la lectura del corte: en rojo si pasa de 1 (como en Comprobaciones)."""
    if valor is None or not np.isfinite(valor):
        return "—"
    texto = f"{valor:.2f}"
    return f"<span style='color:{colores.NO_CUMPLE}'>{texto}</span>" if valor > 1 + 1e-9 else texto


def _sin_ruido(valores):
    """Un diagrama que es cero salvo el redondeo (1e-12) queda en cero: si no, matplotlib lo escala y el
    eje dice "1e-12" (el My de una columna de un marco plano que se dobla en su otro eje)."""
    v = np.asarray(valores, dtype=float)
    return np.zeros_like(v) if len(v) and np.abs(v).max() < 1e-9 else v


def pintar_dc(ax, x, dc):
    """La curva D/C a lo largo de x, rellena por tramos con el color del degradado (colores.degradado_dc, el
    mismo de las barras en 3D), y la recta del 1.0. Los NaN (fuera de las caras de una viga) quedan sin
    pintar."""
    poligonos, medios = [], []
    for k in range(len(x) - 1):
        if x[k + 1] <= x[k] or not (np.isfinite(dc[k]) and np.isfinite(dc[k + 1])):
            continue
        poligonos.append([(x[k], 0), (x[k], dc[k]), (x[k + 1], dc[k + 1]), (x[k + 1], 0)])
        medios.append((dc[k] + dc[k + 1]) / 2)
    pintura = [tuple(c / 255) for c in colores.degradado_dc(medios)] if medios else []
    # El borde del mismo color tapa las rayas blancas que deja el suavizado entre dos tramos vecinos
    ax.add_collection(PolyCollection(poligonos, facecolors=pintura, edgecolors=pintura, linewidths=0.5, alpha=0.85))
    ax.plot(x, dc, color=colores.DIAGRAMA_BORDE, linewidth=1)
    ax.axhline(1.0, color=colores.DC_5, linewidth=1, linestyle="--")
    finitos = dc[np.isfinite(dc)]
    ax.set_ylim(0, max(1.15, 1.1 * float(finitos.max())) if len(finitos) else 1.15)


def _color_global(clave):
    """Δx, Δy y Δz, con los colores de los ejes X, Y y Z de la esquina del dibujo."""
    return {"Dx": colores.EJE_X, "Dy": colores.EJE_Y, "Dz": colores.EJE_Z}[clave]


class _Contenido(QWidget):
    """Lo que va dentro del panel: un poco más alto de lo que Qt le daría solo."""

    def sizeHint(self):                          # noqa: N802 (nombre de Qt)
        return QSize(800, ui.ALTO_PANEL_DIAGRAMA)


class PanelDiagrama(QDockWidget):
    corte = Signal(object)                     # (ID de barra, x en m) del corte, o None si no hay

    def __init__(self, parent=None):
        super().__init__("Diagrama", parent)
        self.setObjectName("diagrama")
        contenido = _Contenido()
        izquierda = QVBoxLayout()
        self.titulo = QLabel()
        izquierda.addWidget(self.titulo)
        self.aviso = QLabel()
        self.aviso.setAlignment(Qt.AlignCenter)
        self.aviso.setWordWrap(True)
        self.aviso.setStyleSheet(f"color: {colores.INTERFAZ_DESHABILITADO};")
        izquierda.addWidget(self.aviso, 1)
        self.figura = Figure(figsize=(7, 1.8), tight_layout=True)
        self.lienzo = FigureCanvasQTAgg(self.figura)
        self.lienzo.setMinimumHeight(120)
        izquierda.addWidget(self.lienzo, 1)
        abajo = QHBoxLayout()
        self.deslizador = QSlider(Qt.Horizontal)
        self.deslizador.setRange(0, ui.PASOS_DESLIZADOR)
        self.deslizador.setToolTip("Mueve el corte a lo largo de la barra")
        self.deslizador.valueChanged.connect(self._deslizado)
        self.x = CampoNumero("longitud", 0.0, 1e6)
        self.x.setToolTip("Distancia del corte desde el nodo i (eje x local)")
        self.x.terminado.connect(self._x_escrito)
        self.etiqueta_corte = QLabel("x =")
        abajo.addWidget(self.etiqueta_corte)
        abajo.addWidget(self.deslizador, 1)
        abajo.addWidget(self.x)
        izquierda.addLayout(abajo)

        self.lectura = QLabel()                    # los valores en el corte, como una tabla
        self.lectura.setTextFormat(Qt.RichText)
        self.lectura.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.lectura.setMinimumWidth(190)

        diseno = QHBoxLayout(contenido)
        diseno.addLayout(izquierda, 1)
        diseno.addWidget(self.lectura)
        self.setWidget(contenido)
        self._modelo = self._rc = self._eid = self._resultado = None
        self._largo = 0.0
        self._lineas = []
        self._revision_de = None                   # función ID de barra -> lo que se revisa (ventana._revision_de)
        self._rev = None                           # lo que se revisa de la barra a la vista, o None
        self._local = None                         # con una viga: ("My" o "Vz", signo con que se ve en el plano)
        self._vaciar("Selecciona una barra")

    # ---------- Qué se muestra ----------
    def mostrar_envolvente(self, modelo, env, eid, resultado, revision=None):
        """La envolvente de la barra eid: la curva de máximos y la de mínimos de la fuerza `resultado`
        y, en el corte, los dos valores con la combinación que da cada uno. Sin deformada.
        revision: función ID de barra -> ("viga", DisenoViga, combinados) o ("columna", combinados), con
        combinados una función que da las 13 combinaciones (para la envolvente), o None; con ella, la
        resistencia y el D/C (None: una sola gráfica)."""
        self._revision_de = revision
        if resultado not in EJES:
            self._vaciar("La envolvente es de fuerzas internas: elige arriba Axial, Cortante, Momento o Torsión")
        elif eid is None or eid not in env.barras:
            self._vaciar(f"Selecciona una barra para ver aquí la envolvente de {NOMBRE[resultado]}")
        else:
            self._mostrar(modelo, None, eid, resultado, env)

    def mostrar(self, modelo, rc, eid, resultado, revision=None):
        """La barra eid con los resultados rc (de un caso o de una combinación) y el resultado que
        está prendido en la barra de arriba: "deformada", una fuerza ("N", "M_YZ"...) o None.
        revision: como en mostrar_envolvente."""
        self._revision_de = revision
        if rc is None:
            self._vaciar("Analiza el modelo (▶) para ver aquí los resultados de una barra")
        elif resultado not in NOMBRE:
            self._vaciar("Elige arriba qué ver: Deformada, Axial, Cortante, Momento o Torsión")
        elif eid is None or eid not in modelo.elementos or eid not in rc.res.fuerzas:
            self._vaciar(f"Selecciona una barra para ver aquí: {NOMBRE[resultado]}")
        else:
            self._mostrar(modelo, rc, eid, resultado, None)

    def _mostrar(self, modelo, rc, eid, resultado, env):
        otra = (eid != self._eid)
        self._modelo, self._rc, self._eid, self._resultado, self._env = modelo, rc, eid, resultado, env
        self._largo = geometria(modelo, eid)[2]
        self.x.actualizar_unidades()
        if otra:
            self.deslizador.blockSignals(True)
            self.deslizador.setValue(ui.PASOS_DESLIZADOR // 2)    # el corte empieza al centro
            self.deslizador.blockSignals(False)
        for w in (self.deslizador, self.x, self.etiqueta_corte):
            w.setEnabled(True)
        self.aviso.hide()
        self.lienzo.show()
        self._dibujar()

    def _vaciar(self, texto):
        self._modelo = self._rc = self._eid = self._resultado = self._env = self._rev = None
        self.titulo.setText("")
        self.titulo.setToolTip("")
        self.aviso.setText(texto)
        self.aviso.show()
        self.lienzo.hide()
        for w in (self.deslizador, self.x, self.etiqueta_corte):
            w.setEnabled(False)
        self.lectura.setText("")
        self.lectura.setToolTip("")
        self.corte.emit(None)

    def _x_actual(self):
        return self._largo * self.deslizador.value() / ui.PASOS_DESLIZADOR

    # ---------- Dibujo ----------
    def _dibujar(self):
        if self._eid is None:
            return
        modelo, rc, eid, resultado = self._modelo, self._rc, self._eid, self._resultado
        el = modelo.elementos[eid]
        # Título corto; el detalle (nodos, ejes del resultado y caso o combinación), en su tooltip
        self.titulo.setText(f"<b>Elemento {eid}</b> — {NOMBRE[resultado]}")
        ejes = "ejes globales" if resultado in DEFORMADAS else EJES[resultado]
        self.titulo.setToolTip(f"{'Columna' if modelo.es_columna(eid) else 'Barra'} del nodo {el.ni} al {el.nj}"
                               f" · {NOMBRE[resultado]}: {ejes} · {(self._env or rc).nombre}")
        fl = unidades.factor("longitud")
        self.figura.clear()
        rev = self._rev = self._revision()
        if rev is None:
            ax, ax_dc = self.figura.add_subplot(111), None
        else:
            ax, ax_dc = self.figura.subplots(1, 2)
        if resultado in DEFORMADAS:
            d = desplazamientos_globales(modelo, rc, eid)
            fd = unidades.factor("desplazamiento")
            claves = [c for c, _ in GLOBALES] if resultado == "deformada" else [resultado]
            for clave in claves:
                ax.plot(d["x"] / fl, d[clave] / fd, color=_color_global(clave), linewidth=1.4,
                        label=f"{SIMBOLO[clave]} (global)")
            if len(claves) > 1:
                ax.legend(fontsize=7, loc="best")
            nombre = "desplazamiento" if len(claves) > 1 else SIMBOLO[resultado]
            ax.set_ylabel(f"{nombre} ({unidades.simbolo('desplazamiento')})", fontsize=8)
        elif self._env is not None:                   # envolvente: la curva de máximos y la de mínimos
            magnitud = magnitud_de(resultado)
            d = self._env.barras[eid]
            maximo, minimo, _imax, _imin = (_sin_ruido(v) for v in d[resultado])
            x, f = d["x"] / fl, unidades.factor(magnitud)
            for y, estilo in ((maximo / f, "-"), (minimo / f, "--")):
                ax.plot(x, y, color=colores.DIAGRAMA_BORDE, linewidth=1, linestyle=estilo)
                ax.fill_between(x, y, 0, where=y >= 0, color=colores.DIAGRAMA_POSITIVO, alpha=0.55, interpolate=True)
                ax.fill_between(x, y, 0, where=y < 0, color=colores.DIAGRAMA_NEGATIVO, alpha=0.55, interpolate=True)
            if resultado.startswith("M"):           # momentos: del lado de la tracción (positivo abajo)
                ax.invert_yaxis()
            ax.set_ylabel(f"{letra(resultado)} ({unidades.simbolo(magnitud)})", fontsize=8)
            self.titulo.setText(f"<b>Elemento {eid}</b> — {self._env.nombre}: {NOMBRE[resultado]}")
        else:
            magnitud = magnitud_de(resultado)
            d = fuerzas_en(modelo, rc, eid)
            x, y = d["x"] / fl, _sin_ruido(d[resultado]) / unidades.factor(magnitud)
            ax.plot(x, y, color=colores.DIAGRAMA_BORDE, linewidth=1)
            ax.fill_between(x, y, 0, where=y >= 0, color=colores.DIAGRAMA_POSITIVO, alpha=0.8, interpolate=True)
            ax.fill_between(x, y, 0, where=y < 0, color=colores.DIAGRAMA_NEGATIVO, alpha=0.8, interpolate=True)
            if resultado.startswith("M"):           # momentos: del lado de la tracción (positivo abajo)
                ax.invert_yaxis()
            ax.set_ylabel(f"{letra(resultado)} ({unidades.simbolo(magnitud)})", fontsize=8)
        ax.axhline(0, color=colores.INTERFAZ_DESHABILITADO, linewidth=0.8)
        ejes = [ax] if ax_dc is None else [ax, ax_dc]
        if ax_dc is not None:
            self._dibujar_revision(ax, ax_dc, rev, fl)
        for eje in ejes:                       # sin rótulo en x (decía el ID del nodo i: se leía como metros)
            eje.set_xlim(0, self._largo / fl)
            eje.tick_params(labelsize=7)
        self._lineas = [eje.axvline(self._x_actual() / fl, color=colores.SELECCIONADO, linewidth=1) for eje in ejes]
        self.lienzo.draw_idle()
        self._leer(self._x_actual())

    # ---------- Resistencia y demanda/capacidad ----------
    def _revision(self):
        """Lo que se revisa de la barra con lo que se ve: ("viga", DisenoViga, combinados) con el momento o
        la cortante del plano de flexión fuerte de una viga diseñada (self._local: la componente local, "My" o
        "Vz", y el signo con que se ve en el plano), ("columna", combinados) con el momento de un plano que
        contiene a una columna con diagrama de interacción; si no, None (una sola gráfica)."""
        self._local = None
        resultado = self._resultado
        if self._revision_de is None or resultado[:2] not in ("M_", "V_"):
            return None
        try:
            rev = self._revision_de(self._eid)
        except (ValueError, KeyError):
            return None
        if rev is None:
            return None
        if rev[0] == "viga":
            self._local = eje_fuerte(self._modelo, self._eid, resultado)
            return rev if self._local is not None else None
        if rev[0] == "columna" and resultado.startswith("M") and contiene(self._modelo, self._eid, resultado):
            return rev
        return None

    def _dibujar_revision(self, ax, ax_dc, rev, fl):
        """A la izquierda, sobre el diagrama, la resistencia (+φMn y −φMn, o ±φVn, a trazos y sin rótulos, y las
        caras de las columnas), con el título «Resistencia»; a la derecha, el D/C a lo largo de la barra, con el
        título «D/C» (pedido del usuario, 2026-12-10)."""
        resultado = self._resultado
        if rev[0] == "viga":
            d = rev[1]
            local, s = self._local
            f = unidades.factor(magnitud_de(resultado))
            if local == "My":                 # en el plano se ve s × My: φMn+ va del lado de s
                medio = (d.xi + d.xj) / 2
                pos, neg = (float(v[0]) for v in d.phi_mn_en([medio]))
                capacidades = (s * pos, -s * neg)
            else:
                capacidades = (d.phi_vn, -d.phi_vn)
            escalon = local != "My" and len(d.zonas) > 1      # estribos en zonas: ±φVn de cada zona
            bastones = local == "My" and cc.tiene_bastones(d.concreto)     # φMn en escalón: cada tramo con sus barras
            for k, valor in enumerate(capacidades):
                if bastones:
                    xs, ys = self._escalon_flexion(d, k == 0)
                    ax.plot(xs / fl, s * ys * (1 if k == 0 else -1) / f, color=colores.DC_5, linewidth=1,
                            linestyle="--")
                elif escalon:
                    signo = 1 if valor > 0 else -1
                    for zona in d.zonas:
                        for x0, x1 in zona.tramos:        # dentro de la columna, el de la cara
                            x0 = 0.0 if x0 <= d.xi + 1e-9 else x0
                            x1 = d.largo if x1 >= d.xj - 1e-9 else x1
                            ax.hlines(signo * zona.phi_vn / f, x0 / fl, x1 / fl, color=colores.DC_5, linewidth=1,
                                      linestyle="--")
                    for x_borde in sorted({x for zona in d.zonas for x0, x1 in zona.tramos for x in (x0, x1)})[1:-1]:
                        ax.vlines(x_borde / fl, signo * d.zonas[1].phi_vn / f, signo * d.zonas[0].phi_vn / f,
                                  color=colores.DC_5, linewidth=1, linestyle="--")
                else:
                    ax.axhline(valor / f, color=colores.DC_5, linewidth=1, linestyle="--")
            if local != "My" and d.v_ve is not None:          # pórtico especial: ±Ve por capacidad (§18.6.5)
                xv = np.asarray(d.x, dtype=float) / fl
                for signo in (1, -1):
                    ax.plot(xv, signo * np.asarray(d.v_ve) / f, color=colores.DC_4, linewidth=1, linestyle="-.")
            for eje in (ax, ax_dc):
                for cara in (d.xi, d.xj):
                    eje.axvline(cara / fl, color=colores.INTERFAZ_DESHABILITADO, linewidth=0.8, linestyle=":")
            ax_dc.axvspan(0, d.xi / fl, color=colores.INTERFAZ_BORDE, alpha=0.7, linewidth=0)
            ax_dc.axvspan(d.xj / fl, d.largo / fl, color=colores.INTERFAZ_BORDE, alpha=0.7, linewidth=0)
            ax.set_title("Resistencia", fontsize=8)
            x, dc = dc_a_lo_largo(d, local, list(rev[2]().values()) if self._env is not None else [self._rc])
        else:
            x, dc = self._dc_columna(rev[1])               # la columna: sin capacidad dibujada a la izquierda
        pintar_dc(ax_dc, np.asarray(x) / fl, dc)
        ax_dc.set_title("D/C", fontsize=8)

    @staticmethod
    def _escalon_flexion(d, positivo):
        """(x, φMn) de la viga en escalón (m desde el nodo i): φMn+ (positivo) o φMn− de cada tramo entre los
        cortes de sus bastones, con las barras que tiene (en el corte mismo, ya no cuentan)."""
        bordes = sorted({0.0, d.largo, *[x for x in cc.bordes_acero(d.concreto, d.xi, d.xj)]})
        xs, ys = [], []
        for a, b in zip(bordes, bordes[1:]):
            pos, neg = d.phi_mn_en([(a + b) / 2])
            valor = float((pos if positivo else neg)[0])
            xs += [a, b]
            ys += [valor, valor]
        return np.array(xs), np.array(ys)

    def _dc_columna(self, combinados, x=None):
        """(x, D/C P–M) de la columna: de lo que se ve o, con la envolvente, el mayor de las 13
        combinaciones en cada punto."""
        if self._env is None:
            return dc_columna_en(self._modelo, self._rc, self._eid, x)
        lado = None
        if x is None:
            datos = self._env.barras[self._eid]
            x, lado = datos["x"], datos["lado"]
        dc = None
        for rc in combinados().values():
            _x, valores = dc_columna_en(self._modelo, rc, self._eid, x, lado)
            dc = valores if dc is None else np.maximum(dc, valores)
        return np.asarray(x, dtype=float), dc

    def _lectura_revision(self, x, valores):
        """Las filas de la capacidad y el D/C en el corte x: +φMn y −φMn (con las barras que hay en x; −φMn con
        su signo) o φVn, y el D/C ("—" dentro de la columna, donde no se diseña). valores: los de la fuerza que
        se ve (uno, o el máximo y el mínimo de la envolvente)."""
        rev = self._rev
        if rev[0] == "columna":
            return [("D/C", _texto_dc(float(self._dc_columna(rev[1], [x])[1][0])))]
        d = rev[1]
        local, s = self._local
        valores = [s * v for v in valores]                   # de lo que se ve en el plano a los ejes locales
        if local == "My":
            pos, neg = (float(v[0]) for v in d.phi_mn_en([x]))      # con las barras que hay en x
            filas = [("+φMn", formato.cantidad(pos, "momento")), ("−φMn", formato.cantidad(-neg, "momento"))]
        else:
            filas = [("φVn", formato.cantidad(float(d.phi_vn_en(x)), "fuerza"))]
            if d.v_ve is not None and d.xi - 1e-9 <= x <= d.xj + 1e-9:
                filas.insert(0, ("Ve", formato.cantidad(float(np.interp(x, np.asarray(d.x, dtype=float), d.v_ve)),
                                                        "fuerza")))
        if not d.xi - 1e-9 <= x <= d.xj + 1e-9:
            return filas + [("D/C", "—")]
        return filas + [("D/C", _texto_dc(float(max(curva_dc(d, local, valores, x)))))]

    def _leer(self, x):
        """El valor en el corte x (m) de lo que se está viendo, y la línea del corte."""
        if self._eid is None:
            return
        self.x.poner(x)
        ayuda = ""
        if self._resultado in DEFORMADAS:
            d = desplazamientos_globales(self._modelo, self._rc, self._eid, x=[x])
            valores = {clave: float(d[clave][0]) for clave, _ in GLOBALES}
            if self._resultado == "deformada":
                filas = [(simbolo, formato.cantidad(valores[clave], "desplazamiento")) for clave, simbolo in GLOBALES]
                filas.append(("|Δ|", formato.cantidad(float(np.linalg.norm(list(valores.values()))),
                                                      "desplazamiento")))
            else:
                filas = [(SIMBOLO[self._resultado], formato.cantidad(valores[self._resultado], "desplazamiento"))]
        elif self._env is not None:
            vmax, vmin, cmax, cmin = envolvente_en_x(self._env, self._eid, self._resultado, x)
            magnitud, nombre = magnitud_de(self._resultado), letra(self._resultado)
            filas = [(f"{nombre} máx", formato.cantidad(vmax, magnitud)),
                     (f"{nombre} mín", formato.cantidad(vmin, magnitud))]
            ayuda = f"{nombre} máx: {cmax}\n{nombre} mín: {cmin}"     # la combinación de cada uno
            if self._rev is not None:
                filas += self._lectura_revision(x, [vmax, vmin])
        else:
            valor = fuerzas_en_x(self._modelo, self._rc, self._eid, x)[self._resultado]
            filas = [(letra(self._resultado), formato.cantidad(valor, magnitud_de(self._resultado)))]
            if self._rev is not None:
                filas += self._lectura_revision(x, [valor])

        def fila(nombre, valor):
            return f"<tr><td><b>{nombre}</b>&nbsp;&nbsp;</td><td align='right'><b>{valor}</b></td></tr>"

        self.lectura.setText("<table>" + "".join(fila(n, v) for n, v in filas) + "</table>")
        self.lectura.setToolTip(ayuda)
        if self._lineas:
            corte = x / unidades.factor("longitud")
            for linea in self._lineas:
                linea.set_xdata([corte, corte])
            self.lienzo.draw_idle()
        self.corte.emit((self._eid, float(x)))

    def _deslizado(self, *_):
        self._leer(self._x_actual())

    def _x_escrito(self):
        """El corte en una x exacta: el deslizador va a la posición más cercana."""
        if self._eid is None or self._largo <= 0:
            return
        x = min(max(self.x.valor(), 0.0), self._largo)
        self.deslizador.blockSignals(True)
        self.deslizador.setValue(round(x / self._largo * ui.PASOS_DESLIZADOR))
        self.deslizador.blockSignals(False)
        self._leer(x)
