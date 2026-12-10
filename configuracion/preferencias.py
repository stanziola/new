"""Preferencias del usuario: lo que cambia en Configuración, guardado aparte de los valores base.

Cómo funciona:
- Los valores base están en los módulos de esta carpeta (colores.py, interfaz.py...).
- Lo que el usuario cambia se guarda en un JSON propio, fuera del proyecto
  (%APPDATA%/Analisis3D/preferencias.json), y al abrir el programa se aplica encima con setattr.
- El código siempre lee el valor en el momento (colores.ELEMENTO, ui.TAMANO_ICONO...), así que ve
  el valor vigente sin hacer nada más.
- Para que algo sea configurable basta agregar una línea a PARAMETROS: el diálogo se arma solo.
- Los valores con unidades (magnitud) se guardan en unidades internas y el diálogo los muestra en
  las de pantalla.
"""
import json
import os
import re
import warnings
from dataclasses import dataclass
from pathlib import Path

from configuracion import colores, formato, interfaz, unidades

ARCHIVO = Path(os.environ.get("APPDATA") or Path.home()) / "Analisis3D" / "preferencias.json"


@dataclass(frozen=True)
class Parametro:
    modulo: object          # módulo donde vive el valor base
    nombre: str             # nombre de la constante en ese módulo
    etiqueta: str           # texto en el diálogo
    tipo: str               # "entero", "real", "bool", "color", "opcion" o "atajo"
    grupo: str              # pestaña del diálogo
    minimo: float = 0
    maximo: float = 1e9
    opciones: tuple = ()    # para "opcion"
    magnitud: str = None    # si tiene unidades ("longitud"...): en el diálogo se convierte
    decimales: int = 2      # para "real"
    depende: str = None     # clave de un parámetro "bool" del que depende (None: siempre activo)
    activo_si: bool = True  # el campo se usa (y se puede editar) solo si ese bool vale esto

    @property
    def clave(self):
        """Nombre en el JSON, por ejemplo "colores.ELEMENTO"."""
        return f"{self.modulo.__name__.rsplit('.', 1)[-1]}.{self.nombre}"

    def valor(self):
        return getattr(self.modulo, self.nombre)

    def poner(self, valor):
        setattr(self.modulo, self.nombre, valor)


