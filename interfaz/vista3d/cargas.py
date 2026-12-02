"""Dibujo de las cargas del caso activo (al editar): todas con flechas, del color colores.CARGA y translúcidas.

Decisión del usuario (diciembre de 2026, que cambia la de noviembre para las de área): cada tipo de carga con su
forma, como ETABS:
- de área: un **prisma translúcido** sobre el paño (una masa), de alto proporcional a |q|, con sus aristas y su
  valor;
- distribuida transversal: **flechas planas** (cabeza triangular en el plano de la barra y de la carga), con la
  línea de las colas;
- puntual, momento y las de los nodos: **flechas 3D sólidas** (cilindro y cono, con luz); las reacciones usan
  las mismas;
- a lo largo de una columna (su peso propio): flechas sólidas encadenadas **sobre el eje**, dibujadas en una
  **capa de encima** (VistaModelo.capa): se ven a través del concreto.
Antes (noviembre de 2026) todas eran flechas de línea, también las distribuidas y las de
área. Las bandas y las láminas de antes no servían para todo (el peso propio de una columna, paralelo a la
barra, ya era de flechas) y una pared con succión (las cargas de viento, etapa 8) se lee mejor con flechas.
Como en SAP2000, ETABS o Ftool:
- Todas las flechas tienen la cabeza del mismo tamaño (ui.CABEZA_FLECHA × el largo de referencia, que es
  ui.TAMANO_CARGA × el tamaño del modelo); lo que cambia con el valor es el cuerpo. Van sin iluminación, en
  un solo color, como en los programas de dibujo.
- Distribuida transversal a la barra (uniforme, trapezoidal, el peso propio de una viga, la de las losas):
  una flecha en el inicio (a), otra en el final (b) y las demás parejas entre ellas, más o menos una cada
  ui.SEPARACION_CARGA × el largo de referencia (posiciones). Cada una mide lo que vale la carga en su punto:
  la mayor distribuida del dibujo mide el largo de referencia y una pequeña, al menos ui.MINIMO_FLECHA de
  eso (todas sus flechas crecen igual: no cambia de forma). Una línea une las colas: la trapezoidal se ve
  como un trapecio. Las flechas van del lado de donde viene la carga y su punta toca la barra (con la
  sección real, la cara de la sección de ese lado). Si la carga cambia de signo, desde el cero las flechas
  van del otro lado y cada tramo tiene su línea, que baja a la barra en el cero.
- Distribuida a lo largo de la barra (el peso propio de una columna): flechas encadenadas, punta con cola,
  de a hasta b, al costado de la barra (en z local, fuera de la cara con la sección real), para que no
  queden tapadas por el concreto.
- De área (la muerta adicional y la viva de cada paño de losa; en el caso de peso propio, el peso de la
  losa): una rejilla de flechas sobre el paño con las cuatro esquinas y los bordes (flechas_area), más o
  menos una cada ui.SEPARACION_CARGA_AREA × el largo de referencia, y el contorno de sus extremos de afuera.
  Sirve para cualquier plano: la carga que empuja llega a la cara desde afuera; la que tira (la succión en
  una pared, o una losa que sube) sale de ella hacia afuera.
- Puntuales y momentos: una flecha del largo de referencia (doble el momento, con la regla de la mano
  derecha, que sale de la cara del lado al que apunta).
- Dos flechas iguales en el mismo lugar (dos vigas vecinas con la misma carga, en su nodo común) se dibujan
  una vez.
- Peso propio y losas: no son cargas guardadas. El peso propio sale de modelo/analisis.cargas_de_peso_propio;
  la carga de las losas sobre sus vigas y las de área las da la ventana.
El valor de cada carga va en su etiqueta (Etiquetas → Valores de las cargas). flecha, flecha_doble y
flechas_en_nodo las usa también el dibujo de las reacciones (resultados.py).
"""
import numpy as np
import pyvista as pv

from configuracion import colores, formato
from configuracion import interfaz as ui
from interfaz.textos import texto_carga, valor_carga
from interfaz.vista3d.dibujo import media_hacia, seccion_dibujable
from modelo.analisis import cargas_de_peso_propio, geometria
from modelo.estructura import CargaBarra, CargaNodal

