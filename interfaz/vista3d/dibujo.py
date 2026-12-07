"""Dibujo del modelo en la vista 3D: barras, nodos, apoyos, números de nodo, rejilla y previsualización.

Apoyos: el apoyo fijo es un cono con la punta en el nodo; el empotrado, una placa bajo el nodo.
Su tamaño es una fracción del modelo (ui.TAMANO_APOYO), porque son objetos 3D, no píxeles.

Sección real: una barra con sección rectangular se puede dibujar como una caja de b × h a lo largo
de su eje. Sus esquinas son los nodos ± b/2 en el eje local y y ± h/2 en el local z (las filas de
calculo.rigidez.barra.rotacion son los ejes locales escritos en globales). Las barras sin sección siguen
como línea.

Nudos: donde se encuentran dos o más barras con sección, sus cajas (que van de nodo a nodo) dejarían
un hueco o se encimarían. Por eso en cada nudo va un bloque de concreto y las barras se recortan en
sus caras (nudos). El bloque usa los ejes de la columna que llega al nudo (o, si no hay, los de la
barra de mayor sección) y, en cada uno de esos tres ejes, mide lo que la mayor de las secciones de
las barras que NO van a lo largo de ese eje: en un nudo viga–columna queda la sección de la columna
por el peralte de la viga, ensanchado si la viga es más ancha. Es parte del nodo: se pinta y se
selecciona con él. Es solo dibujo: el análisis sigue de nodo a nodo (sin brazos rígidos).

Transparencia y acero: con la sección real se dibuja también el acero longitudinal de las barras con
refuerzo, columnas y vigas: un tubo por barra de refuerzo, con su diámetro real, de nodo a nodo
(un poco más corto: así no asoma en la cara de un extremo libre), en las posiciones del arreglo
Nx × Ny de la sección. Con el concreto opaco no se ve; al hacerlo transparente (deslizador, sin
volver a dibujar) va apareciendo. La vista usa depth peeling: sin él, VTK no ordena lo translúcido
y el acero aparecía de golpe con 1 % de transparencia. Es un dibujo esquemático: sin estribos,
traslapes ni ganchos, y en los nudos las barras de unas y otras se cruzan sin anclarse. En una viga
es el arreglo de su sección (Nx arriba y abajo), no un armado diseñado: ese llega con el diseño de
vigas.

Ejes locales: los x, y, z de la barra seleccionada, como tres flechas con los colores de los ejes
globales de la esquina (dibujar_ejes_locales). Los diagramas N, V, M y T están en esos ejes.

Colores por elemento: cada barra, nodo y apoyo tiene su color guardado en su malla (un arreglo
RGB). Para marcar lo seleccionado (gris oscuro) o lo relacionado y lo que está bajo el mouse (un
gris intermedio) solo se cambia ese color: no se dibuja nada encima. Así el tamaño es el mismo y no hay parpadeo (dos objetos en el mismo lugar se
"pelean" por verse cuando la tarjeta de video decide cuál está adelante).
Nada de esto mueve la cámara (reset_camera=False): agregar un nodo no debe cambiar la vista.
"""
import math

import numpy as np
import pyvista as pv
from vtkmodules.vtkFiltersCore import vtkAppendPolyData
from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper
from calculo.rigidez.barra import angulos, rotacion
from calculo.rigidez.ensamble import indices_nodos
from configuracion import colores
from configuracion import interfaz as ui
from modelo.apoyos import simbolo_de
from modelo.concreto import centroide, contorno
from modelo.interaccion import diametro_barra, posiciones_barras

PARALELA = 0.999                   # |coseno| desde el cual una barra va "a lo largo" de un eje del nudo
RECORTE_MAXIMO = 0.45              # el nudo no le quita a una barra más que esta fracción de su largo
POSICION_EJES_LOCALES = 0.15       # dónde van los ejes locales: fracción del largo, desde el nodo i
PRIMER_ESTRIBO = 0.05                 # m de la cara del apoyo al primer estribo (práctica usual: 5 cm)
RECORTE_ACERO = 0.005              # m que se acorta cada tubo de acero en sus extremos (no asoma en la cara)
FRACCION_LIBERACION = 0.06         # dónde va la bolita de una liberación: fracción del largo desde el extremo