P = Parametro
PARAMETROS = [
    # ---------- Unidades (como en Ftool: unidad y decimales por magnitud) ----------
    *[p for m in unidades.UNIDADES for p in (
        P(unidades, m.upper(), unidades.NOMBRES[m], "opcion", "Unidades", opciones=tuple(unidades.UNIDADES[m])),
        P(formato, f"DECIMALES_{m.upper()}", f"Decimales de {unidades.NOMBRES[m].lower()}", "entero",
          "Unidades", 0, 8))],
    # ---------- Ejes de los modelos nuevos (los de cada modelo se editan en Definir → Ejes y niveles) ----------
    P(interfaz, "REJILLA_LINEAS_X", "Ejes en X (A, B, C…)", "entero", "Ejes", 1, 200),
    P(interfaz, "REJILLA_DISTANCIA_X", "Separación entre los ejes en X", "real", "Ejes", 0.001, 1e6,
      magnitud="longitud", decimales=3),
    P(interfaz, "REJILLA_LINEAS_Y", "Ejes en Y (1, 2, 3…)", "entero", "Ejes", 1, 200),
    P(interfaz, "REJILLA_DISTANCIA_Y", "Separación entre los ejes en Y", "real", "Ejes", 0.001, 1e6,
      magnitud="longitud", decimales=3),
    P(interfaz, "REJILLA_LINEAS_Z", "Niveles, contando la Base", "entero", "Ejes", 1, 200),
    P(interfaz, "REJILLA_DISTANCIA_Z", "Altura de cada piso", "real", "Ejes", 0.001, 1e6, magnitud="longitud",
      decimales=3),
    # ---------- Vista ----------
    P(interfaz, "GROSOR_BARRA", "Grosor de los elementos (píxeles)", "entero", "Vista", 1, 20),
    P(interfaz, "TAMANO_NODO", "Tamaño de los nodos (píxeles)", "entero", "Vista", 1, 50),
    P(interfaz, "TAMANO_APOYO", "Tamaño de los apoyos (fracción del modelo)", "real", "Vista", 0.01, 0.3),
    P(interfaz, "TAMANO_CARGA", "Largo de las flechas de carga (fracción del modelo)", "real", "Vista", 0.01, 0.5),
    P(interfaz, "SEPARACION_CARGA", "Separación de las flechas de una carga en una barra (× largo de la flecha)",
      "real", "Vista", 0.2, 3.0),
    P(interfaz, "SEPARACION_CARGA_AREA", "Separación de las flechas de una carga de área (× largo de la flecha)",
      "real", "Vista", 0.3, 5.0),
    P(interfaz, "OPACIDAD_FLECHA_CARGA", "Opacidad de las flechas de carga (0 a 1)", "real", "Vista", 0.05, 1.0),
    P(interfaz, "DEFORMADA_AUTOMATICA", "Escala automática de la deformada", "bool", "Vista"),
    P(interfaz, "FACTOR_DEFORMADA", "Escala de la deformada, si no es automática (× real; 1 = real)", "real",
      "Vista", 0.01, 1e7, depende="interfaz.DEFORMADA_AUTOMATICA", activo_si=False),
    P(interfaz, "FACTOR_DIAGRAMA", "Escala de los diagramas (1 = automática)", "real", "Vista", 0.05, 20),
    P(interfaz, "PULSO_SELECCION", "Lo seleccionado late (animación suave en grises)", "bool", "Vista"),
    P(interfaz, "PERIODO_PULSO_MS", "Duración de cada latido de lo seleccionado (ms)", "entero", "Vista", 300, 6000,
      depende="interfaz.PULSO_SELECCION", activo_si=True),
    # ---------- Interfaz ----------
    P(interfaz, "TAMANO_ICONO", "Íconos de las barras izquierda y Definir (píxeles)", "entero", "Interfaz", 12, 64),
    P(interfaz, "TAMANO_ICONO_INFERIOR", "Íconos de la barra inferior (píxeles)", "entero", "Interfaz", 12, 64),
    P(interfaz, "TAMANO_ICONO_ARBOL", "Íconos del Explorador y de Definir (píxeles)", "entero", "Interfaz", 10, 48),
    P(interfaz, "CUBO_TAMANO", "Tamaño del cubo (fracción del alto de la vista)", "real", "Interfaz", 0.08, 0.5),
    P(interfaz, "CUBO_ANILLO", "Cubo con anillo de giro y flechas", "bool", "Interfaz"),
    P(interfaz, "EJES_TAMANO", "Tamaño de los ejes (fracción del alto de la vista)", "real", "Interfaz", 0.06, 0.4),
    P(interfaz, "ANIM_CAMARA_DURACION_MS", "Duración del giro de la cámara (ms)", "entero", "Interfaz", 0, 3000),
    P(interfaz, "HISTORIAL_MAXIMO", "Pasos para deshacer", "entero", "Interfaz", 1, 500),
    P(interfaz, "ANCHO_PANEL_INTERACCION", "Ancho de Propiedades con la pestaña Interacción (píxeles)", "entero",
      "Interfaz", 300, 2000),
    P(interfaz, "DISTRIBUCION_VISTAS", "Vistas del modelo", "opcion", "Interfaz",
      opciones=("Una", "Dos lado a lado", "Dos arriba y abajo", "Cuatro")),
    P(interfaz, "RECIENTES_MAXIMO", "Proyectos recientes que se recuerdan (sin contar los fijados)", "entero",
      "Interfaz", 5, 200),
    # ---------- Colores del dibujo ----------
    P(colores, "ELEMENTO", "Nodos, elementos y apoyos", "color", "Colores"),
    P(colores, "RESALTADO", "Relacionado con lo seleccionado y bajo el mouse", "color", "Colores"),
    P(colores, "SELECCIONADO", "Seleccionado", "color", "Colores"),
    P(colores, "SIN_ASIGNAR", "Elementos sin material o sección", "color", "Colores"),
    P(colores, "ETIQUETA", "Etiquetas", "color", "Colores"),
    P(colores, "CARGA", "Cargas", "color", "Colores"),
    P(colores, "CORTE", "Corte del panel Diagrama (el punto sobre la barra)", "color", "Colores"),
    P(colores, "REACCION", "Reacciones", "color", "Colores"),
    P(colores, "ACERO", "Acero de refuerzo", "color", "Colores"),
    P(colores, "DEFORMADA", "Deformada", "color", "Colores"),
    P(colores, "DIAGRAMA_POSITIVO", "Diagramas: positivo", "color", "Colores"),
    P(colores, "DIAGRAMA_NEGATIVO", "Diagramas: negativo", "color", "Colores"),
    P(colores, "INTERACCION_SUPERFICIE", "Interacción: superficie 3D", "color", "Colores"),
    P(colores, "INTERACCION_PUNTO", "Interacción: puntos Pu–Mu", "color", "Colores"),
    P(colores, "INTERACCION_ELEGIDO", "Interacción: punto elegido", "color", "Colores"),
    P(colores, "MEDICION", "Medición: cota y marcas de snap", "color", "Colores"),
    P(colores, "DC_1", "Demanda/capacidad: menos de 0.5", "color", "Colores"),
    P(colores, "DC_2", "Demanda/capacidad: 0.5 a 0.7", "color", "Colores"),
    P(colores, "DC_3", "Demanda/capacidad: 0.7 a 0.9", "color", "Colores"),
    P(colores, "DC_4", "Demanda/capacidad: 0.9 a 1.0", "color", "Colores"),
    P(colores, "DC_5", "Demanda/capacidad: más de 1.0 (no cumple)", "color", "Colores"),
    P(colores, "CUMPLE", "Comprobaciones: cumple", "color", "Colores"),
    P(colores, "NO_CUMPLE", "Comprobaciones: no cumple", "color", "Colores"),
    P(colores, "REJILLA", "Ejes: líneas", "color", "Colores"),
    P(colores, "BURBUJA_EJE", "Ejes: burbujas", "color", "Colores"),
    P(colores, "FONDO_VISTA", "Fondo de la vista", "color", "Colores"),
    P(colores, "CUBO_CARA", "Cubo: caras", "color", "Colores"),
    P(colores, "CUBO_RESALTADO", "Cubo: resaltado", "color", "Colores"),
    P(colores, "CUBO_BORDE", "Cubo: bordes", "color", "Colores"),
    # ---------- Colores de la interfaz (grises) ----------
    P(colores, "INTERFAZ_FONDO", "Interfaz: fondo", "color", "Colores"),
    P(colores, "INTERFAZ_TEXTO", "Interfaz: texto", "color", "Colores"),
    P(colores, "INTERFAZ_BORDE", "Interfaz: líneas divisorias", "color", "Colores"),
    P(colores, "INTERFAZ_HOVER", "Interfaz: botón bajo el mouse", "color", "Colores"),
    P(colores, "INTERFAZ_ACTIVO", "Interfaz: botón activo", "color", "Colores"),
    P(colores, "INTERFAZ_ACTIVO_BORDE", "Interfaz: borde del botón activo", "color", "Colores"),
    P(colores, "INTERFAZ_PESTANA_INACTIVA", "Interfaz: pestaña inactiva", "color", "Colores"),
    P(colores, "INTERFAZ_SELECCION", "Interfaz: fila seleccionada", "color", "Colores"),
    P(colores, "INTERFAZ_ENLAZADO", "Interfaz: filas relacionadas", "color", "Colores"),
    P(colores, "ICONO", "Íconos", "color", "Colores"),
    P(colores, "INICIO_BARRA", "Inicio: barra lateral", "color", "Colores"),
    # ---------- Estado: cómo quedó la vista (pedido del usuario, 2026-12-10: al volver a abrir el programa, todo
    # como lo dejó; por ejemplo, sin los números de los nodos). No sale en el diálogo: lo guardan los botones de
    # abajo, sus menús y Ver cada vez que el usuario los cambia. Exportar, Importar y Restablecer lo incluyen ----------
    *[P(interfaz, nombre, etiqueta, "bool", "Estado") for nombre, etiqueta in (
        ("REJILLA_VISIBLE", "Ejes a la vista"),
        ("NIVELES_VISIBLES", "Niveles a la vista (en elevación)"),
        ("SNAP_ACTIVO", "Snap"),
        ("ETIQUETAS_VISIBLES", "Números de nodo"),
        ("NUMEROS_BARRAS_VISIBLES", "Números de barra"),
        ("VALORES_CARGAS_VISIBLES", "Valores de las cargas"),
        ("VALORES_RESULTADOS_VISIBLES", "Valores de los resultados"),
        ("VALORES_REACCIONES_VISIBLES", "Valores de las reacciones"),
        ("EJES_LOCALES_VISIBLES", "Ejes locales de la barra seleccionada"),
        ("SECCION_REAL_VISIBLE", "Sección real"),
        ("CARGAS_VISIBLES", "Cargas"),
        ("CARGAS_BARRAS_VISIBLES", "Cargas en nodos y barras"),
        ("CARGAS_AREAS_VISIBLES", "Cargas de área"),
        ("CARGAS_LOSAS_VISIBLES", "Cargas de las losas a las vigas"),
        ("REACCIONES_VISIBLES", "Reacciones"),
        ("DIAGRAMAS_VISIBLES", "Diagramas de los resultados"),
        ("COLOREAR_DC", "Barras pintadas por demanda/capacidad"),
        ("EXPLORADOR_VISIBLE", "Panel Explorador"),
        ("PROPIEDADES_VISIBLE", "Panel Propiedades"),
        ("DIAGRAMA_VISIBLE", "Panel Diagrama"))],
    P(interfaz, "TRANSPARENCIA", "Transparencia del concreto (%)", "entero", "Estado", 0, 90),
]

