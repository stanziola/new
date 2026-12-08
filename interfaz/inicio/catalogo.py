"""Catálogo de los modelos de ejemplo: la sección Ejemplos de la pantalla de inicio y el menú Nuevo ▾.

Siempre se abren como copia ("Sin título"): Guardar pregunta dónde, así no se sobrescriben los archivos de
ejemplos/ (los .json los generan los scripts de esa carpeta y están en git). Las descripciones resumen las de
CLAUDE.md.
"""
import importlib
from dataclasses import dataclass
from pathlib import Path

CARPETA = Path(__file__).resolve().parents[2] / "ejemplos"


@dataclass(frozen=True)
class Ejemplo:
    nombre: str
    descripcion: str
    archivo: Path            # el .json; o el .py que arma el modelo (es también la clave de su miniatura)
    funcion: str = ""        # "modulo:funcion" si el modelo se arma con código (el pórtico)

    def cargar(self):
        """El modelo, listo para abrir como copia (ValueError u OSError si el archivo no sirve)."""
        if self.funcion:
            modulo, nombre = self.funcion.split(":")
            return getattr(importlib.import_module(modulo), nombre)()
        from modelo import archivo
        modelo, _ = archivo.abrir(self.archivo)
        return modelo


def catalogo():
    """Los ejemplos que existen en ejemplos/, en orden: pórtico, losa, marco y viguetas."""
    lista = [
        Ejemplo("Pórtico de concreto", "5 nodos y 4 barras de concreto, f'c = 4 ksi", CARPETA / "portico.py",
                "ejemplos.portico:crear_portico"),
        Ejemplo("Losa de viguetas", "La planta de la tarea: losa en L sobre vigas de 40 × 60",
                CARPETA / "losa viguetas.json"),
        Ejemplo("Marco con sótano", "Marco en Y de la escuela: sótano, 3 pisos y techo a dos aguas con aleros, viga sísmica, "
                "cargas de las viguetas y sismo (R = 5)",
                CARPETA / "marco viguetas.json"),
        Ejemplo("Marco con sótano, empotrado", "El mismo marco con la base empotrada y sus secciones",
                CARPETA / "marco viguetas empotrado.json"),
    ]
    salon = ("en todos", "en el del medio", "en los extremos", "en el 1 y el 2", "en el 2 y el 3")
    for i, texto in enumerate(salon, 1):
        lista.append(Ejemplo(f"Vigueta del salón, caso {i}", f"3 claros, viva de 40 psf {texto}",
                             CARPETA / f"vigueta salon caso {i}.json"))
    pasillo = ("en los dos", "solo en el 1", "solo en el 2")
    for i, texto in enumerate(pasillo, 1):
        lista.append(Ejemplo(f"Vigueta del pasillo, caso {i}", f"2 claros, viva de 100 psf {texto}",
                             CARPETA / f"vigueta pasillo caso {i}.json"))
    return [e for e in lista if e.archivo.is_file()]
