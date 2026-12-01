"""Ejes y niveles del modelo, como los de ETABS (Edit → Edit Stories and Grid Systems).

- Ejes en X: líneas verticales en planta (paralelas a Y), cada una en su coordenada x. Se nombran con
  letras: A, B, C… de izquierda a derecha, sin la I ni la O (en los planos se confunden con 1 y 0); después
  de la Z siguen AA, AB… Es lo que hace ETABS y lo que trae la planta de la tarea (ejes B a E en X).
- Ejes en Y: líneas horizontales en planta (paralelas a X), cada una en su y. Se nombran con números: 1, 2,
  3… de abajo hacia arriba.
- Niveles: las cotas z de los pisos. Base, Nivel 1, Nivel 2… (en ETABS: Base, Story1…).
Son parte del modelo (se guardan en el .json desde la versión 9), no de la configuración: cada edificio tiene
los suyos, y el sismo y el viento los usan por piso (ASCE 7-05 §12.8.3 y §12.8.6; REP 4.3: la deriva de cada
piso con su altura hsx). Por ahora sirven para dibujar, para el snap y para las vistas en planta (un nivel) y
en elevación (un eje). Al cambiarlos en Definir → Ejes y niveles, los nodos que estaban sobre un eje o un
nivel que se movió pueden moverse con él (casilla «Mover los nodos con los ejes», como el glue de ETABS).
Niveles similares (como Master Story y Similar To de ETABS): un nivel puede ser "similar a" un nivel maestro;
en planta, con la barra de abajo en "Similares", lo que se dibuja o se elige en uno va también a los de su
grupo (el maestro y los similares a él).
Todo en unidades internas (m). No usa Qt.
"""
from dataclasses import dataclass, field

LETRAS = "ABCDEFGHJKLMNPQRSTUVWXYZ"   # sin I ni O
SEPARACION_MINIMA = 0.001             # dos ejes de una dirección (o dos niveles) a menos de 1 mm son el mismo
NOMBRE_BASE = "Base"


def letra(i):
    """Nombre del eje en X número i (desde 0): A, B… H, J… N, P… Z, AA, AB… (sin I ni O)."""
    n = len(LETRAS)
    texto = ""
    i += 1
    while i > 0:
        i, resto = divmod(i - 1, n)
        texto = LETRAS[resto] + texto
    return texto


def numero(i):
    """Nombre del eje en Y número i (desde 0): 1, 2, 3…"""
    return str(i + 1)


def nombre_nivel(i):
    """Nombre del nivel número i (desde 0, el más bajo): Base, Nivel 1, Nivel 2…"""
    return NOMBRE_BASE if i == 0 else f"Nivel {i}"


@dataclass
class Eje:
    nombre: str
    coordenada: float          # x de un eje en X; y de un eje en Y (m)


@dataclass
class Nivel:
    nombre: str
    cota: float                # z (m)
    similar_a: str = ""        # el nombre de su nivel maestro ("" = es maestro)

    @property
    def maestro(self):
        return not self.similar_a


