"""El detalle de una viga para el plano, en PDF (pedido del usuario, 2026-12-10): una hoja A4 horizontal con su
despiece (la elevación con las corridas, los bastones con su largo y los estribos por zona), sus tres secciones
(en la cara de cada apoyo y al centro, con las barras que hay ahí) y la lista del acero.

Se dibuja con los mismos pintores de la pantalla (paneles/despiece.VistaDespiece.dibujar y
paneles/formularios.dibujar_seccion) sobre un QPdfWriter a 96 ppp: así las medidas en "píxeles" de esos dibujos
son las mismas que en pantalla y todo sale vectorial (se imprime nítido a cualquier tamaño). Es un detalle
esquemático (la escala vertical del despiece no es la horizontal) y no lleva los largos necesarios: es lo que
se construye, no la revisión.
"""
from datetime import date

from PySide6.QtCore import QMarginsF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

from configuracion import colores, formato, unidades
from configuracion import interfaz as ui
from modelo import concreto as cc

PPP = 96                               # resolución del PDF: 1 "píxel" de los dibujos = 1/96 in (vectorial igual)
MARGEN = 40                            # px a cada borde de la hoja


def _secciones(c, xi, xj):
    """[(título, Concreto)]: la sección en la cara del apoyo i, al centro y en la cara del apoyo j, con las barras
    que hay en cada lugar (cc.barras_en)."""
    medio = (xi + xj) / 2
    abajo, arriba = cc.barras_en(c, medio, xi, xj)
    return [("En el apoyo i", cc.en_cara(c, "i", xi, xj)), ("Al centro", cc.en_tramo(c, abajo, arriba)),
            ("En el apoyo j", cc.en_cara(c, "j", xi, xj))]


def lineas_acero(c, xi, xj):
    """Las líneas de la lista del acero de la viga c entre sus caras xi y xj (m desde el nodo i)."""
    largo = lambda x: formato.cantidad(x, "longitud")      # noqa: E731
    li, lj, linf = cc.largos_bastones(c, xi, xj)
    lineas = [f"Abajo: {c.nx} #{c.barra} corridas", f"Arriba: {c.n_sup} #{c.barra_sup} corridas"]
    if c.bastones_i:
        lineas.append(f"Bastones arriba en el apoyo i: {c.bastones_i} #{c.barra_sup}, {largo(li)} desde la cara")
    if c.bastones_j:
        lineas.append(f"Bastones arriba en el apoyo j: {c.bastones_j} #{c.barra_sup}, {largo(lj)} desde la cara")
    if c.bastones_inf:
        lineas.append(f"Bastones abajo: {c.bastones_inf} #{c.barra}, {largo(linf)} centrados")
    if c.estribo:
        zonas = cc.zonas_viga(c, xi, xj)
        ramas = f", {c.ramas} ramas" if c.ramas != 2 else ""
        if len(zonas) == 1:
            lineas.append(f"Estribos: E#{c.estribo} @ {formato.cantidad(c.s_estribo, 'seccion')}{ramas}, el primero "
                          "a 5 cm de la cara")
        else:
            lineas.append(f"Estribos: E#{c.estribo}{ramas}, el primero a 5 cm de la cara")
            lineas.append(f"   extremos: @ {formato.cantidad(c.s_estribo, 'seccion')} en "
                          f"{largo(cc.zona_extremo(c))} desde cada cara")
            lineas.append(f"   centro: @ {formato.cantidad(c.s_centro, 'seccion')}")
    else:
        lineas.append("Sin estribos")
    lineas.append(f"Recubrimiento libre: {formato.cantidad(c.recubrimiento, 'seccion')}")
    return lineas


