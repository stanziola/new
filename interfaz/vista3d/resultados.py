"""Dibujo de los resultados del análisis: la deformada y los diagramas N, V, M y T sobre las barras.

- Deformada: cada barra deformada (curva) y los nodos desplazados, en colores.DEFORMADA. El factor
  multiplica los desplazamientos reales (1 = tamaño real): ui.FACTOR_DEFORMADA o, con la escala
  automática, el que hace que el desplazamiento mayor mida ui.FRACCION_DEFORMADA × tamaño del modelo.
  Se puede ver completa ("deformada") o solo con una componente global ("Dx", "Dy" o "Dz": las
  otras dos se dejan en cero), para separar, por ejemplo, el desplazamiento lateral del vertical.
  Los desplazamientos van en ejes GLOBALES, y las fuerzas internas también se ven por plano global.
- Diagramas: el valor a lo largo de cada barra. Con escala 1 (ui.FACTOR_DIAGRAMA), el valor mayor de
  todo el modelo mide ui.FRACCION_DIAGRAMA × tamaño del modelo; con 2, el doble. Momentos y cortantes
  por PLANO GLOBAL (decisión del usuario, 2026-12-06; modelo/analisis.FUERZAS_GLOBALES): "M_YZ" es el
  momento de flexión en el plano Y–Z (alrededor de X), "V_YZ" la cortante en ese plano, y lo mismo en
  X–Z y X–Y. Se dibujan en ese plano (analisis.direccion_global): el momento del lado de la tracción
  (el positivo de una viga queda abajo) y la cortante hacia n × e1 (la positiva de una viga, arriba).
  Una barra perpendicular al plano no tiene ese diagrama. N y T no dependen de los ejes: hacia +z local.
  Relleno en colores.DIAGRAMA_POSITIVO o DIAGRAMA_NEGATIVO según el signo, con borde. Si el signo
  cambia dentro de un tramo, se parte en el cruce por cero.
- Reacciones: en cada apoyo, la flecha de la fuerza resultante (que llega al símbolo del apoyo, no
  al nodo, para que no la tape) y la flecha doble del momento resultante, en colores.REACCION, con
  una etiqueta que lista las componentes que no son cero (Fx, Fy, Fz, Mx, My, Mz en ejes globales).
  Es lo que el apoyo le hace a la estructura.
Los valores vienen de modelo/analisis.py (que usa las fórmulas de calculo/rigidez/diagramas.py).
"""
import numpy as np
import pyvista as pv

from configuracion import colores
from configuracion import interfaz as ui
from interfaz.textos import texto_fuerzas, valor_corto
from interfaz.vista3d.cargas import flechas_en_nodo
from modelo.analisis import deformada_de, direccion_global, fuerzas_en, geometria

DIRECCION = {"N": (2, 1.0), "T": (2, 1.0)}     # N y T no tienen plano propio: hacia +z local (convención)
# Lo que se puede ver de la deformada: completa o una sola componente global (su columna en Dx, Dy, Dz)
DEFORMADAS = {"deformada": None, "Dx": 0, "Dy": 1, "Dz": 2}
NOMBRE_DEFORMADA = {"deformada": "total", "Dx": "Δx", "Dy": "Δy", "Dz": "Δz"}
RUIDO = 1e-9                           # una componente menor que esto × el desplazamiento mayor es cero


def _malla(puntos, triangulos):
    caras = np.hstack([[3, *t] for t in triangulos]) if triangulos else np.array([], dtype=int)
    return pv.PolyData(np.asarray(puntos, dtype=float), caras)


def factor_deformada(mayor, tamano):
    """Cuántas veces se amplifican los desplazamientos reales al dibujarlos.

    mayor: el desplazamiento mayor del modelo (m); tamano: el tamaño del modelo (m)."""
    if ui.DEFORMADA_AUTOMATICA:
        return ui.FRACCION_DEFORMADA * tamano / mayor if mayor > 0 else 1.0
    return ui.FACTOR_DEFORMADA


def _barras(modelo, filtro, con_contexto=False):
    """Las barras que se dibujan: todas, o en una planta o una elevación las de ese plano (y, si se pide, las
    columnas de contexto)."""
    if filtro is None:
        return list(modelo.elementos)
    elegidas = filtro.dibujadas() if con_contexto else filtro.barras
    return [eid for eid in modelo.elementos if eid in elegidas]


