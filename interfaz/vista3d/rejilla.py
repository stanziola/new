"""Rejilla 3D (los ejes y niveles del modelo), dónde cae el puntero, el snap y las coordenadas escritas.

La rejilla son los ejes del modelo (modelo/ejes.py), como en ETABS: en cada nivel se repite la planta de
los ejes en X (líneas paralelas a Y) y en Y (paralelas a X). Sus cruces son los puntos del snap. Un
modelo sin ejes (un sistema de vigueta) no tiene rejilla.

Dónde cae el puntero (candidato), en este orden:
1. con snap, el nodo más cercano en pantalla;
2. con snap, el cruce de la rejilla más cercano en pantalla, en cualquier nivel (si dos quedan igual
   de cerca, gana el más cercano a la cámara);
3. si no, el punto libre sobre el plano horizontal de la base (z del nodo más bajo, o 0).
Todo en unidades internas (m). No usa Qt: se puede probar sin abrir ventanas.
"""
import re
from dataclasses import dataclass

import numpy as np

from configuracion import formato, unidades
from configuracion import interfaz as ui
from interfaz.vista3d.planos import COORDENADAS, Plano, punto_en_plano
from interfaz.vista3d.seleccion import nodo_cercano, proyectar

NOMBRE_EJE = "XYZ"


@dataclass
class Rejilla:
    xs: np.ndarray           # coordenadas de los ejes en X (m)
    ys: np.ndarray           # y de los ejes en Y
    zs: np.ndarray           # cotas de los niveles
    base: float              # z del plano horizontal donde caen los puntos libres (m)
    escala: float            # tamaño de referencia (m), para el pequeño corrimiento al dibujarla
    nombres_x: tuple = ()    # nombres de los ejes en X (A, B, C…), en el orden de xs
    nombres_y: tuple = ()    # de los ejes en Y (1, 2, 3…)
    nombres_z: tuple = ()    # de los niveles (Base, Nivel 1…)
    arriba: float = None     # z del nodo más alto (un techo a dos aguas pasa del último nivel), o None

    def puntos(self, plano=None):
        """Los cruces de la rejilla, n × 3: en 3D, todos (cada cruce de ejes en cada nivel); en un plano, los
        de ese plano (en planta, los cruces de ejes en su nivel; en elevación, los cruces de su eje con los
        del otro lado y con los niveles). Sin ejes o sin niveles, ninguno."""
        listas = [self.xs, self.ys, self.zs]
        if plano is not None and not plano.es_3d:
            listas[plano.eje] = np.array([plano.valor])
        if not all(len(v) for v in listas):
            return np.empty((0, 3))
        x, y, z = np.meshgrid(*listas, indexing="ij")
        return np.column_stack([x.ravel(), y.ravel(), z.ravel()])


def ejes_por_defecto():
    """Los ejes y niveles de un modelo nuevo (Configuración → Ejes): REJILLA_LINEAS_X/Y ejes separados
    REJILLA_DISTANCIA_X/Y y REJILLA_LINEAS_Z niveles (contando la Base) separados REJILLA_DISTANCIA_Z."""
    from modelo.ejes import uniformes
    return uniformes(ui.REJILLA_LINEAS_X, ui.REJILLA_DISTANCIA_X, ui.REJILLA_LINEAS_Y, ui.REJILLA_DISTANCIA_Y,
                     ui.REJILLA_LINEAS_Z, ui.REJILLA_DISTANCIA_Z)


def geometria_rejilla(modelo):
    """La rejilla de los ejes y niveles del modelo (vacía si no tiene)."""
    ejes = getattr(modelo, "ejes", None)
    x = sorted(ejes.x, key=lambda e: e.coordenada) if ejes else []
    y = sorted(ejes.y, key=lambda e: e.coordenada) if ejes else []
    z = sorted(ejes.niveles, key=lambda n: n.cota) if ejes else []
    xs = np.array([e.coordenada for e in x], dtype=float)
    ys = np.array([e.coordenada for e in y], dtype=float)
    zs = np.array([n.cota for n in z], dtype=float)
    tamano = max([abs(float(v)) for v in (*xs[-1:], *ys[-1:], *zs[-1:])] + [1.0])
    if modelo.nodos:
        puntos = np.array([n.coords for n in modelo.nodos.values()], dtype=float)
        escala = float(np.ptp(puntos, axis=0).max()) or tamano
    else:
        escala = tamano
    arriba = float(max(n.z for n in modelo.nodos.values())) if modelo.nodos else None
    return Rejilla(xs, ys, zs, base_del_modelo(modelo), escala, tuple(e.nombre for e in x),
                   tuple(e.nombre for e in y), tuple(n.nombre for n in z), arriba)


def base_del_modelo(modelo):
    """z del nodo más bajo, o 0 si el modelo está vacío: ahí caen los puntos libres."""
    return float(min((n.z for n in modelo.nodos.values()), default=0.0))


def punto_en_base(renderer, x, y, base):
    """Punto donde el rayo del mouse corta el plano horizontal z = base, o None.

    El rayo va del plano cercano (profundidad 0) al lejano (1) de la cámara. Da None si el rayo es
    casi horizontal (la base vista de canto) o si el corte queda detrás de la cámara.
    """
    return punto_en_plano(renderer, x, y, Plano("planta", "", 2, float(base)))