_BASE = {p.clave: p.valor() for p in PARAMETROS}     # valores base, tomados al importar
_POR_CLAVE = {p.clave: p for p in PARAMETROS}


def base(parametro):
    """Valor base (el del código) de un parámetro."""
    return _BASE[parametro.clave]


def activo(parametro):
    """True si el parámetro se usa con los valores vigentes: los que dependen de una casilla (por
    ejemplo, la escala fija de la deformada solo cuenta sin la escala automática) quedan inactivos
    mientras esa casilla no tenga el valor que piden."""
    if parametro.depende is None:
        return True
    return bool(_POR_CLAVE[parametro.depende].valor()) == parametro.activo_si


def _valido(p, v):
    """True si v tiene el tipo y el rango que le corresponden al parámetro p."""
    numero = isinstance(v, (int, float)) and not isinstance(v, bool)
    if p.tipo == "bool":
        return isinstance(v, bool)
    if p.tipo == "entero":
        return numero and float(v).is_integer() and p.minimo <= v <= p.maximo
    if p.tipo == "real":
        return numero and p.minimo <= v <= p.maximo
    if p.tipo == "opcion":
        return v in p.opciones
    if p.tipo == "color":
        return isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v) is not None
    if p.tipo == "atajo":
        return isinstance(v, str)
    return False