def dibujar_deformada(vista, modelo, rc, tamano, componente="deformada", filtro=None):
    """Barras deformadas y nodos desplazados. Devuelve ({"deformada": actor}, factor usado);
    sin desplazamientos, ({}, None).

    componente: "deformada" (completa) o "Dx", "Dy", "Dz": solo esa componente global. Si esa
    componente es cero (frente al desplazamiento mayor del modelo) no se dibuja nada: la escala
    automática amplificaría el ruido numérico hasta que pareciera una deformada.
    filtro: en una planta o una elevación, las barras de ese plano y las columnas de contexto."""
    curvas = [deformada_de(modelo, rc, eid) for eid in _barras(modelo, filtro, con_contexto=True)]
    if not curvas:
        return {}, None
    total = max((np.abs(u).max() for _p, u in curvas), default=0.0)
    columna = DEFORMADAS[componente]
    if columna is not None:
        solo = np.zeros(3)
        solo[columna] = 1.0
        curvas = [(p, u * solo) for p, u in curvas]
    mayor = max((np.abs(u).max() for _p, u in curvas), default=0.0)
    if mayor <= RUIDO * total:
        return {}, None
    escala = factor_deformada(mayor, tamano)
    lineas = [pv.lines_from_points(p + u * escala) for p, u in curvas]
    malla = lineas[0].merge(lineas[1:]) if len(lineas) > 1 else lineas[0]
    actor = vista.add_mesh(malla, color=colores.DEFORMADA, line_width=ui.GROSOR_BARRA, pickable=False,
                           reset_camera=False, name="deformada", render=False)
    actor.SetUseBounds(False)
    return {"deformada": actor}, escala


def direccion_dibujo(modelo, eid, componente):
    """Hacia dónde se dibuja el valor positivo de `componente` en la barra eid (un vector unitario en
    globales), o None si la barra no tiene ese diagrama (es perpendicular a su plano)."""
    if componente in DIRECCION:
        eje, signo = DIRECCION[componente]
        return geometria(modelo, eid)[0][eje] * signo
    return direccion_global(modelo, eid, componente)


def dibujar_diagrama(vista, modelo, rc, componente, tamano, con_valores=True, filtro=None):
    """Diagrama de `componente` ("N", "T" o una fuerza por plano global: "V_YZ"…, "M_YZ"…) en todas las barras (en una planta o
    una elevación, en las de ese plano: filtro). Devuelve (actores, escala): la escala (m de dibujo por
    unidad de fuerza) sirve para el corte del panel Diagrama; 0 si no hay nada que dibujar."""
    series = {}
    for eid in _barras(modelo, filtro):
        if direccion_dibujo(modelo, eid, componente) is None:
            continue                                 # perpendicular al plano: no tiene ese diagrama
        d = fuerzas_en(modelo, rc, eid)
        series[eid] = [(d["x"], d[componente])]
    return _dibujar_series(vista, modelo, series, componente, tamano, con_valores)


def dibujar_envolvente(vista, modelo, env, componente, tamano, con_valores=True, filtro=None):
    """Envolvente de `componente`: en cada barra, la curva de los máximos y la de los mínimos entre
    todas las combinaciones, cada una rellena como un diagrama (positivo y negativo con sus colores).
    Con las etiquetas, el máximo de los máximos y el mínimo de los mínimos de cada barra. Devuelve
    (actores, escala), como dibujar_diagrama. filtro: como en dibujar_diagrama."""
    series = {}
    elegidas = set(_barras(modelo, filtro))
    for eid, d in env.barras.items():
        if eid not in elegidas or direccion_dibujo(modelo, eid, componente) is None:
            continue
        maximo, minimo, _imax, _imin = d[componente]
        series[eid] = [(d["x"], maximo), (d["x"], minimo)]
    return _dibujar_series(vista, modelo, series, componente, tamano, con_valores)


