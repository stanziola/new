"""Proyectos recientes de la pantalla de inicio. Python puro, sin Qt: se puede probar solo.

- La lista vive aparte de los modelos, junto a las preferencias (%APPDATA%/Analisis3D/recientes.json). De
  cada proyecto guarda su ruta, cuándo se abrió por última vez y si está fijado. La fecha de modificación y
  el tamaño no se guardan: se leen del disco al refrescar, así que siempre están al día.
- Un mismo archivo no se repite: las rutas se comparan normalizadas (clave). En Windows, "C:/A/b.json" y
  "c:\\a\\B.JSON" son el mismo archivo.
- Tope: se recuerdan los ui.RECIENTES_MAXIMO más recientes. Los fijados no cuentan para el tope (no se
  pierden) y en la pantalla van primero.
- También guarda cómo se estaba viendo la lista (orden, sentido y vista) para que vuelva igual.
- Las miniaturas (la previsualización 3D limpia de cada modelo) van en la carpeta "previsualizaciones", con el
  nombre sacado de la clave (miniatura): quitar un proyecto de la lista borra también la suya.
- Un archivo dañado no impide abrir el programa: se empieza con la lista vacía y un aviso.
"""
import hashlib
import json
import os
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from configuracion import interfaz as ui
from configuracion import preferencias

ORDENES = ("abierto", "modificado", "nombre", "tamano")   # "Ordenar por": Última apertura, Última modificación...
VISTAS = ("tarjetas", "lista")
VERSION = 1


def archivo_por_defecto():
    """%APPDATA%/Analisis3D/recientes.json (la misma carpeta de las preferencias)."""
    return preferencias.ARCHIVO.parent / "recientes.json"


def clave(ruta):
    """La ruta normalizada (absoluta y, en Windows, en minúsculas y con "\\"): una sola por archivo."""
    return os.path.normcase(os.path.abspath(os.fspath(ruta)))


@dataclass
class Reciente:
    ruta: str                      # como se abrió (así se muestra)
    abierto: datetime              # la última vez que se abrió en el programa
    fijado: bool = False
    # Leído del disco al refrescar (no se guarda): ver leer_disco
    existe: bool = field(default=True, compare=False)
    modificado: datetime | None = field(default=None, compare=False)
    tamano: int | None = field(default=None, compare=False)

    @property
    def nombre(self):
        """El nombre sin la extensión: "losa viguetas"."""
        return Path(self.ruta).stem

    @property
    def carpeta(self):
        return str(Path(self.ruta).parent)

    def leer_disco(self):
        """Pone al día existe, modificado y tamaño (os.stat)."""
        try:
            datos = os.stat(self.ruta)
        except OSError:
            self.existe, self.modificado, self.tamano = False, None, None
        else:
            self.existe = True
            self.modificado = datetime.fromtimestamp(datos.st_mtime)
            self.tamano = datos.st_size
        return self