class ModeloDibujado:
    """Lo dibujado de un modelo: actores, mallas y de qué ID es cada barra, nodo y apoyo."""

    def __init__(self):
        self.actores = {}          # "barras", "nodos", "apoyos", "etiquetas", "rejilla"
        self.mallas = {}           # "barras", "nodos", "apoyos"
        self.base = {}             # color sin resaltar de cada celda o punto de cada malla
        self.indice_barra = {}     # ID de barra -> celda en la malla "barras"
        self.indice_nodo = {}      # ID de nodo -> punto en la malla "nodos"
        self.indice_apoyo = {}     # ID de nodo -> celdas (inicio, fin) en la malla "apoyos"
        self.cajas_apoyo = {}      # ID de nodo -> caja 3D de su cono o placa (para seleccionarlo)
        self.indice_solido = {}    # ID de barra -> celdas (inicio, fin) en la malla "solidos"
        self.indice_nudo = {}      # ID de nodo -> celdas (inicio, fin) de su bloque en la malla "solidos"
        self.cajas_nudo = {}       # ID de nodo -> caja 3D de su bloque (un clic sobre él elige el nodo)
        self.indice_pano = {}      # ID de paño -> celdas (inicio, fin) en la malla "losas"
        self.panos_de_losa = {}    # ID de losa -> sus paños dibujados
        self.esquinas_pano = {}    # ID de paño -> las 4 esquinas de arriba (para elegirlo con un clic)

    def _lugares(self, item):
        """Dónde está pintado un ("nodo", id), ("apoyo", id) o ("barra", id): lista de (malla, índice).

        Un nodo es su punto y, con la sección real, el bloque de su nudo. Un apoyo es solo su cono o
        su placa: el apoyo de un nodo seleccionado se pinta aparte, como relacionado (lo decide la
        ventana)."""
        if item is None:
            return []
        tipo, ident = item
        if tipo == "apoyo":
            return [("apoyos", slice(*self.indice_apoyo[ident]))] if ident in self.indice_apoyo else []
        if tipo == "barra":
            lugares = []
            if ident in self.indice_barra:
                lugares.append(("barras", self.indice_barra[ident]))
            if ident in self.indice_solido:
                lugares.append(("solidos", slice(*self.indice_solido[ident])))
            return lugares
        if tipo == "nodo":
            lugares = []
            if ident in self.indice_nodo:
                lugares.append(("nodos", self.indice_nodo[ident]))
            if ident in self.indice_nudo:
                lugares.append(("solidos", slice(*self.indice_nudo[ident])))
            return lugares
        if tipo == "pano":
            return [("losas", slice(*self.indice_pano[ident]))] if ident in self.indice_pano else []
        if tipo == "losa":
            return [("losas", slice(*self.indice_pano[p])) for p in self.panos_de_losa.get(ident, [])]
        return []

    def colorear_barras(self, colores_de):
        """Cambia el color base de cada barra (su línea y su caja): {ID: "#rrggbb"}, el de su D/C con
        resultados. Lo relacionado y lo elegido siguen pintándose encima (pintar)."""
        for eid, color in colores_de.items():
            rgb = colores.rgb(color)
            if eid in self.indice_barra and "barras" in self.base:
                self.base["barras"][self.indice_barra[eid]] = rgb
            if eid in self.indice_solido and "solidos" in self.base:
                self.base["solidos"][slice(*self.indice_solido[eid])] = rgb

    def pintar(self, resaltado=None, seleccion=None, enlazados=(), marcados=()):
        """Colores vigentes, en este orden (el último gana): base gris; lo relacionado con la
        selección (los nodos y apoyos de una barra, el apoyo y las barras de un nodo) y lo que está
        bajo el mouse, en un gris intermedio (RESALTADO); y lo seleccionado (un item o una lista), en gris
        oscuro, también `marcados` (las barras de la sección o el material elegidos en el Explorador)."""
        seleccionados = seleccion if isinstance(seleccion, (list, tuple)) and (
            not seleccion or isinstance(seleccion[0], (list, tuple))) else [seleccion]
        nuevos = {nombre: base.copy() for nombre, base in self.base.items()}
        capas = [(item, colores.RESALTADO) for item in enlazados]
        capas += [(resaltado, colores.RESALTADO)] + [(item, colores.SELECCIONADO) for item in seleccionados]
        capas += [(item, colores.SELECCIONADO) for item in marcados]
        for item, color in capas:
            for malla, i in self._lugares(item):
                nuevos[malla][i] = colores.rgb(color)
        # Lo seleccionado, para el pulso (pulsar): solo cambia el color de sus celdas
        self._pintados = nuevos
        self._seleccionados = [lugar for item in seleccionados for lugar in self._lugares(item)]
        for nombre, malla in self.mallas.items():
            datos = malla.point_data if nombre == "nodos" else malla.cell_data
            datos["color"] = nuevos[nombre]

    def pulsar(self, rgb):
        """El latido de lo seleccionado: sus celdas toman el color rgb (lo demás queda como lo dejó pintar).
        False si no hay nada seleccionado dibujado."""
        lugares = getattr(self, "_seleccionados", None)
        if not lugares:
            return False
        cambiadas = set()
        for malla, i in lugares:
            if malla in self._pintados:
                self._pintados[malla][i] = rgb
                cambiadas.add(malla)
        for nombre in cambiadas:
            malla = self.mallas[nombre]
            datos = malla.point_data if nombre == "nodos" else malla.cell_data
            datos["color"] = self._pintados[nombre]
        return bool(cambiadas)


def _rgb(color, n):
    return np.tile(np.array(colores.rgb(color), dtype=np.uint8), (n, 1))


def _agregar(vista, nombre, malla, por_celda, linea=None, punto=None):
    """Actor que toma el color de cada celda o punto del arreglo "color" de ESTA malla.

    Se arma a mano (como el cubo de vistas) porque add_mesh de pyvista le pasa al actor una copia
    de la malla: cambiar los colores de la nuestra no cambiaría lo que se ve.
    """
    mapper = vtkPolyDataMapper()
    mapper.SetInputData(malla)
    if por_celda:
        mapper.SetScalarModeToUseCellFieldData()
    else:
        mapper.SetScalarModeToUsePointFieldData()
    mapper.SelectColorArray("color")
    mapper.SetColorModeToDirectScalars()
    actor = vtkActor()
    actor.SetMapper(mapper)
    prop = actor.GetProperty()
    if linea is not None:
        prop.SetLineWidth(linea)
    if punto is not None:
        prop.SetPointSize(punto)
        prop.SetRenderPointsAsSpheres(True)
    vista.add_actor(actor, name=nombre, reset_camera=False, pickable=False, render=False)
    return actor


def _forma_apoyo(punto, apoyo, tamano):
    """Cono (apoyo fijo) o placa (empotrado u otro) bajo el nodo, con el eje Z hacia arriba."""
    x, y, z = punto
    if simbolo_de(apoyo) == "fijo":
        alto = tamano
        return pv.Cone(center=(x, y, z - alto / 2), direction=(0, 0, 1), height=alto,
                       radius=0.55 * tamano, resolution=24)
    lado, grueso = 0.75 * tamano, 0.22 * tamano
    return pv.Box(bounds=(x - lado, x + lado, y - lado, y + lado, z - grueso, z))