def punto_del_diagrama(modelo, eid, x, valor, componente, escala):
    """(base, tope): el punto del eje de la barra en x y el de la curva del diagrama ahí (con la misma
    escala y el mismo lado que el dibujo)."""
    el = modelo.elementos[eid]
    r, _t, _l = geometria(modelo, eid)
    base = np.asarray(modelo.nodos[el.ni].coords, dtype=float) + r[0] * x
    direccion = direccion_dibujo(modelo, eid, componente)
    return base, base if direccion is None else base + direccion * valor * escala


def _dibujar_series(vista, modelo, series, componente, tamano, con_valores):
    """Dibuja curvas de una fuerza a lo largo de las barras. series: {ID de barra: [(x, valores), ...]}
    (una curva en un diagrama; dos en una envolvente). Todas con la misma escala. Devuelve (actores,
    escala)."""
    mayor = max((np.abs(val).max() for curvas in series.values() for _x, val in curvas), default=0.0)
    if mayor <= 1e-12:
        return {}, 0.0
    escala = ui.FACTOR_DIAGRAMA * ui.FRACCION_DIAGRAMA * tamano / mayor
    pos = {"puntos": [], "tri": []}
    neg = {"puntos": [], "tri": []}
    bordes, etiquetas, lugares = [], [], []

    def triangulo(destino, a, b, c):
        n = len(destino["puntos"])
        destino["puntos"] += [a, b, c]
        destino["tri"].append((n, n + 1, n + 2))

    for eid, x, val in ((eid, x, val) for eid, curvas in series.items() for x, val in curvas):
        el = modelo.elementos[eid]
        r, _t, _l = geometria(modelo, eid)
        pi = np.asarray(modelo.nodos[el.ni].coords, dtype=float)
        base = pi + np.outer(x, r[0])
        tope = base + np.outer(val * escala, direccion_dibujo(modelo, eid, componente))
        for k in range(len(x) - 1):
            v0, v1 = val[k], val[k + 1]
            b0, b1, t0, t1 = base[k], base[k + 1], tope[k], tope[k + 1]
            if v0 * v1 < 0:                                  # cambia de signo: se parte en el cero
                f = v0 / (v0 - v1)
                bc = b0 + (b1 - b0) * f
                triangulo(pos if v0 > 0 else neg, b0, t0, bc)
                triangulo(pos if v1 > 0 else neg, bc, t1, b1)
            else:
                destino = pos if (v0 + v1) >= 0 else neg
                triangulo(destino, b0, t0, t1)
                triangulo(destino, b0, t1, b1)
        bordes.append(pv.lines_from_points(np.vstack([base[0], tope, base[-1]])))
        k = int(np.argmax(np.abs(val)))
        if abs(val[k]) > 1e-9 * mayor:
            etiquetas.append(valor_corto(val[k], componente))
            lugares.append(tope[k])
    actores = {}
    for nombre, grupo, color in (("diagrama_pos", pos, colores.DIAGRAMA_POSITIVO),
                                 ("diagrama_neg", neg, colores.DIAGRAMA_NEGATIVO)):
        if grupo["tri"]:
            actores[nombre] = vista.add_mesh(_malla(grupo["puntos"], grupo["tri"]), color=color, opacity=0.85,
                                             lighting=False, pickable=False, reset_camera=False,
                                             name=nombre, render=False)
    borde = bordes[0].merge(bordes[1:]) if len(bordes) > 1 else bordes[0]
    actores["diagrama_borde"] = vista.add_mesh(borde, color=colores.DIAGRAMA_BORDE, line_width=1,
                                               pickable=False, reset_camera=False, name="diagrama_borde",
                                               render=False)
    for actor in actores.values():
        actor.SetUseBounds(False)
    if con_valores and etiquetas:
        actores["valores_resultados"] = vista.add_point_labels(
            np.array(lugares), etiquetas, font_size=ui.TAMANO_LETRA - 3, text_color=colores.DIAGRAMA_BORDE,
            shape=None, show_points=False, always_visible=True, name="valores_resultados", reset_camera=False)
    return actores, escala


def textos_bandas_dc():
    """Los rangos de las bandas de D/C: "< 0.50", "0.50 – 0.70"… "> 1.00"."""
    limites = colores.DC_LIMITES
    return ([f"< {limites[0]:.2f}"] + [f"{a:.2f} – {b:.2f}" for a, b in zip(limites, limites[1:])]
            + [f"> {limites[-1]:.2f}"])