def _aplicar(datos):
    """Aplica {clave: valor} encima de los valores vigentes. Lo que no corresponde (una clave que ya no existe
    o un valor fuera de su tipo o su rango) se ignora. Devuelve (aplicadas, [claves ignoradas])."""
    aplicadas, ignoradas = 0, []
    for clave, v in datos.items():
        p = _POR_CLAVE.get(clave)
        if p is None or not _valido(p, v):
            ignoradas.append(clave)
            continue
        p.poner(float(v) if p.tipo == "real" else int(v) if p.tipo == "entero" else v)
        aplicadas += 1
    return aplicadas, ignoradas


def cargar(archivo=None):
    """Aplica las preferencias guardadas encima de los valores base. Devuelve cuántas aplicó.

    Un archivo dañado o un valor que no corresponde se ignoran con un aviso: nunca impiden abrir.
    """
    archivo = Path(archivo or ARCHIVO)
    if not archivo.exists():
        return 0
    try:
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        if not isinstance(datos, dict):
            raise ValueError("no es un diccionario")
    except (OSError, ValueError) as e:
        warnings.warn(f"No se pudieron leer las preferencias ({archivo}): {e}. Se usan los valores base.")
        return 0
    aplicadas, ignoradas = _aplicar(datos)
    for clave in ignoradas:
        warnings.warn(f"Preferencia ignorada: {clave} = {datos[clave]!r}")
    return aplicadas