def punto_libre(renderer, x, y, rejilla, plano=None):
    """Donde cae un clic que no se pegó a nada: en 3D, en el plano de la base; en planta o en elevación, en
    ese plano."""
    if plano is None or plano.es_3d:
        return punto_en_base(renderer, x, y, rejilla.base)
    return punto_en_plano(renderer, x, y, plano, detras=True)


def cruce_cercano(renderer, x, y, rejilla, tol_px, plano=None):
    """El cruce de la rejilla más cercano en pantalla a (x, y), a menos de tol_px, o None. En un plano, solo
    los cruces de ese plano.

    Si dos quedan igual de cerca (los niveles se superponen en una vista desde arriba), gana el más
    cercano a la cámara."""
    puntos = rejilla.puntos(plano)
    if not len(puntos):
        return None
    xy, profundidad, visibles = proyectar(renderer, puntos)
    distancia = np.hypot(xy[:, 0] - x, xy[:, 1] - y)
    distancia[~visibles] = np.inf
    cerca = distancia <= tol_px
    if not cerca.any():
        return None
    orden = np.lexsort((profundidad, np.round(distancia, 1)))   # primero la distancia, luego la cámara
    return puntos[orden[0]]


@dataclass
class Candidato:
    """Dónde quedaría un punto si se hace clic ahora."""
    punto: np.ndarray = None   # en m; None si el puntero no cae en el plano
    tipo: str = "fuera"        # "nodo", "rejilla" (un cruce), "libre" (en la base) o "fuera"
    nid: int = None            # si tipo es "nodo"


def candidato(renderer, x, y, modelo, rejilla, snap, plano=None, filtro=None):
    """Punto bajo el puntero: nodo cercano, cruce de la rejilla o, si no, el punto libre (en la base en 3D;
    en el plano en planta o elevación). En un plano, solo los nodos que se ven en él (filtro) y sus cruces."""
    if snap:
        nid = nodo_cercano(renderer, modelo, x, y, ui.TOL_SNAP_PX, filtro.nodos if filtro is not None else None)
        if nid is not None:
            return Candidato(np.array(modelo.nodos[nid].coords, dtype=float), "nodo", nid)
        q = cruce_cercano(renderer, x, y, rejilla, ui.TOL_SNAP_PX, plano)
        if q is not None:
            return Candidato(np.array(q, dtype=float), "rejilla")
    p = punto_libre(renderer, x, y, rejilla, plano)
    return Candidato() if p is None else Candidato(p, "libre")


def interpretar(texto, rejilla, ultimo=None, plano=None):
    """Punto escrito en la barra de comandos, en unidades de pantalla -> punto en m.

    - "x, y, z": absoluto;
    - dos números: en 3D, "x, y" sobre la base (z del nodo más bajo); en planta, "x, y" en su nivel; en la
      elevación de un eje en X, "y, z" (en su x); en la de un eje en Y, "x, z" (en su y);
    - "@dx, dy, dz": relativo al último punto; en planta o en elevación también con dos números, en el
      plano ("@dx, dy" en planta).
    Separadores: comas, punto y coma o espacios. El decimal es el punto.
    """
    dos_d = plano is not None and not plano.es_3d
    t = texto.strip()
    relativo = t.startswith("@")
    partes = [p for p in re.split(r"[,;\s]+", t.lstrip("@")) if p]
    try:
        valores = [unidades.a_interna(float(p), "longitud") for p in partes]
    except ValueError:
        raise ValueError("Escribe números separados por comas, por ejemplo 2.5, 4, 3") from None
    if relativo:
        if ultimo is None:
            raise ValueError("No hay un punto anterior para usar @")
        if len(valores) == 2 and dos_d:
            return np.asarray(ultimo, dtype=float) + plano.libre(valores)
        if len(valores) != 3:
            a, b = COORDENADAS[plano.eje] if dos_d else ("dx", "dy")
            raise ValueError("Después de @ van tres números: @dx, dy, dz"
                             + (f" (o dos en el plano: @d{a}, d{b})" if dos_d else ""))
        return np.asarray(ultimo, dtype=float) + valores
    if len(valores) == 3:
        return np.array(valores)
    if len(valores) == 2:
        if dos_d:
            return plano.en_el_plano(*valores)
        return np.array([valores[0], valores[1], rejilla.base])
    if dos_d:
        a, b = COORDENADAS[plano.eje]
        raise ValueError(f"Escribe 2 números ({a}, {b} en {plano.titulo}) o 3 (x, y, z)")
    raise ValueError("Escribe 3 números (x, y, z) o 2 (x, y sobre la base)")


def texto_coordenadas(cand, inicio=None):
    """Texto de la barra de estado: coordenadas del candidato, si se pegó a un nodo y el largo.

    Vacío si no hay punto: el mouse está fuera del dibujo, sobre el cubo o no cruza el plano."""
    u = unidades.simbolo("longitud")
    if cand.punto is None:
        return ""
    x, y, z = (formato.cantidad(c, "longitud", con_unidad=False) for c in cand.punto)
    texto = f"X {x}   Y {y}   Z {z}   {u}"
    if cand.tipo == "nodo":
        texto += f"   ·  nodo {cand.nid}"
    if inicio is not None:
        texto += f"   ·  L = {formato.cantidad(float(np.linalg.norm(cand.punto - inicio)), 'longitud')}"
    return texto