def _caja(pi, pj, ey, ez):
    """Caja entre los puntos pi y pj. ey y ez son vectores: la media dimensión en cada lado."""
    esquinas = [p + sy * ey + sz * ez for p in (pi, pj) for sy, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    caras = [[0, 1, 2, 3], [4, 7, 6, 5], [0, 4, 5, 1], [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]]
    return pv.PolyData(np.array(esquinas), np.hstack([[4] + c for c in caras]))


def _ejes_barra(modelo, el):
    """(pi, pj, R, largo) de una barra: sus extremos y sus ejes locales (las filas de R)."""
    pi = np.asarray(modelo.nodos[el.ni].coords, dtype=float)
    pj = np.asarray(modelo.nodos[el.nj].coords, dtype=float)
    beta, gamma, largo = angulos(pi, pj)
    return pi, pj, rotacion(np.radians(el.alfa), beta, gamma), largo


def caja_barra(pi, pj, alfa_grados, b, h, recorte_i=0.0, recorte_j=0.0):
    """Caja de b × h entre los puntos pi y pj (b en el eje local y, h en el local z). Los recortes
    la acortan en cada extremo: es lo que ocupa el bloque del nudo."""
    pi, pj = np.asarray(pi, float), np.asarray(pj, float)
    beta, gamma, _ = angulos(pi, pj)
    r = rotacion(np.radians(alfa_grados), beta, gamma)
    return _caja(pi + r[0] * recorte_i, pj - r[0] * recorte_j, r[1] * b / 2, r[2] * h / 2)


def solido_barra(pi, pj, alfa_grados, c, recorte_i=0.0, recorte_j=0.0):
    """El concreto de una barra con su sección c, con el centroide sobre el eje de la barra.
    Rectángulo: la caja de caja_barra. T: dos cajas, el alma y el ala (hacia +z local), cada una
    convexa (así VTK no tiene que partir un polígono cóncavo)."""
    if c.forma != "T":
        return caja_barra(pi, pj, alfa_grados, c.b, c.h, recorte_i, recorte_j)
    pi, pj = np.asarray(pi, float), np.asarray(pj, float)
    beta, gamma, _ = angulos(pi, pj)
    r = rotacion(np.radians(alfa_grados), beta, gamma)
    a, b = pi + r[0] * recorte_i, pj - r[0] * recorte_j
    yb, alma = centroide(c), c.h - c.hf
    partes = []
    for ancho, alto, z in ((c.b, alma, alma / 2 - yb), (c.bf, c.hf, alma + c.hf / 2 - yb)):
        partes.append(_caja(a + r[2] * z, b + r[2] * z, r[1] * ancho / 2, r[2] * alto / 2))
    return _unir(partes)


def nudos(modelo, con_caja):
    """Bloque de concreto de cada nudo y lo que se recorta cada barra que llega a él.

    con_caja: {ID de barra: Concreto} de las barras que se dibujan con su sección. Devuelve
    (bloques, recortes):
    - bloques: {ID de nodo: (centro, ejes, medias)}. Una caja centrada en el nodo; `ejes` son los
      tres ejes del nudo (filas) y `medias`, su media dimensión en cada uno;
    - recortes: {(ID de barra, ID de nodo): distancia} que se acorta la caja de la barra en ese
      extremo, para terminar en la cara del bloque.

    Ejes del nudo: los locales de la columna que llega (si hay) o de la barra de mayor sección.
    Media dimensión en un eje `a`: la mayor, entre las barras que no van a lo largo de `a`, de lo
    que mide su sección en esa dirección, |a·y|·b/2 + |a·z|·h/2 (y, z: sus ejes locales). Ejemplo:
    columna de 40×40 y vigas de 30×50 en X y en Y → bloque de 40×40×50.
    Si alguna media da 0 (dos barras en línea, sin nada que las cruce) no hay bloque. Solo se
    recortan las barras que van a lo largo de un eje del nudo; una inclinada llega hasta el nodo."""
    datos = {eid: _ejes_barra(modelo, modelo.elementos[eid]) for eid in con_caja}
    llegan = {}                                        # ID de nodo -> barras con caja que llegan a él
    for eid in con_caja:
        el = modelo.elementos[eid]
        for nid in (el.ni, el.nj):
            llegan.setdefault(nid, []).append(eid)
    bloques, recortes = {}, {}
    for nid, barras in llegan.items():
        if len(barras) < 2:
            continue
        principal = max(barras, key=lambda e: (modelo.es_columna(e), con_caja[e].b * con_caja[e].h))
        ejes = datos[principal][2]
        medias = np.zeros(3)
        for k, a in enumerate(ejes):
            for eid in barras:
                r, c = datos[eid][2], con_caja[eid]
                if abs(a @ r[0]) < PARALELA:           # esta barra cruza el eje: su sección cuenta
                    medias[k] = max(medias[k], abs(a @ r[1]) * c.b / 2 + abs(a @ r[2]) * c.h / 2)
        if medias.min() <= 1e-9:
            continue
        bloques[nid] = (np.asarray(modelo.nodos[nid].coords, dtype=float), ejes, medias)
        for eid in barras:
            r, largo = datos[eid][2], datos[eid][3]
            for k, a in enumerate(ejes):
                if abs(a @ r[0]) >= PARALELA:
                    recortes[(eid, nid)] = min(medias[k], RECORTE_MAXIMO * largo)
    return bloques, recortes


def _unir(mallas):
    """Une mallas en una sola, conservando el orden de sus celdas (para saber cuál es cuál)."""
    union = vtkAppendPolyData()
    for m in mallas:
        union.AddInputData(m)
    union.Update()
    return pv.wrap(union.GetOutput())


def seccion_dibujable(modelo, el):
    """El Concreto de la sección de la barra si se puede dibujar como sólido (rectangular, viga o T), o None."""
    sec = modelo.secciones.get(el.seccion) if el.seccion is not None else None
    c = sec.concreto if sec is not None else None
    if c is None or c.b <= 0 or c.h <= 0:
        return None
    if c.forma in ("rectangular", "viga") or (c.forma == "T" and c.bf > 0 and 0 < c.hf < c.h):
        return c
    return None


def media_hacia(c, r, u):
    """Lo que hay del eje de la barra a la cara de su sección c, del lado de −u (m): hasta donde
    llega una flecha que apunta en u. r: ejes locales de la barra (filas). Sale del contorno, así que
    vale para el rectángulo y para la T (que no es simétrica en z)."""
    return max(-(u @ (r[1] * y + r[2] * z)) for y, z in contorno(c))


def acero_longitudinal(modelo, barras, cortes=None):
    """Malla con el acero longitudinal de las barras (columnas y vigas), o None si ninguna tiene
    refuerzo.

    barras: {ID de barra: Concreto} de las barras que se dibujan con su sección. Cada barra de
    refuerzo es un tubo de su diámetro real, de nodo a nodo, a (y − b/2) en el eje local y y
    (z − h/2) en el local z del centro, como las cajas de caja_barra. Es el arreglo Nx × Ny de la
    sección: en los nudos, el acero de unas barras y otras se cruza sin anclarse.
    cortes: {ID de barra: [(x0, x1)]}: en esas barras (T), las barras de arriba van solo en esos
    tramos (las de una vigueta, sobre sus apoyos); sin cortes, de nodo a nodo."""
    por_radio = {}                                   # radio -> (puntos, líneas): un filtro tube por diámetro
    for eid, c in barras.items():
        if c.forma == "viga":
            if c.nx < 1 or not 0 < c.recubrimiento < min(c.b, c.h) / 2:
                continue
        elif c.forma == "T":
            if c.nx < 1 or not 0 < c.d < min(c.b / 2, c.h - c.hf):
                continue
        elif c.nx < 2 or c.ny < 2 or not 0 < c.d < min(c.b, c.h) / 2:
            continue
        p0, _pj, r, largo = _ejes_barra(modelo, modelo.elementos[eid])
        corto = min(RECORTE_ACERO, 0.1 * largo)
        zc = centroide(c)                            # h/2, o el centroide de la T
        tramos_sup = (cortes or {}).get(eid)
        for y, z, numero in posiciones_barras(c, con_numero=True):     # la T: abajo y arriba
            puntos, lineas = por_radio.setdefault(diametro_barra(numero) / 2, ([], []))
            desplazado = r[1] * (y - c.b / 2) + r[2] * (z - zc)
            # Tramos a lo largo de la barra (x desde el nodo i), un poco más cortos en los extremos
            xs = [(0.0, largo)]
            if c.forma == "T" and tramos_sup is not None and z > c.h / 2:      # arriba, solo sobre los apoyos
                xs = list(tramos_sup)
            tramos = [(p0 + r[0] * max(x0, corto), p0 + r[0] * min(x1, largo - corto))
                      for x0, x1 in xs if min(x1, largo - corto) - max(x0, corto) > 1e-6]
            for a, b in tramos:
                n = len(puntos)
                puntos += [a + desplazado, b + desplazado]
                lineas += [2, n, n + 1]
    tubos = [pv.PolyData(np.array(puntos), lines=np.array(lineas)).tube(radius=radio, n_sides=10, capping=True)
             for radio, (puntos, lineas) in por_radio.items()]
    if not tubos:
        return None
    return tubos[0].merge(tubos[1:]) if len(tubos) > 1 else tubos[0]


def _posiciones_estribos(tramos, xi, xj):
    """x de los estribos (m desde el nodo i): el primero y el último a PRIMER_ESTRIBO de las caras y, en cada
    tramo (x0, x1, s) de zonas_viga, repartidos parejos a no más de su s (un estribo en cada borde entre
    zonas)."""
    if xj - xi - 2 * PRIMER_ESTRIBO <= 0:
        return [(xi + xj) / 2]
    a, b = xi + PRIMER_ESTRIBO, xj - PRIMER_ESTRIBO
    bordes = [a] + [min(max(x1, a), b) for _x0, x1, _s, _z in tramos[:-1]] + [b]
    xs = [a]
    for (x0, x1), (_x0, _x1, s, _z) in zip(zip(bordes, bordes[1:]), tramos):
        if x1 - x0 <= 1e-9 or s <= 0:
            continue
        n = int(math.ceil((x1 - x0) / s - 1e-9))
        xs += list(x0 + np.linspace(0, x1 - x0, n + 1)[1:])
    return xs


def estribos(modelo, barras):
    """Malla con los estribos de las barras que los tienen (vigas y viguetas T: estribo y separación s), o
    None. Cada estribo es un lazo cerrado en el eje de su barra, a rec + d_estribo/2 de las caras (el
    rectángulo de VistaSeccion), y en una viga lleva sus ganchos (ramas − 2) verticales sobre barras de
    abajo (modelo/concreto.ramas_viga). El primero va a PRIMER_ESTRIBO de la cara de cada apoyo
    (modelo/diseno_viga.caras: media columna) y los demás repartidos parejos entre esos dos, a no más de s;
    con los estribos en zonas (modelo/concreto.zonas_viga), cada zona repartida a no más de su s.
    Esquemático, como el acero longitudinal: sin los ganchos de 135° ni el armado de los nudos."""
    from modelo.concreto import ramas_viga, zonas_viga
    from modelo.diseno_viga import caras
    por_radio = {}
    for eid, c in barras.items():
        if c.forma not in ("viga", "T") or not c.estribo or not c.s_estribo or c.s_estribo <= 0:
            continue
        de = diametro_barra(c.estribo)
        lado = c.recubrimiento + de / 2
        if not 0 < lado < min(c.b, c.h) / 2:
            continue
        p0, _pj, r, _largo = _ejes_barra(modelo, modelo.elementos[eid])
        xi, xj = caras(modelo, eid)
        xs = _posiciones_estribos(zonas_viga(c, xi, xj), xi, xj)
        zc = centroide(c)
        esquinas = [(lado, lado), (c.b - lado, lado), (c.b - lado, c.h - lado), (lado, c.h - lado)]
        ganchos = ramas_viga(c)[1:-1] if c.forma == "viga" else []
        puntos, lineas = por_radio.setdefault(de / 2, ([], []))
        for x in xs:
            centro = p0 + r[0] * x

            def punto(y, z):
                return centro + r[1] * (y - c.b / 2) + r[2] * (z - zc)
            n = len(puntos)
            puntos += [punto(y, z) for y, z in esquinas]
            lineas += [5, n, n + 1, n + 2, n + 3, n]                # el lazo cerrado
            for y in ganchos:
                n = len(puntos)
                puntos += [punto(y, lado), punto(y, c.h - lado)]
                lineas += [2, n, n + 1]
    tubos = [pv.PolyData(np.array(puntos), lines=np.array(lineas)).tube(radius=radio, n_sides=6, capping=True)
             for radio, (puntos, lineas) in por_radio.items() if puntos]
    if not tubos:
        return None
    return tubos[0].merge(tubos[1:]) if len(tubos) > 1 else tubos[0]


def dibujar_modelo(vista, modelo, seccion_real=True, opacidad=1.0, losas=None, cortes=None, filtro=None):
    """Dibuja barras, nodos, apoyos y números de nodo. Devuelve un ModeloDibujado.

    Con seccion_real, las barras con sección rectangular se dibujan como cajas de b × h, con un
    bloque en cada nudo, y con la opacidad dada (1 = opaco), con el acero longitudinal adentro (se
    ve al bajar la opacidad: la ventana la cambia sin volver a dibujar).
    losas: {ID de losa: resumen} de las losas que se dibujan (None: ninguna; solo al editar).
    cortes: tramos del acero de arriba de las T (acero_longitudinal), en la vista de una vigueta.
    filtro: en una planta o una elevación, lo que se ve ahí (planos.Filtro): sus barras (y las columnas
    de contexto), sus nodos con sus apoyos y sus paños; None (en 3D), todo."""
    d = ModeloDibujado()
    if not modelo.nodos:
        return d
    if losas:
        _dibujar_losas(vista, d, modelo, losas, seccion_real, opacidad, filtro.panos if filtro is not None else None)

    idx = indices_nodos(modelo)                       # ID de nodo -> 0, 1, 2...
    ids = list(idx)
    puntos = np.array([modelo.nodos[nid].coords for nid in ids], dtype=float)
    dibujadas = filtro.dibujadas() if filtro is not None else set(modelo.elementos)
    visibles = [nid for nid in ids if filtro is None or nid in filtro.nodos]

    # Barras con sección real: una caja por barra (recortada en sus nudos) y un bloque por nudo,
    # todo en una malla
    con_caja = {eid: c for eid, el in modelo.elementos.items()
                if eid in dibujadas and seccion_real and (c := seccion_dibujable(modelo, el)) is not None}
    if con_caja:
        # Las T (vigas y viguetas) no entran a los nudos: llegan hasta el nodo, y una vigueta en
        # línea se ve continua. Su centroide no está a media altura, así que el bloque no calzaría.
        bloques, recortes = nudos(modelo, {e: c for e, c in con_caja.items() if c.forma != "T"})
        cajas, inicio = [], 0
        for eid, c in con_caja.items():
            el = modelo.elementos[eid]
            caja = solido_barra(modelo.nodos[el.ni].coords, modelo.nodos[el.nj].coords, el.alfa, c,
                                recortes.get((eid, el.ni), 0.0), recortes.get((eid, el.nj), 0.0))
            d.indice_solido[eid] = (inicio, inicio + caja.n_cells)
            inicio += caja.n_cells
            cajas.append(caja)
        for nid, (centro, ejes, medias) in bloques.items():
            bloque = _caja(centro - ejes[0] * medias[0], centro + ejes[0] * medias[0],
                           ejes[1] * medias[1], ejes[2] * medias[2])
            d.indice_nudo[nid] = (inicio, inicio + bloque.n_cells)
            d.cajas_nudo[nid] = tuple(float(v) for v in bloque.bounds)
            inicio += bloque.n_cells
            cajas.append(bloque)
        malla = _unir(cajas)
        d.base["solidos"] = _rgb(colores.ELEMENTO, malla.n_cells)
        malla.cell_data["color"] = d.base["solidos"].copy()
        d.mallas["solidos"] = malla
        d.actores["solidos"] = _agregar(vista, "solidos", malla, por_celda=True)
        d.actores["solidos"].GetProperty().SetOpacity(opacidad)
        acero = acero_longitudinal(modelo, con_caja, cortes)
        lazos = estribos(modelo, con_caja)
        if lazos is not None:
            acero = lazos if acero is None else acero.merge(lazos)
        if acero is not None:                         # dentro del concreto: se ve al hacerlo transparente
            d.actores["acero"] = vista.add_mesh(acero, color=colores.ACERO, pickable=False,
                                                reset_camera=False, name="acero", render=False)

    # Barras como línea (las que no tienen caja); las sin material o sección, en un gris más claro
    lineales = [(eid, el) for eid, el in modelo.elementos.items() if eid not in con_caja and eid in dibujadas]
    if lineales:
        lineas, base = [], []
        for k, (eid, el) in enumerate(lineales):
            lineas += [2, idx[el.ni], idx[el.nj]]
            sin = el.material is None or el.seccion is None
            base.append(colores.rgb(colores.SIN_ASIGNAR if sin else colores.ELEMENTO))
            d.indice_barra[eid] = k
        malla = pv.PolyData(puntos, lines=np.array(lineas))
        d.base["barras"] = np.array(base, dtype=np.uint8)
        malla.cell_data["color"] = d.base["barras"].copy()
        d.mallas["barras"] = malla
        d.actores["barras"] = _agregar(vista, "barras", malla, por_celda=True, linea=ui.GROSOR_BARRA)

    # Liberaciones: una bolita junto a cada extremo liberado (como ETABS), a FRACCION_LIBERACION del largo
    # (con la sección real, justo afuera de la cara del nudo), del gris de las barras pero más oscura
    if filtro is None or filtro.liberaciones:
        bolitas = []
        for eid, el in modelo.elementos.items():
            lib = getattr(el, "liberaciones", None)
            if eid not in dibujadas or not lib or not any(lib):
                continue
            pi, pj = puntos[idx[el.ni]], puntos[idx[el.nj]]
            largo = float(np.linalg.norm(pj - pi))
            for lado, (desde, hacia) in enumerate(((pi, pj), (pj, pi))):
                if any(lib[6 * lado:6 * lado + 6]):
                    corrido = FRACCION_LIBERACION * largo
                    if eid in con_caja:
                        corrido = max(corrido, min(0.45 * largo, 0.6 * max(con_caja[eid].b, con_caja[eid].h)))
                    bolitas.append(desde + (hacia - desde) / largo * corrido)
        if bolitas:
            d.actores["liberaciones"] = vista.add_points(
                np.array(bolitas), color=colores.SELECCIONADO, point_size=ui.TAMANO_NODO + 4,
                render_points_as_spheres=True, pickable=False, reset_camera=False, name="liberaciones",
                render=False)

    # Nodos (los que se ven: en una planta o una elevación, los de ese plano). Con Ver → Mostrar → Nodos
    # apagado no se dibujan sus puntos ni sus números (los nodos siguen sirviendo para elegir y para el snap)
    if filtro is not None and not filtro.puntos:
        visibles = []
    if visibles:
        malla = pv.PolyData(puntos[[idx[nid] for nid in visibles]])
        d.base["nodos"] = _rgb(colores.ELEMENTO, len(visibles))
        malla.point_data["color"] = d.base["nodos"].copy()
        d.indice_nodo = {nid: i for i, nid in enumerate(visibles)}
        d.mallas["nodos"] = malla
        d.actores["nodos"] = _agregar(vista, "nodos", malla, por_celda=False, punto=ui.TAMANO_NODO)

    tamano = np.ptp(puntos, axis=0).max() or 1.0      # tamaño del modelo (todo: así no cambia entre vistas)

    # Apoyos: un cono o una placa por nodo con algún GDL restringido, del mismo gris
    apoyos = [nid for nid in visibles if any(modelo.nodos[nid].apoyo)] if filtro is None or filtro.apoyos else []
    if apoyos:
        formas, inicio = [], 0
        for nid in apoyos:
            forma = _forma_apoyo(puntos[idx[nid]], modelo.nodos[nid].apoyo, ui.TAMANO_APOYO * tamano)
            d.indice_apoyo[nid] = (inicio, inicio + forma.n_cells)
            d.cajas_apoyo[nid] = tuple(float(v) for v in forma.bounds)
            inicio += forma.n_cells
            formas.append(forma)
        malla = _unir(formas)
        d.base["apoyos"] = _rgb(colores.ELEMENTO, malla.n_cells)
        malla.cell_data["color"] = d.base["apoyos"].copy()
        d.mallas["apoyos"] = malla
        d.actores["apoyos"] = _agregar(vista, "apoyos", malla, por_celda=True)

    # Número de cada nodo, un poco arriba del punto
    if visibles:
        arriba = puntos[[idx[nid] for nid in visibles]] + [0, 0, ui.SEPARACION_ETIQUETA * tamano]
        d.actores["etiquetas"] = vista.add_point_labels(
            arriba, [str(nid) for nid in visibles], font_size=ui.TAMANO_LETRA,
            text_color=colores.ETIQUETA, shape=None, show_points=False, always_visible=True,
            name="etiquetas", reset_camera=False)
    # Número de cada barra, en su punto medio (Etiquetas → Números de barra): las que se eligen
    numeradas = [eid for eid in modelo.elementos if filtro is None or eid in filtro.barras]
    if numeradas:
        medios = np.array([(np.asarray(modelo.nodos[modelo.elementos[eid].ni].coords)
                            + np.asarray(modelo.nodos[modelo.elementos[eid].nj].coords)) / 2 for eid in numeradas],
                          dtype=float)
        d.actores["numeros_barras"] = vista.add_point_labels(
            medios, [f"[{eid}]" for eid in numeradas], font_size=ui.TAMANO_LETRA - 2,
            text_color=colores.ETIQUETA, shape=None, show_points=False, always_visible=True,
            name="numeros_barras", reset_camera=False)
    return d


def _dibujar_losas(vista, d, modelo, resumenes, seccion_real, opacidad, panos=None):
    """Las losas de viguetas (interfaz/vista3d/losas.py): su concreto en la malla "losas" (cada paño con
    sus celdas, para pintarlo y elegirlo) y, con la sección real, su acero. panos: solo esos (en una
    planta, los de su nivel); None, todos."""
    from interfaz.vista3d.losas import OPACIDAD_SIN_SECCION, colores_base, malla_acero, mallas_losas
    concreto, acero, esquinas = mallas_losas(modelo, resumenes, seccion_real, panos)
    if not concreto:
        return
    inicio = 0
    for pid, malla in concreto:
        d.indice_pano[pid] = (inicio, inicio + malla.n_cells)
        d.panos_de_losa.setdefault(modelo.losa_de_pano(pid), []).append(pid)
        inicio += malla.n_cells
    d.esquinas_pano = esquinas
    malla = _unir([m for _p, m in concreto])
    d.base["losas"] = colores_base(malla.n_cells)
    malla.cell_data["color"] = d.base["losas"].copy()
    d.mallas["losas"] = malla
    d.actores["losas"] = _agregar(vista, "losas", malla, por_celda=True)
    d.actores["losas"].GetProperty().SetOpacity(opacidad if seccion_real else OPACIDAD_SIN_SECCION)
    tubos = malla_acero(acero) if seccion_real else None
    if tubos is not None:
        d.actores["acero_losas"] = vista.add_mesh(tubos, color=colores.ACERO, pickable=False, reset_camera=False,
                                                  name="acero_losas", render=False)


def dibujar_ejes_locales(vista, modelo, eid, tamano, seccion_real=False):
    """Ejes locales x, y, z de la barra eid: tres flechas con los colores de los ejes globales de la
    esquina (x rojo, y verde, z azul) y su letra. Devuelve {"ejes_locales": actor,
    "letras_ejes_locales": actor}.

    Van cerca del nodo i (el origen de x), a POSICION_EJES_LOCALES del largo. Con la sección real,
    salen de la arista +y, +z de la caja y no del eje: si no, el concreto taparía la flecha de x.
    Las fuerzas internas N, V, M y T de la barra están en estos ejes: N a lo largo de x; My, Vz, N y
    T se dibujan en el plano x–z y Mz y Vy en el x–y."""
    el = modelo.elementos[eid]
    pi, _pj, r, largo = _ejes_barra(modelo, el)
    origen = pi + r[0] * POSICION_EJES_LOCALES * largo
    c = seccion_dibujable(modelo, el) if seccion_real else None
    if c is not None:
        vertices = contorno(c)
        origen = origen + r[1] * max(y for y, _ in vertices) + r[2] * max(z for _, z in vertices)
    lado = min(ui.TAMANO_CARGA * tamano, 0.5 * largo)
    flechas = []
    for eje, color in zip(r, (colores.EJE_X, colores.EJE_Y, colores.EJE_Z)):
        flecha = pv.Arrow(start=origen, direction=eje, scale=lado, tip_length=0.28, tip_radius=0.09,
                          shaft_radius=0.03)
        flecha.cell_data["color"] = _rgb(color, flecha.n_cells)
        flechas.append(flecha)
    actores = {"ejes_locales": _agregar(vista, "ejes_locales", _unir(flechas), por_celda=True)}
    actores["ejes_locales"].SetUseBounds(False)
    actores["letras_ejes_locales"] = vista.add_point_labels(
        np.array([origen + eje * lado * 1.12 for eje in r]), ["x", "y", "z"], font_size=ui.TAMANO_LETRA,
        text_color=colores.ETIQUETA, shape=None, show_points=False, always_visible=True,
        name="letras_ejes_locales", reset_camera=False)
    return actores


EXTENSION_EJES = 0.08              # las líneas de los ejes pasan del último eje esto × la planta (al menos 0.5 m)


def _extremos(valores):
    return (float(valores.min()), float(valores.max())) if len(valores) else (0.0, 0.0)


def dibujar_rejilla(vista, rejilla, cuenta_para_camara=False, plano=None):
    """Dibuja los ejes y niveles del modelo (rejilla.geometria_rejilla), como en ETABS. Devuelve
    {"rejilla": las líneas, "rejilla_burbujas": los nombres de los ejes, "rejilla_niveles": los de los
    niveles} (los que haya; nada si el modelo no tiene ejes).

    - 3D: en cada nivel, la planta de los ejes: los de X (líneas paralelas a Y, en su x) y los de Y
      (paralelas a X, en su y), un poco más largas que el último eje del otro lado (EXTENSION_EJES). En el
      nivel más bajo, la burbuja de cada eje (su nombre en un recuadro redondeado gris) en las dos puntas de
      su línea, para que se lea desde cualquier lado; y el nombre de cada nivel en una esquina de su planta.
    - Planta de un nivel: solo la planta de ese nivel, con las burbujas en las dos puntas.
    - Elevación de un eje: las líneas de los ejes que lo cruzan (verticales, con sus burbujas arriba y abajo)
      y las de los niveles (horizontales, con su nombre a la derecha).
    Las líneas quedan un poco detrás de su plano (0.1 % del tamaño del modelo), para no pisarse con las
    barras. Normalmente no cuentan para el encuadre ni para el zoom (SetUseBounds(False)): la vista se ajusta
    al modelo, no a los ejes. Con el modelo vacío (o un plano sin barras) sí cuentan, para que se vean."""
    xs, ys, zs = rejilla.xs, rejilla.ys, rejilla.zs
    if not len(xs) and not len(ys):
        return {}
    nombres_z = rejilla.nombres_z
    if not len(zs):                                    # sin niveles: la planta va en la base
        zs, nombres_z = np.array([rejilla.base]), ()
    (x0, x1), (y0, y1), (z0, z1) = _extremos(xs), _extremos(ys), _extremos(zs)
    ext = max(0.5, EXTENSION_EJES * max(x1 - x0, y1 - y0, 1.0))
    atras = 0.001 * rejilla.escala
    segmentos, burbujas, nombres, niveles = [], [], [], []
    if plano is None or plano.tipo != "elevacion":
        planta = zs if plano is None else np.array([plano.valor])
        for z in planta - atras:
            segmentos += [((x, y0 - ext, z), (x, y1 + ext, z)) for x in xs]     # ejes en X: paralelos a Y
            segmentos += [((x0 - ext, y, z), (x1 + ext, y, z)) for y in ys]     # ejes en Y: paralelos a X
        zb = float(planta.min())
        burbujas = ([(x, y0 - ext, zb) for x in xs] + [(x, y1 + ext, zb) for x in xs]
                    + [(x0 - ext, y, zb) for y in ys] + [(x1 + ext, y, zb) for y in ys])
        nombres = list(rejilla.nombres_x) * 2 + list(rejilla.nombres_y) * 2
        if plano is None and len(nombres_z) == len(zs):
            niveles = [((x1 + ext, y0 - ext, z), nombre) for z, nombre in zip(zs, nombres_z)]
    else:
        # El eje que se mira es una recta en planta; lo que lo cruza son los ejes del otro lado
        otros, nombres_otros = (ys, rejilla.nombres_y) if plano.eje == 0 else (xs, rejilla.nombres_x)
        h0, h1 = _extremos(otros)

        def punto(h, z):
            p = np.zeros(3)
            p[1 - plano.eje] = h                       # eje en X: h es y; eje en Y: h es x
            p[plano.eje] = plano.valor - atras * (1 if plano.eje == 0 else -1)   # detrás, visto desde +X o −Y
            p[2] = z
            return tuple(p)

        segmentos = [(punto(h, z0 - ext), punto(h, z1 + ext)) for h in otros]
        segmentos += [(punto(h0 - ext, z), punto(h1 + ext, z)) for z in zs]
        burbujas = [punto(h, z0 - ext) for h in otros] + [punto(h, z1 + ext) for h in otros]
        nombres = list(nombres_otros) * 2
        if len(nombres_z) == len(zs):
            niveles = [(punto(h1 + ext, z), nombre) for z, nombre in zip(zs, nombres_z)]
    if not segmentos:
        return {}
    pts = np.array([p for segmento in segmentos for p in segmento], dtype=float)
    n = len(segmentos)
    lineas = np.column_stack([np.full(n, 2), np.arange(0, 2 * n, 2), np.arange(1, 2 * n, 2)]).ravel()
    actores = {"rejilla": vista.add_mesh(pv.PolyData(pts, lines=lineas), color=colores.REJILLA,
                                         line_width=ui.GROSOR_REJILLA, lighting=False, pickable=False,
                                         reset_camera=False, name="rejilla", render=False)}
    actores["rejilla"].SetUseBounds(cuenta_para_camara)
    if burbujas and len(nombres) == len(burbujas):
        actores["rejilla_burbujas"] = vista.add_point_labels(
            np.array(burbujas, dtype=float), nombres, font_size=ui.TAMANO_LETRA - 1, text_color=colores.ETIQUETA,
            shape="rounded_rect", shape_color=colores.BURBUJA_EJE, margin=4, show_points=False,
            always_visible=True, name="rejilla_burbujas", reset_camera=False, render=False)
    if niveles:
        actores["rejilla_niveles"] = vista.add_point_labels(
            np.array([p for p, _n in niveles], dtype=float), [nombre for _p, nombre in niveles],
            font_size=ui.TAMANO_LETRA - 3, text_color=colores.ETIQUETA, shape=None, bold=False, show_points=False,
            always_visible=True, justification_horizontal="left", name="rejilla_niveles", reset_camera=False,
            render=False)
    return actores


class Previsualizacion:
    """Punto y línea que muestran dónde va a quedar el nodo o la barra antes de colocarlos.

    Mismo gris y mismo tamaño que un nodo o una barra sin seleccionar, pero transparente. Se crean
    una sola vez y después solo se mueven sus puntos (mucho más rápido que volver a crearlos).
    """

    def __init__(self, vista):
        self.vista = vista
        self._puntos = pv.PolyData(np.zeros((2, 3)))                      # inicio y punto actual
        self._linea = pv.PolyData(np.zeros((2, 3)), lines=np.array([2, 0, 1]))
        self.actor_puntos = vista.add_mesh(self._puntos, style="points", render_points_as_spheres=True,
                                           reset_camera=False, pickable=False,
                                           name="previsualizacion_puntos")
        self.actor_linea = vista.add_mesh(self._linea, reset_camera=False, pickable=False,
                                          name="previsualizacion_linea")
        for actor in (self.actor_puntos, self.actor_linea):
            actor.SetUseBounds(False)
            actor.SetVisibility(False)
        self.visible = False
        self.actualizar_estilo()

    def actualizar_estilo(self):
        """Toma el color, la transparencia y los tamaños vigentes."""
        color = [c / 255 for c in colores.rgb(colores.ELEMENTO)]
        for actor in (self.actor_puntos, self.actor_linea):
            actor.GetProperty().SetColor(color)
            actor.GetProperty().SetOpacity(ui.OPACIDAD_PREVISUALIZACION)
        self.actor_puntos.GetProperty().SetPointSize(ui.TAMANO_NODO)
        self.actor_linea.GetProperty().SetLineWidth(ui.GROSOR_BARRA)

    def mostrar(self, punto=None, desde=None):
        """Muestra el punto donde quedaría el nodo y, si hay `desde`, la barra desde ahí."""
        if punto is None:
            self.ocultar()
            return
        inicio = punto if desde is None else desde
        self._puntos.points = np.array([inicio, punto], dtype=float)
        self.actor_puntos.SetVisibility(True)
        if desde is not None:
            self._linea.points = np.array([desde, punto], dtype=float)
        self.actor_linea.SetVisibility(desde is not None)
        self.visible = True

    def ocultar(self):
        self.actor_puntos.SetVisibility(False)
        self.actor_linea.SetVisibility(False)
        self.visible = False