def dibujar_escala_dc(vista, titulo):
    """La escala de colores del D/C, abajo al centro de la vista, como la de ETABS: un recuadro por banda
    con su rango (colores.colores_dc). Un actor 2D: redibujar lo quita como a lo demás. La letra de VTK no
    tiene φ: el título va sin ella."""
    import vtk
    tabla = vtk.vtkLookupTable()
    tabla.IndexedLookupOn()
    tabla.SetNumberOfTableValues(len(colores.colores_dc()))
    for i, (color, texto) in enumerate(zip(colores.colores_dc(), textos_bandas_dc())):
        tabla.SetTableValue(i, *(c / 255 for c in colores.rgb(color)), 1.0)
        tabla.SetAnnotation(vtk.vtkVariant(i), texto)
    escala = vtk.vtkScalarBarActor()
    escala.SetLookupTable(tabla)
    escala.SetOrientationToHorizontal()
    escala.SetTitle(titulo)
    escala.DrawAnnotationsOn()
    escala.SetDrawTickLabels(False)
    escala.SetAnnotationLeaderPadding(4)
    escala.SetTextPositionToSucceedScalarBar()
    escala.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
    escala.SetPosition(0.25, 0.035)                  # con lugar abajo para los rangos
    escala.SetWidth(0.5)
    escala.SetHeight(0.09)
    escala.SetBarRatio(0.3)
    for propiedad in (escala.GetTitleTextProperty(), escala.GetAnnotationTextProperty()):
        propiedad.SetColor(*(c / 255 for c in colores.rgb(colores.ETIQUETA)))
        propiedad.SetFontFamilyToArial()
        propiedad.ShadowOff()
        propiedad.ItalicOff()
        propiedad.SetFontSize(max(9, ui.TAMANO_LETRA - 2))
    escala.GetTitleTextProperty().BoldOn()
    escala.SetPickable(False)
    vista.add_actor(escala, reset_camera=False, name="escala_dc", pickable=False, render=False)
    return {"escala_dc": escala}


def dibujar_reacciones(vista, modelo, rc, tamano, con_valores=True, filtro=None):
    """Reacciones de los apoyos para los resultados rc (de un caso o de una combinación); en una planta o
    una elevación, las de sus nodos (filtro). Devuelve {"reacciones": actor, "valores_reacciones": actor}
    (si hay)."""
    reacciones = {nid: np.asarray(r, dtype=float) for nid, r in rc.res.reacciones.items()
                  if nid in modelo.nodos and (filtro is None or nid in filtro.nodos)}
    if not reacciones:
        return {}
    largo = ui.TAMANO_CARGA * tamano
    separacion = ui.TAMANO_APOYO * tamano             # la flecha llega al cono o la placa, no al nodo
    # Lo que es ruido numérico frente a la reacción mayor no se dibuja
    minimo_f = 1e-9 * max(np.abs(r[:3]).max() for r in reacciones.values())
    minimo_m = 1e-9 * max(np.abs(r[3:]).max() for r in reacciones.values())
    piezas, etiquetas, posiciones = [], [], []
    for nid, r in reacciones.items():
        texto = texto_fuerzas(r)
        if not texto:
            continue
        p = np.asarray(modelo.nodos[nid].coords, dtype=float)
        lugar = flechas_en_nodo(piezas, p, r, largo, separacion, minimo_f, minimo_m)
        if lugar is not None:
            etiquetas.append(texto)
            posiciones.append(lugar)
    if not piezas:
        return {}
    malla = piezas[0].merge(piezas[1:]) if len(piezas) > 1 else piezas[0]
    actores = {"reacciones": vista.add_mesh(malla, color=colores.REACCION, line_width=ui.GROSOR_FLECHA,
                                            lighting=True, pickable=False, reset_camera=False, name="reacciones",
                                            render=False)}
    actores["reacciones"].SetUseBounds(False)
    if con_valores and etiquetas:
        actores["valores_reacciones"] = vista.add_point_labels(
            np.array(posiciones), etiquetas, font_size=ui.TAMANO_LETRA - 3, text_color=colores.REACCION,
            shape=None, show_points=False, always_visible=True, name="valores_reacciones", reset_camera=False)
    return actores