GLOBALES = {"X": 0, "Y": 1, "Z": 2}
LOCALES = {"x": 0, "y": 1, "z": 2}
PARALELA = 0.999                       # |coseno| entre la carga y la barra a partir del cual es paralela
DISTRIBUIDAS = ("uniforme", "trapezoidal")
LADOS_CONO = 12                        # lados del cono de cada cabeza
RADIO_CABEZA = 0.32                    # radio de la base de la cabeza / su largo
ALTO_AREA = 0.6                        # la flecha de la carga de área mayor mide esto × el largo de referencia
FRACCION_ENCADENADA = 0.8              # a lo largo de la barra, cada flecha mide a lo más esto × el largo de referencia
SEPARACION_LADO = 0.15                 # a lo largo de la barra, cuánto se aparta la etiqueta de la cara (× largo)
OPACIDAD_AREA = 0.45                   # el prisma de una carga de área: esta fracción de la opacidad de las flechas


# ---------------------------------------------------------------- Geometría de las flechas
def _unitarios(v):
    v = np.asarray(v, dtype=float).reshape(-1, 3)
    return v / np.linalg.norm(v, axis=1)[:, None]


def malla_flechas(puntas, direcciones, largos, cabeza):
    """Flechas con la punta en `puntas` (n × 3), que apuntan en `direcciones` (n × 3) y miden `largos` (n),
    todas en una malla: la cabeza es un cono de largo `cabeza` (el mismo en todas) y el cuerpo, una línea de
    la cola a la base del cono. Una flecha más corta que la cabeza es solo un cono de su largo. None si no hay
    flechas. Se arma con numpy de una vez (mucho más rápido que una pv.Arrow por flecha)."""
    puntas = np.asarray(puntas, dtype=float).reshape(-1, 3)
    if not len(puntas):
        return None
    u = _unitarios(direcciones)
    largos = np.asarray(largos, dtype=float).reshape(-1)
    h = np.minimum(largos, cabeza)                        # largo del cono de cada flecha
    r = RADIO_CABEZA * h
    # Dos ejes perpendiculares a cada flecha, para el círculo de la base del cono
    referencia = np.where(np.abs(u[:, :1]) < 0.9, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
    e1 = _unitarios(np.cross(u, referencia))
    e2 = np.cross(u, e1)
    angulos = 2 * np.pi * np.arange(LADOS_CONO) / LADOS_CONO
    centro = puntas - u * h[:, None]                      # centro de la base del cono
    anillo = centro[:, None, :] + r[:, None, None] * (np.cos(angulos)[None, :, None] * e1[:, None, :]
                                                      + np.sin(angulos)[None, :, None] * e2[:, None, :])
    por_flecha = LADOS_CONO + 2                           # la punta, el anillo de la base y su centro
    puntos = np.concatenate([puntas[:, None, :], anillo, centro[:, None, :]], axis=1).reshape(-1, 3)
    k = np.arange(LADOS_CONO)
    siguiente = (k + 1) % LADOS_CONO
    lados = np.stack([np.zeros_like(k), 1 + k, 1 + siguiente], axis=1)               # punta, anillo k, k + 1
    tapa = np.stack([np.full_like(k, LADOS_CONO + 1), 1 + siguiente, 1 + k], axis=1)  # la base, cerrada
    inicio = (np.arange(len(puntas)) * por_flecha)[:, None, None]
    triangulos = (np.concatenate([lados, tapa])[None, :, :] + inicio).reshape(-1, 3)
    caras = np.column_stack([np.full(len(triangulos), 3), triangulos]).ravel()
    largas = largos > h * (1 + 1e-9)                      # las que tienen cuerpo
    if not largas.any():
        return pv.PolyData(puntos, faces=caras)
    m = int(largas.sum())
    n0 = len(puntos)
    colas = puntas[largas] - u[largas] * largos[largas, None]
    puntos = np.vstack([puntos, colas, centro[largas]])
    lineas = np.column_stack([np.full(m, 2), n0 + np.arange(m), n0 + m + np.arange(m)]).ravel()
    return pv.PolyData(puntos, faces=caras, lines=lineas)


RADIO_CUERPO = 0.35                    # radio del cilindro de una flecha sólida / radio de la base de su cabeza
ANCHO_PLANA = 0.38                     # media base del triángulo de una flecha plana / su largo


def malla_flechas_solidas(puntas, direcciones, largos, cabeza):
    """Flechas 3D sólidas: la cabeza, un cono como en malla_flechas, y el cuerpo, un cilindro cerrado (se ven
    con luz, como las de ETABS). None si no hay flechas."""
    conos = malla_flechas(puntas, direcciones, np.minimum(np.asarray(largos, dtype=float), cabeza), cabeza)
    puntas = np.asarray(puntas, dtype=float).reshape(-1, 3)
    if conos is None:
        return None
    u = _unitarios(direcciones)
    largos = np.asarray(largos, dtype=float).reshape(-1)
    largas = largos > cabeza * (1 + 1e-9)
    if not largas.any():
        return conos
    u, puntas, largos = u[largas], puntas[largas], largos[largas]
    r = RADIO_CUERPO * RADIO_CABEZA * cabeza
    referencia = np.where(np.abs(u[:, :1]) < 0.9, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
    e1 = _unitarios(np.cross(u, referencia))
    e2 = np.cross(u, e1)
    angulos = 2 * np.pi * np.arange(LADOS_CONO) / LADOS_CONO
    circulo = np.cos(angulos)[None, :, None] * e1[:, None, :] + np.sin(angulos)[None, :, None] * e2[:, None, :]
    arriba = (puntas - u * cabeza)[:, None, :] + r * circulo              # el borde que toca la cabeza
    abajo = (puntas - u * largos[:, None])[:, None, :] + r * circulo      # la cola
    centro = (puntas - u * largos[:, None])[:, None, :]
    por = 2 * LADOS_CONO + 1
    puntos = np.concatenate([arriba, abajo, centro], axis=1).reshape(-1, 3)
    k = np.arange(LADOS_CONO)
    s = (k + 1) % LADOS_CONO
    lados = np.concatenate([np.stack([k, s, LADOS_CONO + s], 1), np.stack([k, LADOS_CONO + s, LADOS_CONO + k], 1)])
    tapa = np.stack([np.full_like(k, 2 * LADOS_CONO), LADOS_CONO + s, LADOS_CONO + k], 1)
    inicio = (np.arange(len(puntas)) * por)[:, None, None]
    tri = (np.concatenate([lados, tapa])[None] + inicio).reshape(-1, 3)
    cuerpos = pv.PolyData(puntos, faces=np.column_stack([np.full(len(tri), 3), tri]).ravel())
    return conos.merge(cuerpos)


def malla_flechas_planas(puntas, direcciones, largos, cabeza, laterales):
    """Flechas planas (2D): la cabeza es un triángulo en el plano de la flecha y de su `lateral` (n × 3, la
    dirección de la barra), y el cuerpo, una línea. Así se dibuja una carga distribuida, como en ETABS."""
    puntas = np.asarray(puntas, dtype=float).reshape(-1, 3)
    if not len(puntas):
        return None
    u = _unitarios(direcciones)
    largos = np.asarray(largos, dtype=float).reshape(-1)
    lat = np.asarray(laterales, dtype=float).reshape(-1, 3)
    lat = lat - (lat * u).sum(axis=1)[:, None] * u                        # en el plano, perpendicular a u
    normas = np.linalg.norm(lat, axis=1)
    lat = np.where(normas[:, None] > 1e-12, lat / np.maximum(normas, 1e-12)[:, None], _unitarios(
        np.cross(u, np.where(np.abs(u[:, :1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]]))))
    h = np.minimum(largos, cabeza)
    base = puntas - u * h[:, None]
    puntos = np.concatenate([puntas[:, None], (base + ANCHO_PLANA * h[:, None] * lat)[:, None],
                             (base - ANCHO_PLANA * h[:, None] * lat)[:, None]], axis=1).reshape(-1, 3)
    n = len(puntas)
    caras = np.column_stack([np.full(n, 3), 3 * np.arange(n), 3 * np.arange(n) + 1, 3 * np.arange(n) + 2]).ravel()
    largas = largos > h * (1 + 1e-9)
    if not largas.any():
        return pv.PolyData(puntos, faces=caras)
    m = int(largas.sum())
    n0 = len(puntos)
    colas = puntas[largas] - u[largas] * largos[largas, None]
    puntos = np.vstack([puntos, colas, base[largas]])
    lineas = np.column_stack([np.full(m, 2), n0 + np.arange(m), n0 + m + np.arange(m)]).ravel()
    return pv.PolyData(puntos, faces=caras, lines=lineas)


def flecha(punta, u, largo, cabeza=None):
    """Flecha 3D sólida de largo `largo` que termina en `punta`, en la dirección u. La cabeza mide `cabeza`
    (por defecto, ui.CABEZA_FLECHA × largo)."""
    return malla_flechas_solidas([punta], [u], [largo], ui.CABEZA_FLECHA * largo if cabeza is None else cabeza)


def flecha_doble(origen, u, largo):
    """Flecha doble sólida (momento, regla de la mano derecha) que sale de `origen` en la dirección u."""
    u = np.asarray(u, dtype=float) / np.linalg.norm(u)
    cabeza = ui.CABEZA_FLECHA * largo
    punta = np.asarray(origen, dtype=float) + u * largo
    return malla_flechas_solidas([punta, punta - u * cabeza * 0.85], [u, u], [largo, cabeza], cabeza)


def flechas_en_nodo(piezas, p, fuerzas, largo, separacion=0.0, minimo_fuerza=0.0, minimo_momento=0.0):
    """Agrega a `piezas` la flecha de la fuerza resultante de [Fx, Fy, Fz, Mx, My, Mz] y la flecha
    doble del momento resultante, en el punto p. Lo que no pase de su mínimo no se dibuja.

    separacion: a qué distancia de p termina la flecha de la fuerza y empieza la del momento
    (0 = en el punto). Es un número o una función del lado (vector unitario): lo que hay del nodo a la
    cara del concreto de ese lado.
    Devuelve dónde va la etiqueta (junto a la fuerza; si no hay, junto al momento) o None."""
    fuerza, momento = np.asarray(fuerzas[:3], dtype=float), np.asarray(fuerzas[3:], dtype=float)
    nf, nm = np.linalg.norm(fuerza), np.linalg.norm(momento)

    def hasta(lado):
        return separacion(lado) if callable(separacion) else separacion

    lugar = None
    if nf > minimo_fuerza:
        u = fuerza / nf
        punta = p - u * hasta(-u)                         # llega a la cara del lado de donde viene
        piezas.append(flecha(punta, u, largo))
        lugar = punta - u * largo * 1.05
    if nm > minimo_momento:
        u = momento / nm
        origen = p + u * hasta(u) if callable(separacion) else p
        piezas.append(flecha_doble(origen, u, largo))
        if lugar is None:
            lugar = origen + u * largo * 1.05
    return lugar


# ---------------------------------------------------------------- Dónde van (sin dibujar: se puede probar)
def posiciones(a, b, separacion):
    """Dónde van las flechas de una carga repartida de a a b: la primera en a, la última en b y las demás
    parejas entre ellas, lo más cerca de `separacion` que se pueda (n ≥ 1 tramos iguales). Así se ven el
    inicio y el final de la carga, y la cantidad de flechas depende del largo."""
    a, b = float(a), float(b)
    if b - a <= 1e-12:
        return np.array([a])
    n = max(1, int(round((b - a) / max(float(separacion), 1e-12))))
    return np.linspace(a, b, n + 1)


def tramos_por_signo(a, b, w1, w2):
    """[(xa, xb, wa, wb)]: la carga lineal de w1 en a a w2 en b, partida en el cero si cambia de signo."""
    if w1 * w2 < 0:
        x0 = a + (b - a) * w1 / (w1 - w2)
        return [(a, x0, w1, 0.0), (x0, b, 0.0, w2)]
    return [(a, b, w1, w2)]


def flechas_lineal(a, b, w1, w2, separacion):
    """Las flechas de una carga lineal de w1 en a a w2 en b, en la coordenada x de la barra: [(x, w)] de
    cada flecha (sin las de valor cero: en el cero no hay flecha) y los tramos de un mismo signo
    (tramos_por_signo), cada uno con su línea de colas."""
    xs = posiciones(a, b, separacion)
    ws = w1 + (w2 - w1) * (xs - a) / (b - a) if b - a > 1e-12 else np.array([w1])
    pico = max(abs(w1), abs(w2))
    return [(float(x), float(w)) for x, w in zip(xs, ws) if abs(w) > 1e-9 * pico], tramos_por_signo(a, b, w1, w2)


def flechas_area(esquinas, q, separacion, largo, normal=None):
    """La rejilla de flechas de una carga de área q sobre el cuadrilátero `esquinas` (4 puntos en orden):
    con sus cuatro esquinas y sus bordes, en nu × nv tramos parejos, lo más cerca de `separacion` que se
    pueda. `normal` es el lado de afuera (por defecto, el de arriba: +Z en una losa). q > 0 empuja la cara:
    las flechas llegan a ella desde afuera; q < 0 tira de ella (la succión en una pared, una losa que sube):
    salen de la cara hacia afuera. Todas miden `largo`.
    Devuelve (puntas, dirección, lejanos, normal): lejanos son los extremos de afuera de las flechas de las
    cuatro esquinas, para el contorno."""
    p = [np.asarray(e, dtype=float) for e in esquinas]
    if normal is None:
        normal = np.cross(p[1] - p[0], p[3] - p[0])
        if normal[2] < 0:
            normal = -normal
    n = np.asarray(normal, dtype=float) / np.linalg.norm(normal)
    nu = max(1, int(round(np.linalg.norm(p[1] - p[0]) / separacion)))
    nv = max(1, int(round(np.linalg.norm(p[3] - p[0]) / separacion)))
    s, t = (m.ravel()[:, None] for m in np.meshgrid(np.linspace(0, 1, nu + 1), np.linspace(0, 1, nv + 1),
                                                     indexing="ij"))
    sobre = (1 - s) * (1 - t) * p[0] + s * (1 - t) * p[1] + s * t * p[2] + (1 - s) * t * p[3]
    if q >= 0:
        puntas, direccion = sobre, -n                     # llegan a la cara desde afuera
    else:
        puntas, direccion = sobre + n * largo, n          # salen de la cara hacia afuera
    return puntas, direccion, [e + n * largo for e in p], n


# ---------------------------------------------------------------- Dibujo
def _eje_carga(modelo, c):
    """El eje de la carga de barra como vector unitario global, sin el signo del valor."""
    v = np.zeros(3)
    if c.direccion in GLOBALES:
        v[GLOBALES[c.direccion]] = 1.0
        return v
    r, _t, _l = geometria(modelo, c.barra)
    return np.array(r[LOCALES[c.direccion]], dtype=float)


def _cara(modelo, eid, lado, seccion_real):
    """Lo que hay del eje de la barra a la cara de su sección del lado `lado` (vector unitario), en m: ahí
    llega la punta de una flecha que viene de ese lado. 0 si las barras se dibujan como líneas o la barra no
    tiene una sección que se dibuje (rectangular o T). En una T no es lo mismo arriba que abajo: el centroide
    no está a media altura."""
    c = seccion_dibujable(modelo, modelo.elementos[eid]) if seccion_real else None
    if c is None:
        return 0.0
    r, _t, _l = geometria(modelo, eid)
    return float(media_hacia(c, r, -np.asarray(lado, dtype=float)))   # media_hacia(u): la cara del lado de −u


def _extremos(c, largo):
    """(a, b, w1, w2) de una carga distribuida: la uniforme, en toda la barra; la trapezoidal, en su tramo."""
    if c.tipo == "trapezoidal":
        return float(c.a), float(min(c.b, largo)), float(c.valor), float(c.valor2)
    return 0.0, float(largo), float(c.valor), float(c.valor)


class _Piezas:
    """Lo que se junta en las mallas: flechas (como datos, para armarlas de una vez y sin repetir), las
    flechas ya armadas (nodos, puntuales y momentos), las líneas de las colas y las etiquetas."""

    def __init__(self, largo):
        self.largo = largo                               # el largo de referencia
        self._tol = 1e-6 * largo
        self.puntas, self.direcciones, self.largos = [], [], []
        self.planas = ([], [], [], [])                   # puntas, direcciones, largos y laterales de las planas
        self._vistas = set()
        self.mallas = []                                 # flechas sólidas (nodos, puntuales, momentos)
        self.capa = []                                   # sólidas de la capa de encima (a lo largo de columnas)
        self.prismas = []                                # cargas de área
        self.segmentos = []
        self.etiquetas, self.lugares = [], []

    def flecha(self, punta, u, largo, plana=None):
        """Una flecha (punta, dirección, largo); con `plana` (la dirección de la barra), plana en ese plano. Si
        ya hay una igual en el mismo lugar, no se repite."""
        if largo <= self._tol:
            return
        punta, u = np.asarray(punta, dtype=float), np.asarray(u, dtype=float)
        clave = (tuple(np.round(punta / self._tol).astype(np.int64)), tuple(np.round(u * 1e4).astype(np.int64)),
                 int(round(largo / self._tol)))
        if clave in self._vistas:
            return
        self._vistas.add(clave)
        if plana is not None:
            for lista, valor in zip(self.planas, (punta, u, float(largo), np.asarray(plana, dtype=float))):
                lista.append(valor)
            return
        self.puntas.append(punta)
        self.direcciones.append(u)
        self.largos.append(float(largo))

    def linea(self, *puntos):
        """Una polilínea (la línea de las colas o un contorno)."""
        for a, b in zip(puntos[:-1], puntos[1:]):
            self.segmentos.append((np.asarray(a, dtype=float), np.asarray(b, dtype=float)))

    def etiqueta(self, texto, lugar):
        if lugar is not None:
            self.etiquetas.append(texto)
            self.lugares.append(lugar)

    @staticmethod
    def _unir(partes):
        partes = [m for m in partes if m is not None]
        if not partes:
            return None
        return partes[0].merge(partes[1:]) if len(partes) > 1 else partes[0]

    def malla(self):
        """Las flechas de línea y las planas en una malla (sin luz), o None."""
        cabeza = ui.CABEZA_FLECHA * self.largo
        partes = []
        if self.puntas:
            partes.append(malla_flechas(self.puntas, self.direcciones, self.largos, cabeza))
        if self.planas[0]:
            partes.append(malla_flechas_planas(*self.planas[:3], cabeza, self.planas[3]))
        return self._unir(partes)

    def solidas(self):
        """Las flechas sólidas (con luz), o None."""
        return self._unir(self.mallas)

    def de_capa(self):
        """Las sólidas de la capa de encima, o None."""
        return self._unir(self.capa)

    def areas(self):
        """Los prismas de las cargas de área, o None."""
        return self._unir(self.prismas)

    def lineas(self):
        """Las líneas de las colas y los contornos en una malla (o None)."""
        if not self.segmentos:
            return None
        puntos = np.array([p for s in self.segmentos for p in s], dtype=float)
        n = len(self.segmentos)
        celdas = np.column_stack([np.full(n, 2), np.arange(0, 2 * n, 2), np.arange(1, 2 * n, 2)]).ravel()
        return pv.PolyData(puntos, lines=celdas)


def _transversal(p, modelo, c, pi, eje, d, largo_barra, w_mayor, seccion_real):
    """Las flechas de una carga distribuida transversal a la barra (d: el eje de la carga) y la línea de sus
    colas. Devuelve dónde va su etiqueta, o None."""
    a, b, w1, w2 = _extremos(c, largo_barra)
    pico = max(abs(w1), abs(w2))
    if pico <= 0 or b - a <= 1e-9:
        return None
    k = p.largo / w_mayor if w_mayor > 0 else 0.0      # m de flecha por unidad de carga
    if pico * k < ui.MINIMO_FLECHA * p.largo:          # una carga pequeña: todas sus flechas crecen igual
        k = ui.MINIMO_FLECHA * p.largo / pico
    caras = {}

    def base(x, lado):
        """El punto de la cara del lado `lado` (+1: hacia +d; −1: hacia −d) en x."""
        if lado not in caras:
            caras[lado] = lado * d * _cara(modelo, c.barra, lado * d, seccion_real)
        return pi + eje * x + caras[lado]

    flechas, tramos = flechas_lineal(a, b, w1, w2, ui.SEPARACION_CARGA * p.largo)
    for x, w in flechas:
        lado = -np.sign(w)                              # del lado de donde viene la carga
        p.flecha(base(x, lado), np.sign(w) * d, abs(w) * k, plana=eje)
    lugar, mas_alto = None, -1.0
    for xa, xb, wa, wb in tramos:
        lado = -1.0 if wa + wb > 0 else 1.0
        cola_a = base(xa, lado) + lado * d * abs(wa) * k
        cola_b = base(xb, lado) + lado * d * abs(wb) * k
        p.linea(cola_a, cola_b)
        alto = max(abs(wa), abs(wb)) * k
        if alto > mas_alto:
            mas_alto, lugar = alto, (cola_a + cola_b) / 2 + lado * d * p.largo * 0.15
    return lugar


def _a_lo_largo(p, modelo, c, pi, eje, d, largo_barra, seccion_real):
    """Una distribuida paralela a la barra (el peso propio de una columna): flechas sólidas encadenadas, punta
    con cola, de a hasta b, **sobre el eje** de la barra (decisión del usuario, diciembre de 2026): van a la
    capa de encima (se ven a través del concreto). Devuelve dónde va su etiqueta, al costado."""
    a, b, w1, w2 = _extremos(c, largo_barra)
    if b - a <= 1e-9:
        return None
    u = (-1.0 if (w1 + w2) < 0 else 1.0) * d           # sentido de la carga
    n = max(1, int(round((b - a) / (FRACCION_ENCADENADA * p.largo))))
    xs = np.linspace(a, b, n + 1)
    hacia_j = float(u @ eje) > 0                       # la carga apunta hacia el nodo j
    cabeza = ui.CABEZA_FLECHA * p.largo
    puntas = [pi + eje * (x1 if hacia_j else x0) for x0, x1 in zip(xs[:-1], xs[1:])]
    p.capa.append(malla_flechas_solidas(puntas, [u] * len(puntas), np.diff(xs), cabeza))
    lado = np.asarray(geometria(modelo, c.barra)[0][2], dtype=float)
    corrido = lado * (_cara(modelo, c.barra, lado, seccion_real) + SEPARACION_LADO * p.largo)
    return pi + eje * (a + b) / 2 + corrido + lado * p.largo * 0.2


def prisma_area(esquinas, alto, normal=None):
    """El prisma de una carga de área: la cara del paño (4 esquinas) y la misma corrida `alto` hacia afuera
    (normal; por defecto, el lado de arriba). Devuelve (malla, esquinas de afuera, normal)."""
    p = [np.asarray(e, dtype=float) for e in esquinas]
    if normal is None:
        normal = np.cross(p[1] - p[0], p[3] - p[0])
        if normal[2] < 0:
            normal = -normal
    n = np.asarray(normal, dtype=float) / np.linalg.norm(normal)
    afuera = [e + n * alto for e in p]
    puntos = np.array(p + afuera)
    caras = [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    return pv.PolyData(puntos, np.hstack([[4] + c for c in caras])), afuera, n


def _areas(p, areas):
    """Las cargas de área (decisión del usuario, diciembre de 2026): en cada paño, un prisma translúcido sobre
    su cara, de alto proporcional a |q| (la mayor mide ALTO_AREA × el largo de referencia), con sus aristas y el
    valor (negativo, la succión). areas: [(esquinas, q)] con las 4 esquinas de la cara del paño (de cara a cara
    de sus vigas) y q en kN/m², positiva hacia la cara (en una losa, hacia abajo)."""
    q_mayor = max((abs(q) for _e, q in areas), default=0.0)
    if q_mayor <= 0:
        return
    for esquinas, q in areas:
        if abs(q) <= 1e-12:
            continue
        alto = ALTO_AREA * p.largo * max(ui.MINIMO_FLECHA, abs(q) / q_mayor)
        malla, afuera, n = prisma_area(esquinas, alto)
        p.prismas.append(malla)
        base = [np.asarray(e, dtype=float) for e in esquinas]
        p.linea(*afuera, afuera[0])
        for a, b in zip(base, afuera):
            p.linea(a, b)
        p.etiqueta(formato.cantidad(q, "carga_area"), sum(afuera) / 4 + n * p.largo * 0.12)


def dibujar_cargas(vista, modelo, caso, tamano, con_etiquetas=True, seccion_real=False, extra=None, areas=None,
                   con_barras=True, filtro=None, capa=None):
    """Dibuja las cargas del caso. seccion_real: las barras se ven con su sección (las flechas llegan a la
    cara).
    con_barras: las cargas en nodos y barras (las puestas a mano y el peso propio de las barras);
    extra: otras cargas de barra del caso (la de las losas sobre sus vigas, modelo/analisis.cargas_de_losas);
    areas: [(esquinas, q)] las cargas de área de los paños de las losas (None o vacío: ninguna);
    filtro: en una planta o una elevación, solo las de sus nodos y sus barras (planos.Filtro);
    capa: el vtkRenderer de la capa de encima (VistaModelo.capa), donde van las de a lo largo de las columnas
    (sin capa, van con las demás).
    Devuelve {"cargas": flechas de línea y planas, "cargas_solidas", "cargas_area" (prismas), "cargas_capa",
    "cargas_lineas": colas y aristas, "valores_cargas": etiquetas} (las que haya)."""
    actores = {}
    largo = ui.TAMANO_CARGA * tamano
    cargas = []
    if con_barras:
        cargas = [c for c in modelo.cargas.values() if c.caso == caso]
        cargas += list(cargas_de_peso_propio(modelo, caso).values())
    cargas += list(extra or [])
    if filtro is not None:
        cargas = [c for c in cargas if (c.nodo in filtro.nodos if isinstance(c, CargaNodal)
                                        else c.barra in filtro.barras)]

    # La mayor distribuida transversal (sus flechas miden el largo de referencia; las demás, en proporción)
    w_mayor = 0.0
    for c in cargas:
        if isinstance(c, CargaBarra) and c.tipo in DISTRIBUIDAS:
            el = modelo.elementos[c.barra]
            pi, pj = (np.asarray(modelo.nodos[n].coords, dtype=float) for n in (el.ni, el.nj))
            eje = (pj - pi) / np.linalg.norm(pj - pi)
            if abs(_eje_carga(modelo, c) @ eje) < PARALELA:
                w_mayor = max(w_mayor, max(abs(x) for x in _extremos(c, np.linalg.norm(pj - pi))[2:]))

    p = _Piezas(largo)
    for c in cargas:
        if isinstance(c, CargaNodal):
            q = np.asarray(modelo.nodos[c.nodo].coords, dtype=float)
            barras = modelo.elementos_conectados(c.nodo) if seccion_real else []

            def cara(lado, barras=barras):
                """Del nodo a la cara del concreto (la sección de sus barras) del lado `lado`."""
                return max((_cara(modelo, eid, lado, True) for eid in barras), default=0.0)

            p.etiqueta(texto_carga(c), flechas_en_nodo(p.mallas, q, c.fuerzas, largo, cara))
            continue
        if not isinstance(c, CargaBarra) or (c.valor == 0 and (c.tipo != "trapezoidal" or c.valor2 == 0)):
            continue
        el = modelo.elementos[c.barra]
        pi = np.asarray(modelo.nodos[el.ni].coords, dtype=float)
        pj = np.asarray(modelo.nodos[el.nj].coords, dtype=float)
        largo_barra = float(np.linalg.norm(pj - pi))
        eje = (pj - pi) / largo_barra
        d = _eje_carga(modelo, c)
        if c.tipo in DISTRIBUIDAS:
            if abs(d @ eje) < PARALELA:
                lugar = _transversal(p, modelo, c, pi, eje, d, largo_barra, w_mayor, seccion_real)
            else:
                lugar = _a_lo_largo(p, modelo, c, pi, eje, d, largo_barra, seccion_real)
            p.etiqueta(valor_carga(c, hasta="a"), lugar)
            continue
        u = d * np.sign(c.valor)
        if c.tipo == "puntual":
            punta = pi + eje * c.a - u * _cara(modelo, c.barra, -u, seccion_real)
            p.mallas.append(flecha(punta, u, largo))
            p.etiqueta(texto_carga(c), punta - u * largo * 1.05)
        else:
            origen = pi + eje * c.a + u * _cara(modelo, c.barra, u, seccion_real)
            p.mallas.append(flecha_doble(origen, u, largo))
            p.etiqueta(texto_carga(c), origen + u * largo * 1.05)
    if areas:
        _areas(p, areas)

    comunes = dict(color=colores.CARGA, opacity=ui.OPACIDAD_FLECHA_CARGA, line_width=ui.GROSOR_FLECHA,
                   lighting=False, pickable=False, reset_camera=False, render=False)
    malla = p.malla()
    if malla is not None:
        actores["cargas"] = vista.add_mesh(malla, name="cargas", **comunes)
    solidas = p.solidas()
    if solidas is not None:
        actores["cargas_solidas"] = vista.add_mesh(solidas, name="cargas_solidas", **{**comunes, "lighting": True})
    prismas = p.areas()
    if prismas is not None:
        actores["cargas_area"] = vista.add_mesh(prismas, name="cargas_area",
                                                **{**comunes, "opacity": OPACIDAD_AREA * ui.OPACIDAD_FLECHA_CARGA})
    lineas = p.lineas()
    if lineas is not None:
        actores["cargas_lineas"] = vista.add_mesh(lineas, name="cargas_lineas", **comunes)
    de_capa = p.de_capa()
    if de_capa is not None:
        if capa is None:
            actores["cargas_capa"] = vista.add_mesh(de_capa, name="cargas_capa", **{**comunes, "lighting": True})
        else:                                           # encima del concreto: en la capa de arriba
            from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper
            mapper = vtkPolyDataMapper()
            mapper.SetInputData(de_capa)
            mapper.ScalarVisibilityOff()
            actor = vtkActor()
            actor.SetMapper(mapper)
            prop = actor.GetProperty()
            prop.SetColor([c / 255 for c in colores.rgb(colores.CARGA)])
            prop.SetOpacity(ui.OPACIDAD_FLECHA_CARGA)
            actor.SetPickable(False)
            capa.AddActor(actor)
            actores["cargas_capa"] = actor
    for actor in actores.values():
        actor.SetUseBounds(False)
    if con_etiquetas and p.etiquetas:
        actores["valores_cargas"] = vista.add_point_labels(
            np.array(p.lugares), p.etiquetas, font_size=ui.TAMANO_LETRA - 3, text_color=colores.CARGA, shape=None,
            show_points=False, always_visible=True, name="valores_cargas", reset_camera=False)
    return actores
