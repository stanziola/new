"""Deriva de piso por sismo (ASCE 7-05 §12.8.6 y §12.12, PDF p. 159–160 y 163).

No es cálculo sagrado: junta los desplazamientos del análisis y compara (como modelo/diseno_viga.py).

Para cada caso de tipo E (las fuerzas sísmicas de diseño de §12.8, solas, sin combinar: con ρ = 1.0,
§12.3.4.1, p. 155) y cada piso entre dos niveles del modelo:

- δxe: el desplazamiento horizontal del nivel en el análisis con secciones AGRIETADAS (§12.7.3(a)): el
  de resistencia del programa, 0.70·Ig en columnas y 0.35·Ig en vigas (ResultadoCaso.res), no el de Ig.
  Sin diafragma no hay centro de masa: se toma el mayor de los nodos del nivel (del lado seguro);
- δx = Cd·δxe/Ie (Ec. 12.8-15) y Δ = δx(arriba) − δx(abajo) (Figura 12.8-2);
- Δ ≤ Δa/ρ, con Δa = coef_deriva·hsx (Tabla 12.12-1) y ρ del modelo (§12.12.1.1: en pórticos de momento
  de las categorías D a F, las únicas donde ρ = 1.3).

Se revisan las dos direcciones (X e Y); cada piso da una fila por dirección con desplazamiento.
"""
from dataclasses import dataclass

from calculo.rigidez.ensamble import indices_nodos

TOL_COTA = 1e-6      # m: un nodo está en un nivel si su z coincide con la cota
MINIMO = 1e-9        # m: un desplazamiento menor no cuenta (la dirección no se mueve)


@dataclass
class DerivaPiso:
    caso: int               # ID del caso de sismo (tipo E)
    nombre_caso: str
    piso: str               # "N.P.A. 000" (el nivel de arriba del piso)
    abajo: str              # el nivel de abajo
    cota: float             # m, la del nivel de arriba
    hsx: float              # m, altura del piso
    direccion: str          # "X" o "Y"
    delta_xe: float         # m, δxe del nivel de arriba (análisis agrietado)
    delta_x: float          # m, Cd·δxe/Ie
    deriva: float           # m, Δ = δx(arriba) − δx(abajo)
    limite: float           # m, Δa/ρ

    @property
    def relacion(self):
        return abs(self.deriva) / self.limite if self.limite > 0 else float("inf")

    @property
    def cumple(self):
        return abs(self.deriva) <= self.limite * (1 + 1e-9)


def niveles_con_nodos(modelo):
    """[(nombre, cota, [IDs de nodos])] de abajo hacia arriba: los niveles de modelo.ejes que tienen nodos
    (sin niveles, las cotas de los nodos, con nombres "z = 3.500")."""
    niveles = [(n.nombre, n.cota) for n in getattr(modelo.ejes, "niveles", [])]
    if not niveles:
        niveles = [(f"z = {z:.3f}", z) for z in sorted({round(n.z, 6) for n in modelo.nodos.values()})]
    salida = []
    for nombre, cota in sorted(niveles, key=lambda t: t[1]):
        nodos = [nid for nid, n in modelo.nodos.items() if abs(n.z - cota) <= TOL_COTA]
        if nodos:
            salida.append((nombre, cota, nodos))
    return salida


def _desplazamiento(U, idx, nodos, componente):
    """El de mayor valor absoluto (con su signo) de los nodos, en la componente 0 (X) o 1 (Y)."""
    return max((float(U[6 * idx[n] + componente]) for n in nodos), key=abs)


def derivas(modelo, resultados):
    """[DerivaPiso] de todos los casos de sismo (tipo E) y todos los pisos, en las direcciones en que el
    caso mueve la estructura. resultados: {ID de caso: ResultadoCaso} (los de analisis.analizar)."""
    if not resultados:
        return []
    niveles = niveles_con_nodos(modelo)
    idx = indices_nodos(modelo)
    factor = modelo.cd / modelo.importancia
    salida = []
    for cid, caso in modelo.casos.items():
        if caso.tipo != "E" or cid not in resultados:
            continue
        U = resultados[cid].res.U                       # el análisis agrietado (§12.7.3(a))
        for componente, direccion in ((0, "X"), (1, "Y")):
            d = [_desplazamiento(U, idx, nodos, componente) for _n, _c, nodos in niveles]
            if max((abs(x) for x in d), default=0.0) < MINIMO:
                continue
            for (abajo, cota0, _), (piso, cota1, _), d0, d1 in zip(niveles, niveles[1:], d, d[1:]):
                hsx = cota1 - cota0
                salida.append(DerivaPiso(cid, caso.nombre, piso, abajo, cota1, hsx, direccion, d1, factor * d1,
                                         factor * (d1 - d0), modelo.coef_deriva * hsx / modelo.rho))
    return salida