def exportar(ruta, modelo, eid, tramo, archivo=None):
    """Escribe el PDF del detalle de la viga eid en ruta. tramo: el despiece.Tramo de esa viga (su largo, sus
    caras y su Concreto). archivo: el nombre del modelo, para el pie. Devuelve la ruta."""
    from interfaz.fuentes import FAMILIA, disponible
    from interfaz.paneles.despiece import ALTO, VistaDespiece
    from interfaz.paneles.formularios import dibujar_seccion
    from interfaz.textos import nombre
    c = tramo.concreto
    el = modelo.elementos[eid]
    seccion = modelo.secciones.get(el.seccion)
    escritor = QPdfWriter(str(ruta))
    escritor.setResolution(PPP)
    escritor.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape, QMarginsF(0, 0, 0, 0)))
    escritor.setTitle(f"Viga {eid}")
    escritor.setCreator(ui.NOMBRE_PROGRAMA)
    p = QPainter()
    if not p.begin(escritor):                  # el archivo abierto en otro programa, o una carpeta sin permiso
        raise OSError(f"No se puede escribir {ruta}")
    p.setRenderHint(QPainter.Antialiasing)
    ancho = escritor.width()
    alto = escritor.height()
    familia = FAMILIA if disponible() else "Segoe UI"

    def letra(puntos, negrita=False):
        f = QFont(familia)
        f.setPointSizeF(puntos)
        f.setBold(negrita)
        return f

    negro, gris = QColor(colores.INTERFAZ_TEXTO), QColor(colores.INTERFAZ_TEXTO_SECUNDARIO)
    util = ancho - 2 * MARGEN
    # Título y datos
    y = MARGEN
    p.setPen(negro)
    p.setFont(letra(16, True))
    p.drawText(QRectF(MARGEN, y, util, 28), Qt.AlignLeft | Qt.AlignVCenter, f"Viga · Elemento {eid}")
    y += 30
    p.setFont(letra(9))
    p.setPen(gris)
    material = modelo.materiales.get(el.material)
    datos = [f"Nodos {el.ni} – {el.nj}",
             f"L = {formato.cantidad(tramo.largo, 'longitud')}",
             f"ℓn = {formato.cantidad(tramo.xj - tramo.xi, 'longitud')}",
             f"b × h = {formato.compacto(c.b, 'seccion')} × {formato.cantidad(c.h, 'seccion')}",
             f"f'c = {formato.cantidad(c.fc, 'esfuerzo')}",
             f"fy = {formato.cantidad(c.fy, 'esfuerzo')}"]
    if c.estribo:
        datos.append(f"fyt = {formato.cantidad(c.fyt, 'esfuerzo')}")
    p.drawText(QRectF(MARGEN, y, util, 16), Qt.AlignLeft | Qt.AlignVCenter, "   ·   ".join(datos))
    y += 18
    texto_seccion = f"Sección: {nombre(seccion, modelo)}" if seccion is not None else ""
    if material is not None:
        texto_seccion += f"   ·   Material: {nombre(material, modelo)}"
    p.drawText(QRectF(MARGEN, y, util, 16), Qt.AlignLeft | Qt.AlignVCenter, texto_seccion)
    y += 26
    # Despiece
    p.setPen(QPen(QColor(colores.INTERFAZ_BORDE), 1))
    p.drawLine(MARGEN, y - 6, MARGEN + util, y - 6)
    p.setPen(negro)
    p.setFont(letra(11, True))
    p.drawText(QRectF(MARGEN, y, util, 20), Qt.AlignLeft | Qt.AlignVCenter, "Despiece")
    y += 22
    vista = VistaDespiece()
    vista.poner([type(tramo)(tramo.eid, tramo.largo, tramo.xi, tramo.xj, tramo.al_reves, c, None)], eid)
    p.save()
    p.translate(MARGEN, y)
    vista.dibujar(p, util, ALTO, letra(9))
    p.restore()
    y += ALTO + 14
    # Secciones y lista del acero
    p.setPen(QPen(QColor(colores.INTERFAZ_BORDE), 1))
    p.drawLine(MARGEN, y - 6, MARGEN + util, y - 6)
    p.setPen(negro)
    p.setFont(letra(11, True))
    p.drawText(QRectF(MARGEN, y, util, 20), Qt.AlignLeft | Qt.AlignVCenter, "Secciones")
    y += 24
    alto_seccion = alto - MARGEN - 30 - y
    ancho_seccion = min(220.0, alto_seccion)
    x = MARGEN
    for titulo, sc in _secciones(c, tramo.xi, tramo.xj):
        p.setPen(negro)
        p.setFont(letra(9, True))
        abajo, arriba = sc.nx, sc.n_sup
        p.drawText(QRectF(x, y, ancho_seccion, 16), Qt.AlignHCenter | Qt.AlignVCenter, titulo)
        p.setFont(letra(8))
        p.setPen(gris)
        p.drawText(QRectF(x, y + 16, ancho_seccion, 14), Qt.AlignHCenter | Qt.AlignVCenter,
                   f"arriba {arriba} #{c.barra_sup} · abajo {abajo} #{c.barra}")
        p.save()
        p.translate(x, y + 30)
        p.setFont(letra(8))
        dibujar_seccion(p, sc, ancho_seccion, alto_seccion - 30)
        p.restore()
        x += ancho_seccion + 20
    # La lista, a la derecha de las secciones
    p.setPen(negro)
    p.setFont(letra(11, True))
    p.drawText(QRectF(x + 10, y - 24, MARGEN + util - x - 10, 20), Qt.AlignLeft | Qt.AlignVCenter, "Acero")
    p.setFont(letra(9))
    fila = y
    for linea in lineas_acero(c, tramo.xi, tramo.xj):
        p.drawText(QRectF(x + 10, fila, MARGEN + util - x - 10, 16), Qt.AlignLeft | Qt.AlignVCenter, linea)
        fila += 17
    # Pie
    p.setPen(gris)
    p.setFont(letra(8))
    pie = f"{ui.NOMBRE_PROGRAMA} · {date.today().strftime('%d/%m/%Y')}"
    if archivo:
        pie += f" · {archivo}"
    pie += (f" · Unidades: {unidades.simbolo('longitud')}, secciones en {unidades.simbolo('seccion')}"
            " · Despiece esquemático: la escala vertical no es la horizontal")
    p.drawText(QRectF(MARGEN, alto - MARGEN - 16, util, 16), Qt.AlignLeft | Qt.AlignVCenter, pie)
    p.end()
    return ruta
