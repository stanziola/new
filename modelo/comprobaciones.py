"""Lo común de las comprobaciones de diseño (la vigueta de una losa, las vigas y lo que venga).

No es cálculo: compara los números del cálculo (calculo/diseno/) con sus límites y dice de qué
cláusula del ACI 318-19 sale cada uno (con la página del PDF de docs/codigos/, confirmada con la
skill consultar-normas).

- Valor: un valor de diseño y dónde sale (franja, claro o lugar, caso de viva y combinación).
- Comprobacion: el valor contra su límite, si cumple y su cláusula.
- Lista: la lista de comprobaciones, con agregar(), que decide si cumple con una holgura (que un
  redondeo no haga fallar una igualdad).
"""
from dataclasses import dataclass


@dataclass
class Valor:
    """Un valor de diseño y dónde sale: franja, claro o apoyo, caso de viva y combinación."""
    valor: float = 0.0
    franja: str = ""
    lugar: str = ""                    # "claro 2", "apoyo 3 (cara izquierda)", "cara j"
    caso: str = ""                     # caso de viva
    combinacion: str = ""

    def detalle(self):
        partes = [p for p in (self.franja, self.lugar, self.caso, self.combinacion) if p]
        return " · ".join(partes)


@dataclass
class Comprobacion:
    """Una comprobación: el valor contra el límite, si cumple y de qué cláusula sale.
    cumple: True, False o None (informativa o no evaluada)."""
    grupo: str                         # "Viguetas (§9.8)", "Flexión", "Cortante", "Deflexión"
    nombre: str
    valor: float
    limite: float
    relacion: str                      # "≥" o "≤": valor relacion limite
    magnitud: str                      # para mostrar con unidades: "seccion", "momento", "fuerza", "desplazamiento", ""
    cumple: object
    clausula: str
    detalle: str = ""
    tipo: str = "obligatoria"          # "obligatoria", "recomendada" o "informativa"


# Páginas del PDF del ACI 318-19 (docs/codigos/), por cláusula
PAG = {"9.8.1.2": 153, "9.8.1.3": 153, "9.8.1.4": 153, "9.8.1.5": 153, "9.8.1.6": 153, "9.8.1.7": 153,
       "9.8.3.1": 154, "6.3.2.1": 75, "9.3.1.1": 131, "9.5.1.1": 135, "9.3.3.1": 132, "9.6.1.2": 137,
       "9.6.1.3": 138, "22.5.5.1": 406, "22.5.1.2": 404, "24.2.2": 458, "6.5.2": 76, "9.6.3.1": 138,
       "9.6.3.4": 140, "9.7.6.2.2": 149, "9.4.2.1": 132, "9.4.3.1": 132, "25.2.1": 469, "25.2.2": 469,
       "24.2.3.5": 459, "24.2.3.7": 459, "24.2.4.1.1": 460, "10.5.1.1": 159, "20.2.2.4": 378,
       "9.5.2.1": 135, "9.7.3.3": 143, "9.7.3.5": 144, "9.7.3.8.2": 144, "9.7.3.8.4": 146, "25.4.2.4": 475,
       "18.6.3.1": 303, "18.6.3.2": 303, "18.6.4.1": 304, "18.6.4.4": 304, "18.6.4.6": 305,
       "18.7.5.1": 309, "18.7.5.2": 310, "18.7.5.3": 310, "18.7.5.4": 311, "18.7.5.5": 311, "18.7.6.1.1": 312,
       "18.7.6.2.1": 312, "25.7.2.1": 501, "25.7.2.2": 501, "25.7.2.3": 501, "10.6.2.1": 160, "10.6.2.2": 160,
       "10.7.6.5.2": 165, "22.5.1.11": 405}


def cita(clausula, texto=None):
    """"ACI 318-19 §9.8.1.2 (p. 153)"; con texto (que ya dice sus páginas), ese texto."""
    if texto:
        return f"ACI 318-19 {texto}"
    pag = PAG.get(clausula)
    return f"ACI 318-19 §{clausula}" + (f" (p. {pag})" if pag else "")


class Lista(list):
    """Lista de Comprobacion, en el orden en que se muestran."""

    def agregar(self, grupo, nombre, valor, relacion, limite, magnitud, clausula, detalle="", tipo="obligatoria",
                cumple=None, texto_cita=None):
        """Agrega una comprobación. Si no se dice si cumple, se decide con valor relacion limite (con una
        holgura de 1e-6 del límite); las informativas sin cumple quedan en None (gris)."""
        if cumple is None and tipo != "informativa" and limite is not None and valor is not None:
            holgura = max(1e-9, 1e-6 * abs(limite))
            cumple = bool(valor >= limite - holgura if relacion == "≥" else valor <= limite + holgura)
        self.append(Comprobacion(grupo, nombre, valor, limite, relacion, magnitud, cumple,
                                 cita(clausula, texto_cita), detalle, tipo))
        return self[-1]

    @property
    def fallan(self):
        """Cuántas no cumplen."""
        return sum(1 for x in self if x.cumple is False)