@dataclass
class Ejes:
    x: list = field(default_factory=list)          # [Eje] en X (líneas paralelas a Y), ordenados por x
    y: list = field(default_factory=list)          # [Eje] en Y (líneas paralelas a X), ordenados por y
    niveles: list = field(default_factory=list)    # [Nivel], de abajo hacia arriba

    def vacio(self):
        """True si no hay ni ejes ni niveles (un modelo de un archivo viejo antes de deducirlos)."""
        return not (self.x or self.y or self.niveles)

    def ordenar(self):
        """Cada lista por su coordenada (así se dibujan y se recorren con ▲ ▼)."""
        self.x.sort(key=lambda e: e.coordenada)
        self.y.sort(key=lambda e: e.coordenada)
        self.niveles.sort(key=lambda n: n.cota)
        return self

    def validar(self):
        """ValueError si algo no sirve: nombres vacíos o repetidos en una misma dirección, o dos ejes (o
        niveles) a menos de 1 mm."""
        for titulo, lista, valor in (("ejes en X", self.x, lambda e: e.coordenada),
                                     ("ejes en Y", self.y, lambda e: e.coordenada),
                                     ("niveles", self.niveles, lambda n: n.cota)):
            nombres = [e.nombre.strip() for e in lista]
            if any(not n for n in nombres):
                raise ValueError(f"Hay {titulo} sin nombre")
            repetidos = sorted({n for n in nombres if nombres.count(n) > 1})
            if repetidos:
                raise ValueError(f"Nombres repetidos en los {titulo}: {', '.join(repetidos)}")
            valores = sorted(valor(e) for e in lista)
            for a, b in zip(valores[:-1], valores[1:]):
                if b - a < SEPARACION_MINIMA:
                    raise ValueError(f"Dos {titulo} están en la misma coordenada ({a:.3f} m)")
        maestros = {n.nombre.strip() for n in self.niveles if n.maestro}
        for n in self.niveles:
            if n.similar_a and n.similar_a.strip() not in maestros:
                raise ValueError(f"El nivel {n.nombre} es similar a «{n.similar_a}», que no es un nivel maestro")
            if n.similar_a.strip() == n.nombre.strip():
                raise ValueError(f"El nivel {n.nombre} no puede ser similar a sí mismo")

    def a_lista(self):
        """Para el .json: {"x": [[nombre, x], …], "y": […], "niveles": [[nombre, z], …]}."""
        return {"x": [[e.nombre, e.coordenada] for e in self.x], "y": [[e.nombre, e.coordenada] for e in self.y],
                "niveles": [[n.nombre, n.cota] + ([n.similar_a] if n.similar_a else []) for n in self.niveles]}

    @classmethod
    def de_lista(cls, datos):
        """Desde el .json (a_lista)."""
        return cls([Eje(str(n), float(c)) for n, c in datos.get("x", [])],
                   [Eje(str(n), float(c)) for n, c in datos.get("y", [])],
                   [Nivel(str(d[0]), float(d[1]), str(d[2]) if len(d) > 2 else "")
                    for d in datos.get("niveles", [])]).ordenar()

    def nivel_en(self, z, tolerancia=1e-6):
        """El nivel que está en la cota z, o None."""
        return next((n for n in self.niveles if abs(n.cota - z) <= tolerancia), None)

    def similares(self, nivel):
        """Los niveles del grupo de `nivel` (su maestro y los similares a él), sin el propio."""
        maestro = nivel.similar_a or nivel.nombre
        return [n for n in self.niveles if n is not nivel and (n.nombre == maestro or n.similar_a == maestro)]


def nombres_automaticos(ejes):
    """Vuelve a nombrar todo en orden: X con letras, Y con números y los niveles Base, Nivel 1… (en el lugar)."""
    ejes.ordenar()
    for i, e in enumerate(ejes.x):
        e.nombre = letra(i)
    for i, e in enumerate(ejes.y):
        e.nombre = numero(i)
    for i, n in enumerate(ejes.niveles):
        n.nombre = nombre_nivel(i)
    return ejes


def uniformes(nx, dx, ny, dy, nz, dz, x0=0.0, y0=0.0, z0=0.0):
    """nx ejes en X separados dx desde x0, ny en Y separados dy desde y0 y nz niveles separados dz desde z0
    (el primero es la Base), con los nombres automáticos."""
    return nombres_automaticos(Ejes([Eje("", x0 + i * dx) for i in range(int(nx))],
                                    [Eje("", y0 + i * dy) for i in range(int(ny))],
                                    [Nivel("", z0 + i * dz) for i in range(int(nz))]))


def _distintos(valores):
    """Los valores sin repetir (a menos de SEPARACION_MINIMA son el mismo), ordenados."""
    salida = []
    for v in sorted(float(v) for v in valores):
        if not salida or v - salida[-1] >= SEPARACION_MINIMA:
            salida.append(v)
    return salida


def desde_nodos(modelo):
    """Ejes y niveles deducidos de los nodos (para los modelos que no los traen: archivos de la versión 8 o
    anteriores y los ejemplos armados en código). Los ejes en X e Y pasan por las columnas (las barras
    verticales: son las líneas de la planta); si no hay columnas, por todos los nodos. Los niveles, por todas
    las cotas de los nodos. Con los nombres automáticos. Sin nodos, vacío."""
    if not modelo.nodos:
        return Ejes()
    columnas = [eid for eid in modelo.elementos if modelo.es_columna(eid)]
    if columnas:
        nodos = {n for eid in columnas for n in (modelo.elementos[eid].ni, modelo.elementos[eid].nj)}
    else:
        nodos = set(modelo.nodos)
    puntos = [modelo.nodos[n] for n in nodos]
    return nombres_automaticos(Ejes([Eje("", x) for x in _distintos(p.x for p in puntos)],
                                    [Eje("", y) for y in _distintos(p.y for p in puntos)],
                                    [Nivel("", z) for z in _distintos(n.z for n in modelo.nodos.values())]))