class Recientes:
    """La lista (el más reciente primero) y cómo se ve. Cada cambio se guarda en el momento."""

    def __init__(self, archivo=None):
        self.archivo = Path(archivo) if archivo else archivo_por_defecto()
        self.lista = []
        self.orden = "abierto"
        self.descendente = True
        self.vista = "tarjetas"

    # ---------- Archivo ----------
    def cargar(self):
        """Lee la lista guardada. Un archivo dañado o una entrada que no sirve se ignoran con un aviso."""
        self.lista = []
        if not self.archivo.exists():
            return self
        try:
            datos = json.loads(self.archivo.read_text(encoding="utf-8"))
            if not isinstance(datos, dict):
                raise ValueError("no es un diccionario")
        except (OSError, ValueError) as e:
            warnings.warn(f"No se pudo leer la lista de recientes ({self.archivo}): {e}. Se empieza vacía.")
            return self
        if datos.get("orden") in ORDENES:
            self.orden = datos["orden"]
        if isinstance(datos.get("descendente"), bool):
            self.descendente = datos["descendente"]
        if datos.get("vista") in VISTAS:
            self.vista = datos["vista"]
        vistas = set()
        for d in datos.get("proyectos", []):
            try:
                r = Reciente(str(d["ruta"]), datetime.fromisoformat(d["abierto"]), bool(d.get("fijado", False)))
            except (KeyError, TypeError, ValueError):
                warnings.warn(f"Proyecto reciente ignorado: {d!r}")
                continue
            if clave(r.ruta) not in vistas:
                vistas.add(clave(r.ruta))
                self.lista.append(r)
        self.lista.sort(key=lambda r: r.abierto, reverse=True)
        self._recortar()
        return self

    def guardar(self):
        """Escribe la lista (primero en un temporal: si algo falla, la anterior queda intacta)."""
        datos = {
            "version": VERSION,
            "orden": self.orden, "descendente": self.descendente, "vista": self.vista,
            "proyectos": [{"ruta": r.ruta, "abierto": r.abierto.isoformat(timespec="seconds"), "fijado": r.fijado}
                          for r in self.lista],
        }
        try:
            self.archivo.parent.mkdir(parents=True, exist_ok=True)
            temporal = self.archivo.with_name(self.archivo.name + ".tmp")
            temporal.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
            temporal.replace(self.archivo)
        except OSError as e:
            warnings.warn(f"No se pudo guardar la lista de recientes ({self.archivo}): {e}")

    # ---------- Cambios ----------
    def registrar(self, ruta, cuando=None):
        """El proyecto se acaba de abrir (o de guardar con otro nombre): va primero, sin repetirse."""
        anterior = self.buscar(ruta)
        if anterior is not None:
            self.lista.remove(anterior)
        self.lista.insert(0, Reciente(os.path.abspath(os.fspath(ruta)), cuando or datetime.now().replace(microsecond=0),
                                      anterior.fijado if anterior else False))
        for quitado in self._recortar():
            self._borrar_miniatura(quitado.ruta)
        self.guardar()

    def quitar(self, ruta):
        """Lo quita de la lista (el archivo no se toca). False si no estaba."""
        r = self.buscar(ruta)
        if r is None:
            return False
        self.lista.remove(r)
        self._borrar_miniatura(r.ruta)
        self.guardar()
        return True

    def fijar(self, ruta, fijado=True):
        r = self.buscar(ruta)
        if r is not None and r.fijado != fijado:
            r.fijado = fijado
            if not fijado:
                for quitado in self._recortar():
                    self._borrar_miniatura(quitado.ruta)
            self.guardar()

    def quitar_inexistentes(self):
        """Quita los que ya no están en el disco (también fijados). Devuelve cuántos quitó."""
        faltan = [r for r in self.lista if not r.leer_disco().existe]
        for r in faltan:
            self.lista.remove(r)
            self._borrar_miniatura(r.ruta)
        if faltan:
            self.guardar()
        return len(faltan)

    def vaciar(self):
        """Quita todos menos los fijados. Devuelve cuántos quitó."""
        quitados = [r for r in self.lista if not r.fijado]
        self.lista = [r for r in self.lista if r.fijado]
        for r in quitados:
            self._borrar_miniatura(r.ruta)
        self.guardar()
        return len(quitados)

    def ver_como(self, orden=None, descendente=None, vista=None):
        """Guarda cómo se está viendo la lista (orden, sentido y vista)."""
        if orden in ORDENES:
            self.orden = orden
        if descendente is not None:
            self.descendente = bool(descendente)
        if vista in VISTAS:
            self.vista = vista
        self.guardar()

    # ---------- Consultas ----------
    def buscar(self, ruta):
        c = clave(ruta)
        return next((r for r in self.lista if clave(r.ruta) == c), None)

    def ultimos(self, n):
        """Los n abiertos más recientemente (Archivo → Abrir reciente)."""
        return sorted(self.lista, key=lambda r: r.abierto, reverse=True)[:n]

    def leer_disco(self):
        for r in self.lista:
            r.leer_disco()
        return self

    def miniatura(self, ruta):
        """Dónde va la previsualización del proyecto: previsualizaciones/<sha1 de la clave>.png."""
        nombre = hashlib.sha1(clave(ruta).encode("utf-8")).hexdigest()
        return self.archivo.parent / "previsualizaciones" / f"{nombre}.png"

    # ---------- Internos ----------
    def _recortar(self):
        """Deja todos los fijados y los ui.RECIENTES_MAXIMO más recientes de los demás. Devuelve los quitados."""
        libres = [r for r in self.lista if not r.fijado]
        sobran = libres[max(0, int(ui.RECIENTES_MAXIMO)):]
        if sobran:
            fuera = {id(r) for r in sobran}
            self.lista = [r for r in self.lista if id(r) not in fuera]
        return sobran

    def _borrar_miniatura(self, ruta):
        try:
            self.miniatura(ruta).unlink(missing_ok=True)
        except OSError:
            pass
