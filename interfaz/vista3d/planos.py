"""Vistas en planta y en elevación, como las de ETABS: qué plano se mira, qué se dibuja y se elige en él y
dónde cae un clic.

- 3D: todo el modelo, con la cámara libre (como siempre).
- Planta de un nivel: lo que está en ese nivel (vigas, losas, nodos y apoyos) y, como en ETABS, las
  columnas que llegan a él desde abajo. Esas columnas se dibujan (desde arriba se ven como su sección) pero
  no se eligen, y sus nodos de abajo no se dibujan: en planta caerían encima de los de arriba. Se mira
  desde arriba, con +Y hacia arriba y +X a la derecha.
- Elevación de un eje: lo que está en el plano de ese eje (las columnas y las vigas de ese pórtico). Un eje
  en X (x constante) se mira desde +X, con Y creciendo hacia la derecha; uno en Y (y constante), desde −Y,
  con X hacia la derecha. Las losas no se ven en elevación.
En planta y en elevación la cámara es paralela (sin perspectiva) y no gira: así las medidas en pantalla son
proporcionales. Un clic cae en el plano, y el snap se pega a los nodos y a los cruces de ejes de ese plano.
Los planos salen de los ejes y niveles del modelo (modelo/ejes.py). Todo en m. No usa Qt.
"""
from dataclasses import dataclass, field

import numpy as np

TOL_PLANO = 1e-6                       # m: un nodo a menos de esto del plano está en él
COORDENADAS = {0: ("y", "z"), 1: ("x", "z"), 2: ("x", "y")}   # las dos que se escriben en cada plano


@dataclass(frozen=True)
class Plano:
    tipo: str = "3d"                   # "3d", "planta" o "elevacion"
    nombre: str = ""                   # "Nivel 1", "Eje B"
    eje: int = 2                       # la coordenada fija: 2 (z) en planta; 0 (x) o 1 (y) en elevación
    valor: float = 0.0                 # su valor (m)

    @property
    def es_3d(self):
        return self.tipo == "3d"

    def contiene(self, punto, tolerancia=TOL_PLANO):
        """True si el punto está en el plano (en 3D, siempre)."""
        return self.es_3d or abs(float(punto[self.eje]) - self.valor) <= tolerancia

    def en_el_plano(self, a, b):
        """El punto 3D de las dos coordenadas del plano (a, b): en planta (x, y); en un eje en X (y, z); en
        uno en Y (x, z)."""
        punto = np.zeros(3)
        libres = [k for k in range(3) if k != self.eje]
        punto[libres[0]], punto[libres[1]], punto[self.eje] = a, b, self.valor
        return punto

    def libre(self, delta):
        """Un desplazamiento en el plano (da, db) como vector 3D (la coordenada fija no cambia)."""
        vector = np.zeros(3)
        libres = [k for k in range(3) if k != self.eje]
        vector[libres[0]], vector[libres[1]] = delta
        return vector


TRES_D = Plano()


def plantas(modelo):
    """Una planta por nivel, de abajo hacia arriba."""
    ejes = getattr(modelo, "ejes", None)
    if ejes is None:
        return []
    return [Plano("planta", n.nombre, 2, float(n.cota)) for n in sorted(ejes.niveles, key=lambda n: n.cota)]


def elevaciones(modelo):
    """Una elevación por eje: primero los de X (A, B, C…) y después los de Y (1, 2, 3…)."""
    ejes = getattr(modelo, "ejes", None)
    if ejes is None:
        return []
    return ([Plano("elevacion", f"Eje {e.nombre}", 0, float(e.coordenada))
             for e in sorted(ejes.x, key=lambda e: e.coordenada)]
            + [Plano("elevacion", f"Eje {e.nombre}", 1, float(e.coordenada))
               for e in sorted(ejes.y, key=lambda e: e.coordenada)])


def planos_de(modelo, tipo):
    return plantas(modelo) if tipo == "planta" else elevaciones(modelo) if tipo == "elevacion" else [TRES_D]


@dataclass
class Filtro:
    """Lo que se ve en un plano (IDs). Lo que no está aquí no se dibuja ni se elige."""
    nodos: set = field(default_factory=set)          # se dibujan (punto, número y apoyo) y se eligen
    barras: set = field(default_factory=set)         # se dibujan y se eligen
    contexto: set = field(default_factory=set)       # se dibujan pero no se eligen (columnas que llegan desde abajo)
    panos: set = field(default_factory=set)          # paños de losa que se dibujan y se eligen

    def dibujadas(self):
        """Las barras que se dibujan: las del plano y las de contexto."""
        return self.barras | self.contexto


def filtro(modelo, plano):
    """Lo que se ve en el plano (Filtro), o None en 3D: ahí se ve todo."""
    if plano is None or plano.es_3d:
        return None
    nodos = {nid for nid, n in modelo.nodos.items() if plano.contiene(n.coords)}
    barras, contexto = set(), set()
    for eid, el in modelo.elementos.items():
        i, j = el.ni in nodos, el.nj in nodos
        if i and j:
            barras.add(eid)
        elif plano.tipo == "planta" and j and not i and modelo.es_columna(eid):
            contexto.add(eid)                        # una columna va de abajo (ni) hacia arriba (nj)
    panos = set()
    if plano.tipo == "planta":
        for losa in getattr(modelo, "losas", {}).values():
            for pid, pano in losa.panos.items():
                vigas = pano.apoyo_a + pano.apoyo_b
                if vigas and all(e in barras for e in vigas):
                    panos.add(pid)
    return Filtro(nodos, barras, contexto, panos)


def direccion_camara(plano):
    """(desde, arriba): de qué lado se mira (vector unitario del foco hacia la cámara) y qué queda arriba."""
    if plano.tipo == "planta":
        return np.array([0.0, 0.0, 1.0]), np.array([0.0, 1.0, 0.0])
    if plano.eje == 0:                                 # eje en X: desde +X, con Y creciendo a la derecha
        return np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])
    return np.array([0.0, -1.0, 0.0]), np.array([0.0, 0.0, 1.0])   # eje en Y: desde −Y, X a la derecha


def a_mundo(renderer, x, y, profundidad):
    """El punto 3D del píxel (x, y) a esa profundidad (0: el plano cercano de la cámara; 1: el lejano)."""
    renderer.SetDisplayPoint(x, y, profundidad)
    renderer.DisplayToWorld()
    w = np.array(renderer.GetWorldPoint(), dtype=float)
    return w[:3] / w[3]


def punto_en_plano(renderer, x, y, plano, detras=False):
    """Donde el rayo del mouse corta el plano, o None si el rayo va casi paralelo a él (o, salvo que se pida
    `detras`, si el corte queda detrás de la cámara). En planta y en elevación la cámara es paralela y el
    rayo siempre corta el plano."""
    cerca, lejos = a_mundo(renderer, x, y, 0.0), a_mundo(renderer, x, y, 1.0)
    d = lejos - cerca
    k = plano.eje
    if abs(d[k]) < 1e-9 * np.linalg.norm(d):
        return None
    t = (plano.valor - cerca[k]) / d[k]
    if t < 0 and not detras:
        return None
    p = cerca + t * d
    p[k] = plano.valor
    return p