# ---------- Exportar e importar (Configuración → Exportar… e Importar…) ----------
TIPO_EXPORTADO = "configuracion"
VERSION_EXPORTADA = 1


def exportar(archivo):
    """Escribe TODOS los valores vigentes en el archivo, no solo los cambiados: así es una foto completa, que
    deja todo igual aunque en otra versión cambien los valores base. Devuelve cuántos escribió."""
    datos = {"programa": interfaz.NOMBRE_PROGRAMA, "tipo": TIPO_EXPORTADO, "version": VERSION_EXPORTADA,
             "valores": {p.clave: p.valor() for p in PARAMETROS}}
    archivo = Path(archivo)
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(datos["valores"])


def leer_exportado(archivo):
    """Los valores ({clave: valor}) de una configuración exportada, o de un preferencias.json suelto (solo con
    lo cambiado). ValueError si no se puede leer o no es una configuración del programa (un modelo, por
    ejemplo)."""
    try:
        datos = json.loads(Path(archivo).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"No se pudo leer {Path(archivo).name}: {e}") from e
    if isinstance(datos, dict) and datos.get("tipo") == TIPO_EXPORTADO and isinstance(datos.get("valores"), dict):
        return datos["valores"]
    if (isinstance(datos, dict) and datos and all(isinstance(k, str) and "." in k for k in datos)
            and any(k in _POR_CLAVE for k in datos)):
        return datos                                 # un preferencias.json suelto
    raise ValueError(f"{Path(archivo).name} no es una configuración de {interfaz.NOMBRE_PROGRAMA}")


def importar(archivo):
    """Reemplaza la configuración vigente por la del archivo: vuelve a los valores base y aplica los del
    archivo (lo que no sirve en esta versión se ignora). No la guarda: eso lo hace guardar(). Devuelve
    (aplicadas, [claves ignoradas]). Si el archivo no sirve, ValueError y no cambia nada."""
    valores = leer_exportado(archivo)
    restablecer()
    return _aplicar(valores)


def guardar(archivo=None):
    """Guarda solo lo que difiere de los valores base. Devuelve lo guardado."""
    archivo = Path(archivo or ARCHIVO)
    cambios = {p.clave: p.valor() for p in PARAMETROS if p.valor() != _BASE[p.clave]}
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(json.dumps(cambios, indent=2, ensure_ascii=False), encoding="utf-8")
    return cambios


def restablecer():
    """Vuelve todos los parámetros a sus valores base (no borra el archivo: eso lo hace guardar)."""
    for p in PARAMETROS:
        p.poner(_BASE[p.clave])
