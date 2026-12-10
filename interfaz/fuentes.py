"""La letra de todo el programa: Outfit (pedido del usuario, 2026-12-10), en Qt, en matplotlib y en VTK.

Outfit es libre (SIL Open Font License 1.1, interfaz/fuentes/OFL.txt): se puede usar, copiar y distribuir con el
programa, con su licencia al lado. Los archivos son los estáticos del proyecto oficial
(github.com/Outfitio/Outfit-Fonts): Regular, Medium, SemiBold y Bold.

- Qt: se registran los archivos (QFontDatabase) y la letra de la aplicación pasa a Outfit, del mismo tamaño que
  la de Windows.
- matplotlib (panel Diagrama, diagramas de interacción): se registran y pasan a ser la familia por defecto.
- Outfit no tiene letras griegas (φ, Δ, ρ…) ni ≤ ≥: Qt y matplotlib las toman de otra letra solas; VTK no, así
  que sus textos no las usan (ya era así: la letra de VTK tampoco las tenía).
- VTK: los textos de pantalla (números, valores, la escala del D/C) usan el archivo (VTK_FONT_FILE): con
  `poner_vtk` en una vtkTextProperty, y todas las etiquetas de pyvista (add_point_labels) lo toman solas
  (instalar_vtk envuelve esa función una vez). Los textos en el plano (burbujas de los ejes, nombres de los
  niveles) salen del contorno de las letras (contornos_texto).
"""
from functools import wraps
from pathlib import Path

CARPETA = Path(__file__).resolve().parent / "fuentes"
FAMILIA = "Outfit"
ARCHIVOS = {"normal": "Outfit-Regular.ttf", "medio": "Outfit-Medium.ttf", "seminegrita": "Outfit-SemiBold.ttf",
            "negrita": "Outfit-Bold.ttf"}


def ruta(peso="normal"):
    """El archivo .ttf de ese peso ("normal", "medio", "seminegrita" o "negrita")."""
    return str(CARPETA / ARCHIVOS[peso])


def disponible():
    return all((CARPETA / a).exists() for a in ARCHIVOS.values())


def instalar(app=None):
    """Pone Outfit en todo: Qt (si se da la aplicación), matplotlib y VTK. Si faltan los archivos, no hace nada
    (queda la letra de Windows)."""
    if not disponible():
        return False
    if app is not None:
        instalar_qt(app)
    instalar_matplotlib()
    instalar_vtk()
    return True


_qt_listo = False


def instalar_qt(app):
    global _qt_listo
    from PySide6.QtGui import QFont, QFontDatabase
    if not _qt_listo:                      # se registran una vez (aplicar_tema se llama otra vez con cada cambio)
        for archivo in ARCHIVOS.values():
            QFontDatabase.addApplicationFont(str(CARPETA / archivo))
        _qt_listo = True
    actual = app.font()
    if actual.family() == FAMILIA:
        return
    letra = QFont(FAMILIA)
    if actual.pointSizeF() > 0:
        letra.setPointSizeF(actual.pointSizeF())
    app.setFont(letra)


_matplotlib_listo = False


def instalar_matplotlib():
    global _matplotlib_listo
    if _matplotlib_listo:
        return
    import matplotlib
    from matplotlib import font_manager
    for archivo in ARCHIVOS.values():
        font_manager.fontManager.addfont(str(CARPETA / archivo))
    # Outfit no tiene las griegas (φ, Δ, ρ…) ni ≤ ≥: esas salen de DejaVu Sans (la de matplotlib), letra por letra
    matplotlib.rcParams["font.family"] = [FAMILIA, "DejaVu Sans"]
    _matplotlib_listo = True


def poner_vtk(propiedad):
    """La vtkTextProperty con Outfit (SemiBold si estaba en negrita)."""
    import vtk
    propiedad.SetFontFamily(vtk.VTK_FONT_FILE)
    propiedad.SetFontFile(ruta("seminegrita" if propiedad.GetBold() else "normal"))
    return propiedad


def poner_en_etiquetas(actor):
    """Outfit en un actor de pyvista.add_point_labels (su texto vive en el vtkPointSetToLabelHierarchy)."""
    try:
        jerarquia = actor.GetMapper().GetInputConnection(0, 0).GetProducer()
        poner_vtk(jerarquia.GetTextProperty())
    except AttributeError:
        pass
    return actor


_vtk_listo = False


def instalar_vtk():
    """Que todas las etiquetas de pyvista (add_point_labels) salgan en Outfit, sin tocar cada lugar que las
    dibuja: se envuelve la función una vez."""
    global _vtk_listo
    if _vtk_listo or not disponible():
        return
    import pyvista as pv
    original = pv.Plotter.add_point_labels

    @wraps(original)
    def con_outfit(self, *args, **kwargs):
        return poner_en_etiquetas(original(self, *args, **kwargs))

    pv.Plotter.add_point_labels = con_outfit
    _vtk_listo = True


def contornos_texto(texto, peso="medio"):
    """Las letras de `texto` en Outfit como malla plana de triángulos (pyvista.PolyData, en z = 0), de 1 de alto de
    mayúscula (la altura de la H) y con su caja centrada en el origen. Sale del contorno de cada letra
    (matplotlib.TextPath) triangulado con sus huecos (vtkContourTriangulator: la A, el 0, el 8...)."""
    import numpy as np
    import pyvista as pv
    import vtk
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    propiedades = FontProperties(fname=ruta(peso))
    alto_h = TextPath((0, 0), "H", size=1.0, prop=propiedades).get_extents().height or 1.0
    poligonos = TextPath((0, 0), texto, size=1.0 / alto_h, prop=propiedades).to_polygons(closed_only=True)
    puntos, lineas = [], []
    for poligono in poligonos:
        p = np.asarray(poligono, dtype=float)
        if len(p) > 1 and np.allclose(p[0], p[-1]):
            p = p[:-1]
        if len(p) < 3:
            continue
        inicio = len(puntos)
        puntos.extend(p)
        n = len(p)
        lineas.append([n + 1, *range(inicio, inicio + n), inicio])
    if not puntos:
        return pv.PolyData()
    xyz = np.column_stack([np.asarray(puntos), np.zeros(len(puntos))])
    contorno = pv.PolyData(xyz, lines=np.hstack(lineas))
    triangulos = vtk.vtkContourTriangulator()
    triangulos.SetInputData(contorno)
    triangulos.Update()
    malla = pv.wrap(triangulos.GetOutput())
    if malla.n_points:
        x0, x1, y0, y1, _z0, _z1 = malla.bounds
        malla.points = malla.points - np.array([(x0 + x1) / 2, (y0 + y1) / 2, 0.0])
    return malla
