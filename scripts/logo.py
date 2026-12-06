"""El logo de frameS: este script dibuja sus letras y genera sus archivos. Desde la raíz:
    python -m scripts.logo                         genera los SVG, el ICO y los PNG
    python -m scripts.logo --comparar [img.png]    además lo compara con el original y, con una ruta, guarda la
                                                   superposición (gris: coincide; azul: solo el original; rojo: solo
                                                   el nuevo)
Los archivos del logo no se editan a mano: se cambia una medida aquí y se vuelve a generar.

De dónde sale. Lo generó ChatGPT (gpt-image) el 6 de diciembre de 2026: lo dicen las credenciales de contenido (C2PA)
del PNG, que está en docs/referencias/. No hay ninguna fuente detrás: comparado con 50 letras libres de Google
Fonts, la más parecida coincide en un 83 % y la «f» no se parece a ninguna. Por eso las letras se dibujan aquí, con
las medidas del PNG en sus píxeles (1254 × 1254): cada una es un contorno de rectas horizontales y verticales con
las esquinas redondeadas (arcos de círculo), y los huecos son otros contornos (el SVG los rellena con evenodd).
Al no usar ninguna fuente, no hay licencia de fuente que cumplir; y según las condiciones de uso de OpenAI, lo que
genera es de quien lo pidió.

Lo que cambia respecto del original (decisiones del usuario, diciembre de 2026):
- el travesaño de la f sube a la altura de x, a ras con la r (en el PNG estaba media línea más abajo);
- el negro es neutro, #1a1a1a (el del PNG, #171a22, tira a azul, y la interfaz va en grises);
- el ruido de la IA se empareja: grosores y radios iguales en todas las letras.

Archivos:
- interfaz/logo/frameS.svg        el logo; la S es un hueco de la caja y toma el color del fondo
- interfaz/logo/frameS-icono.svg  la caja con la S blanca: el ícono
- interfaz/logo/frameS.ico        de 16 a 256 px; hasta 32 px, con medidas enteras de píxel (no se ve borroso)
- docs/logo/frameS.png (2048 px de ancho, fondo transparente), frameS-claro.svg (para fondos oscuros) y
  frameS-icono-512.png
"""
import argparse
import math
import struct
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QTransform
from PySide6.QtSvg import QSvgRenderer

RAIZ = Path(__file__).resolve().parent.parent
CARPETA = RAIZ / "interfaz" / "logo"
DOCS = RAIZ / "docs" / "logo"
ORIGINAL = RAIZ / "docs" / "referencias" / "Logotipo minimalista frameS.png"

OSCURO = "#1a1a1a"
CLARO = "#ffffff"

# ---------- Medidas comunes, en píxeles del PNG original ----------
BASE = 688.9            # línea de base: abajo de todas las letras
ALTO_X = 550.6          # arriba de r, a, m y e
ASCENDENTE = 498.0      # arriba de la f
ASTA = 34.0             # trazos verticales
BARRA = 33.0            # trazos horizontales de arriba
BARRA_PANZA = 29.4      # los de las panzas de la a y la e: más delgados, para que entren en la altura de x
R_EXT = 51.0            # esquina de afuera de los arcos (f, r, a, m y e)
R_INT = 20.0            # esquina de adentro
R_TERM = 11.0           # esquinas de las terminales: suaves, no redondas

# ---------- Cada letra (posiciones x en el PNG) ----------
F_IZQ = 104.9
F_FIN_ARRIBA = 224.0            # punta del brazo de arriba
F_FIN_TRAVESANO = 207.9
TRAVESANO = ALTO_X              # arriba del travesaño, a ras con la r. En el PNG estaba en 570.1
R_IZQ = 220.3
R_FIN = 327.7                   # punta del brazo
A_IZQ = 327.9                   # la panza
A_DER = 480.7
A_INICIO = 339.3                # punta de la barra de arriba
A_PANZA = 604.6                 # arriba de la panza
A_R_PANZA = 38.0                # esquinas de la izquierda de la panza
A_R_ABAJO = 46.0                # esquina de abajo a la derecha
A_R_INT = 16.0                  # esquina de adentro, bajo la barra de arriba
A_R_HUECO = (6.0, 12.0)         # esquinas derechas del hueco de la panza (arriba, abajo); la izquierda es redonda
M_IZQ = 497.3
M_DER = 708.1
M_R_MUESCA = 44.0               # esquinas de los dos arcos sobre el asta del medio: la muesca de arriba
E_IZQ = 723.1
E_DER = 869.0
E_OJO = (834.6, 609.9)          # punta derecha del ojo y abajo del ojo (= arriba de la barra del medio)
E_FIN_ABAJO = 864.8             # punta de la barra de abajo
E_R_OJO = 36.0                  # esquina de afuera, abajo a la derecha de la parte de arriba
E_R_OJO_INT = (20.0, 4.0)       # esquinas izquierdas del ojo (arriba, abajo); la derecha es redonda
E_R_BOCA = (3.0, 16.0)          # esquinas de adentro de la boca, a la izquierda (arriba, abajo)

# ---------- La caja y la S ----------
CAJA = (901.9, 474.8, 1174.1, 735.8)
R_CAJA = 48.0
S_BARRA = 31.7
S_HUECO = 29.0
S_ANCHO = 168.7
S_DESFASE = 3.7                 # las curvas son algo más gruesas que las barras: su círculo de adentro se corre
S_ENTRADA = 8.3                 # la punta de arriba queda esta distancia antes del borde derecho de la S

ANCHO_LOGO = CAJA[2] - F_IZQ    # el SVG va de la f al borde de la caja, sin margen
ALTO_LOGO = CAJA[3] - CAJA[1]
ICONO = 256                     # lado del ícono
ANCHO_ICONO = 240               # ancho de la caja en el ícono de 256
TAMANOS_ICO = (16, 20, 24, 32, 40, 48, 64, 128, 256)
NITIDOS = 32                    # hasta este tamaño, el ícono va con medidas enteras de píxel

DERECHA, IZQUIERDA, ARRIBA, ABAJO = (1, 0), (-1, 0), (0, -1), (0, 1)     # en pantalla: y crece hacia abajo


# ---------- Contornos ----------
class Contorno:
    """Un contorno cerrado de rectas y arcos de círculo, que se agrega a un QPainterPath. Cada arco va en Bézier
    cúbicas de 90° o menos (el error es de 0.03 % del radio)."""

    def __init__(self, camino):
        self.camino = camino
        self.vacio = True

    def a(self, x, y):
        """Una recta hasta (x, y) (o el punto de partida)."""
        if self.vacio:
            self.camino.moveTo(x, y)
            self.vacio = False
        elif abs(x - self.camino.currentPosition().x()) > 1e-9 or abs(y - self.camino.currentPosition().y()) > 1e-9:
            self.camino.lineTo(x, y)

    def arco(self, cx, cy, r, a0, a1):
        """Un arco de centro (cx, cy) y radio r, del ángulo a0 al a1 (grados; con y hacia abajo, crecer es girar
        como el reloj)."""
        self.a(cx + r * math.cos(math.radians(a0)), cy + r * math.sin(math.radians(a0)))
        partes = max(1, math.ceil(abs(a1 - a0) / 90 - 1e-9))
        paso = (a1 - a0) / partes
        for i in range(partes):
            t0, t1 = math.radians(a0 + i * paso), math.radians(a0 + (i + 1) * paso)
            k = 4 / 3 * math.tan((t1 - t0) / 4) * r
            x0, y0 = cx + r * math.cos(t0), cy + r * math.sin(t0)
            x3, y3 = cx + r * math.cos(t1), cy + r * math.sin(t1)
            self.camino.cubicTo(x0 - k * math.sin(t0), y0 + k * math.cos(t0),
                                x3 + k * math.sin(t1), y3 - k * math.cos(t1), x3, y3)

    def esquina(self, x, y, r, entra, sale):
        """La esquina (x, y), a la que se llega en la dirección entra y de la que se sale en la dirección sale,
        redondeada con un cuarto de círculo de radio r tangente a los dos lados (r = 0: esquina viva). Sirve igual
        para las de afuera y las de adentro."""
        if r <= 0:
            self.a(x, y)
            return
        (ex, ey), (sx, sy) = entra, sale
        a0 = math.degrees(math.atan2(-sy, -sx))
        giro = 90 if ex * sy - ey * sx > 0 else -90
        self.arco(x - r * ex + r * sx, y - r * ey + r * sy, r, a0, a0 + giro)

    def cerrar(self):
        self.camino.closeSubpath()


def _direccion(dx, dy):
    if abs(dx) > 1e-9 and abs(dy) > 1e-9:
        raise ValueError(f"lado inclinado ({dx}, {dy}): los contornos van con lados horizontales y verticales")
    return (math.copysign(1, dx), 0) if abs(dx) > 1e-9 else (0, math.copysign(1, dy))


def redondeado(camino, vertices):
    """Agrega un contorno de lados horizontales y verticales: [(x, y, r), ...], en orden, cada esquina con su radio.
    Dos esquinas seguidas con r = la mitad del lado entre ellas dan media circunferencia."""
    contorno = Contorno(camino)
    n = len(vertices)
    for i, (x, y, r) in enumerate(vertices):
        xa, ya, ra = vertices[i - 1]
        xs, ys, _ = vertices[(i + 1) % n]
        if r + ra > math.hypot(x - xa, y - ya) + 1e-6:
            raise ValueError(f"las esquinas ({xa}, {ya}) y ({x}, {y}) no caben en su lado")
        contorno.esquina(x, y, r, _direccion(x - xa, y - ya), _direccion(xs - x, ys - y))
    contorno.cerrar()
    return camino


# ---------- Las letras ----------
def letra_f(camino):
    x1 = F_IZQ + ASTA
    hueco = TRAVESANO - (ASCENDENTE + BARRA)            # entre el brazo de arriba y el travesaño
    return redondeado(camino, [
        (F_IZQ, ASCENDENTE, R_EXT), (F_FIN_ARRIBA, ASCENDENTE, R_TERM), (F_FIN_ARRIBA, ASCENDENTE + BARRA, R_TERM),
        (x1, ASCENDENTE + BARRA, min(R_INT, hueco)), (x1, TRAVESANO, 0),
        (F_FIN_TRAVESANO, TRAVESANO, R_TERM), (F_FIN_TRAVESANO, TRAVESANO + BARRA, R_TERM), (x1, TRAVESANO + BARRA, 0),
        (x1, BASE, R_TERM), (F_IZQ, BASE, R_TERM)])


def letra_r(camino):
    x1 = R_IZQ + ASTA
    return redondeado(camino, [
        (R_IZQ, ALTO_X, R_EXT), (R_FIN, ALTO_X, R_TERM), (R_FIN, ALTO_X + BARRA, R_TERM), (x1, ALTO_X + BARRA, R_INT),
        (x1, BASE, R_TERM), (R_IZQ, BASE, R_TERM)])


def letra_a(camino):
    asta = A_DER - ASTA                                  # borde izquierdo del asta
    redondeado(camino, [
        (A_INICIO, ALTO_X, R_TERM), (A_DER, ALTO_X, R_EXT), (A_DER, BASE, A_R_ABAJO), (A_IZQ, BASE, A_R_PANZA),
        (A_IZQ, A_PANZA, A_R_PANZA), (asta, A_PANZA, 4.0), (asta, ALTO_X + BARRA, A_R_INT),
        (A_INICIO, ALTO_X + BARRA, R_TERM)])
    # El hueco de la panza: redondo a la izquierda, con esquinas a la derecha
    arriba, abajo, izq = A_PANZA + BARRA_PANZA, BASE - BARRA_PANZA, A_IZQ + ASTA
    radio = (abajo - arriba) / 2
    return redondeado(camino, [(izq, arriba, radio), (izq, abajo, radio), (asta, abajo, A_R_HUECO[1]),
                               (asta, arriba, A_R_HUECO[0])])


def letra_m(camino):
    medio = (M_IZQ + M_DER) / 2 - ASTA / 2              # borde izquierdo del asta del medio
    abajo_barra = ALTO_X + BARRA
    c = Contorno(camino)
    c.esquina(M_IZQ, BASE, R_TERM, IZQUIERDA, ARRIBA)
    c.esquina(M_IZQ, ALTO_X, R_EXT, ARRIBA, DERECHA)
    # La muesca: la esquina del primer arco y la del segundo, de radio M_R_MUESCA, se cortan sobre el asta del medio
    cx1, cx2, cy = medio + ASTA - M_R_MUESCA, medio + M_R_MUESCA, ALTO_X + M_R_MUESCA
    h = (cx2 - cx1) / 2
    if h <= 0:
        raise ValueError("la muesca de la m necesita M_R_MUESCA > ASTA / 2")
    corte = math.degrees(math.atan2(-math.sqrt(M_R_MUESCA ** 2 - h ** 2), h))
    c.arco(cx1, cy, M_R_MUESCA, -90, corte)
    c.arco(cx2, cy, M_R_MUESCA, -180 - corte, -90)
    c.esquina(M_DER, ALTO_X, R_EXT, DERECHA, ABAJO)
    c.esquina(M_DER, BASE, R_TERM, ABAJO, IZQUIERDA)
    for x in (M_DER - ASTA, medio):                     # cada asta de adentro, de derecha a izquierda
        c.esquina(x, BASE, R_TERM, IZQUIERDA, ARRIBA)
        c.esquina(x, abajo_barra, R_INT, ARRIBA, IZQUIERDA)
        x_izq = medio + ASTA if x != medio else M_IZQ + ASTA
        c.esquina(x_izq, abajo_barra, R_INT, IZQUIERDA, ABAJO)
        c.esquina(x_izq, BASE, R_TERM, ABAJO, IZQUIERDA)
    c.cerrar()
    return camino


def letra_e(camino):
    x1 = E_IZQ + ASTA                                    # borde derecho del asta
    ojo_fin, ojo_abajo = E_OJO
    medio = ojo_abajo + BARRA_PANZA                      # abajo de la barra del medio
    piso = BASE - BARRA_PANZA                            # arriba de la barra de abajo
    redondeado(camino, [
        (E_IZQ, ALTO_X, R_EXT), (E_DER, ALTO_X, R_EXT), (E_DER, medio, E_R_OJO), (x1, medio, E_R_BOCA[0]),
        (x1, piso, E_R_BOCA[1]), (E_FIN_ABAJO, piso, R_TERM), (E_FIN_ABAJO, BASE, R_TERM), (E_IZQ, BASE, R_EXT)])
    # El ojo: esquinas a la izquierda y redondo a la derecha
    alto = ALTO_X + BARRA
    radio = (ojo_abajo - alto) / 2
    return redondeado(camino, [(x1, alto, E_R_OJO_INT[0]), (x1, ojo_abajo, E_R_OJO_INT[1]),
                               (ojo_fin, ojo_abajo, radio), (ojo_fin, alto, radio)])


def forma_S(camino, izq, arriba, ancho, barra, hueco, desfase, entrada, r_term):
    """La S: tres barras y dos curvas. Cada curva es media circunferencia por fuera y otra por dentro, con su
    centro corrido desfase hacia adentro (la curva queda algo más gruesa que las barras)."""
    radio, r = (2 * barra + hueco) / 2, hueco / 2
    der = izq + ancho
    cxi, cyi = izq + radio, arriba + radio                       # curva de la izquierda
    cxd, cyd = der - radio, arriba + barra + hueco + radio       # curva de la derecha
    fin = der - entrada                                          # punta de la barra de arriba
    y1, y4, y5 = arriba + barra, arriba + 2 * barra + 2 * hueco, arriba + 3 * barra + 2 * hueco   # bordes de las barras
    c = Contorno(camino)
    c.a(fin - r_term, arriba)                                    # arriba, junto a la punta de arriba
    c.arco(cxi, cyi, radio, -90, -270)                           # por fuera, a la izquierda, hasta abajo de la barra del medio
    c.arco(cxd - desfase, cyd, r, -90, 90)                       # por dentro, a la derecha
    c.esquina(izq, y4, r_term, IZQUIERDA, ABAJO)                 # la punta de abajo
    c.esquina(izq, y5, r_term, ABAJO, DERECHA)
    c.arco(cxd, cyd, radio, 90, -90)                             # por fuera, a la derecha, hasta arriba de la barra del medio
    c.arco(cxi + desfase, cyi, r, 90, 270)                       # por dentro, a la izquierda
    c.esquina(fin, y1, r_term, DERECHA, ARRIBA)                  # la punta de arriba
    c.esquina(fin, arriba, r_term, ARRIBA, IZQUIERDA)
    c.cerrar()
    return camino


def caja_redondeada(camino, x0, y0, x1, y1, r):
    return redondeado(camino, [(x0, y0, r), (x1, y0, r), (x1, y1, r), (x0, y1, r)])


def S_centrada(camino):
    x0, y0, x1, y1 = CAJA
    alto_s = 3 * S_BARRA + 2 * S_HUECO
    return forma_S(camino, (x0 + x1 - S_ANCHO) / 2, (y0 + y1 - alto_s) / 2, S_ANCHO, S_BARRA, S_HUECO, S_DESFASE,
                   S_ENTRADA, R_TERM)


def logo():
    """Todo el logo en un camino: las letras, la caja y la S como hueco (se rellena con evenodd)."""
    camino = QPainterPath()
    camino.setFillRule(Qt.FillRule.OddEvenFill)
    for letra in (letra_f, letra_r, letra_a, letra_m, letra_e):
        letra(camino)
    caja_redondeada(camino, *CAJA, R_CAJA)
    return S_centrada(camino)


# ---------- SVG ----------
def _n(v):
    texto = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if texto in ("-0", "") else texto


def svg_d(camino):
    """El contorno como el atributo d de un <path> SVG: M, L, C y Z, con 2 decimales."""
    partes = []
    i, total = 0, camino.elementCount()
    tipo = QPainterPath.ElementType
    while i < total:
        e = camino.elementAt(i)
        if e.type == tipo.MoveToElement:
            if partes:
                partes.append("Z")
            partes.append(f"M{_n(e.x)} {_n(e.y)}")
            i += 1
        elif e.type == tipo.LineToElement:
            partes.append(f"L{_n(e.x)} {_n(e.y)}")
            i += 1
        else:                                            # CurveTo y sus dos puntos de control
            c2, p = camino.elementAt(i + 1), camino.elementAt(i + 2)
            partes.append(f"C{_n(e.x)} {_n(e.y)} {_n(c2.x)} {_n(c2.y)} {_n(p.x)} {_n(p.y)}")
            i += 3
    return "".join(partes) + "Z"


def documento(ancho, alto, caminos):
    """Un SVG con sus caminos [(color, QPainterPath)], ya en las coordenadas de su viewBox."""
    lineas = ['<?xml version="1.0" encoding="UTF-8"?>',
              "<!-- frameS. Generado por scripts/logo.py: no se edita a mano (se cambia el script y se vuelve a "
              "generar). -->",
              f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_n(ancho)} {_n(alto)}" '
              f'width="{_n(ancho)}" height="{_n(alto)}">',
              "  <title>frameS</title>"]
    lineas += [f'  <path fill="{color}" fill-rule="evenodd" d="{svg_d(camino)}"/>' for color, camino in caminos]
    lineas.append("</svg>")
    return "\n".join(lineas) + "\n"


def textos():
    """Los tres SVG {nombre: texto}: el logo oscuro, el claro y el ícono."""
    completo = QTransform(1, 0, 0, 1, -F_IZQ, -CAJA[1]).map(logo())
    escala = ANCHO_ICONO / (CAJA[2] - CAJA[0])
    al_icono = QTransform(escala, 0, 0, escala, (ICONO - ANCHO_ICONO) / 2 - CAJA[0] * escala,
                          (ICONO - (CAJA[3] - CAJA[1]) * escala) / 2 - CAJA[1] * escala)
    fondo = al_icono.map(caja_redondeada(QPainterPath(), *CAJA, R_CAJA))
    s = al_icono.map(S_centrada(QPainterPath()))
    return {"frameS.svg": documento(ANCHO_LOGO, ALTO_LOGO, [(OSCURO, completo)]),
            "frameS-claro.svg": documento(ANCHO_LOGO, ALTO_LOGO, [(CLARO, completo)]),
            "frameS-icono.svg": documento(ICONO, ICONO, [(OSCURO, fondo), (CLARO, s)])}


# ---------- Ícono ----------
def icono_entero(n):
    """La caja y la S de un ícono chico (hasta NITIDOS px) con medidas enteras de píxel: los bordes y las barras
    caen justo en la rejilla y no se ven borrosos. Devuelve (caja, S) en píxeles del ícono."""
    ancho_caja, alto_caja = CAJA[2] - CAJA[0], CAJA[3] - CAJA[1]
    margen = round(n * (ICONO - ANCHO_ICONO) / 2 / ICONO)
    ancho = n - 2 * margen
    alto = min((h for h in range(2, n + 1) if (n - h) % 2 == 0),       # centrado justo: misma paridad que n
               key=lambda h: abs(h - ancho * alto_caja / ancho_caja))
    x0, y0 = (n - ancho) // 2, (n - alto) // 2
    escala = ancho / ancho_caja
    objetivo = alto * (3 * S_BARRA + 2 * S_HUECO) / alto_caja

    def costo(bh):
        b, h = bh
        return (abs(3 * b + 2 * h - objetivo) + 0.5 * abs(b - S_BARRA * escala) + 0.5 * abs(h - S_HUECO * escala)
                + (0.6 if (alto - 3 * b - 2 * h) % 2 else 0))
    barra, hueco = min(((b, h) for b in range(1, 9) for h in range(1, 9)), key=costo)
    alto_s = 3 * barra + 2 * hueco
    ancho_s = min((w for w in range(4, ancho + 1) if (ancho - w) % 2 == 0), key=lambda w: abs(w - S_ANCHO * escala))
    s = forma_S(QPainterPath(), x0 + (ancho - ancho_s) // 2, y0 + (alto - alto_s) // 2, ancho_s, barra, hueco, 0,
                round(S_ENTRADA * escala), 0)
    fondo = caja_redondeada(QPainterPath(), x0, y0, x0 + ancho, y0 + alto, max(1, round(R_CAJA * escala)))
    return fondo, s


def imagen_icono(n, svg_icono):
    imagen = QImage(n, n, QImage.Format.Format_ARGB32)
    imagen.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(imagen)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    if n <= NITIDOS:
        fondo, s = icono_entero(n)
        pintor.fillPath(fondo, QColor(OSCURO))
        pintor.fillPath(s, QColor(CLARO))
    else:
        QSvgRenderer(QByteArray(svg_icono.encode())).render(pintor, QRectF(0, 0, n, n))
    pintor.end()
    return imagen


def png(imagen):
    datos = QByteArray()
    buffer = QBuffer(datos)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    imagen.save(buffer, "PNG")
    buffer.close()
    return bytes(datos)


def ico(imagenes):
    """Un .ico con un PNG por tamaño [(n, bytes)]: la cabecera (6 bytes), una entrada de 16 bytes por imagen y
    los PNG (Windows los lee así desde Vista). El ancho y el alto van en un byte: 0 quiere decir 256."""
    cabecera = struct.pack("<HHH", 0, 1, len(imagenes))
    entradas, datos = b"", b""
    inicio = 6 + 16 * len(imagenes)
    for n, contenido in imagenes:
        entradas += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(contenido), inicio + len(datos))
        datos += contenido
    return cabecera + entradas + datos


def leer_ico(contenido):
    """Las imágenes de un .ico como el que escribe ico(): [(n, bytes del PNG)], en el orden de su cabecera."""
    cuantos = struct.unpack_from("<H", contenido, 4)[0]
    imagenes = []
    for i in range(cuantos):
        n, _, _, _, _, _, largo, inicio = struct.unpack_from("<BBBBHHII", contenido, 6 + 16 * i)
        imagenes.append((n or 256, contenido[inicio:inicio + largo]))
    return imagenes


def render(svg, ancho, alto):
    imagen = QImage(ancho, alto, QImage.Format.Format_ARGB32)
    imagen.fill(Qt.GlobalColor.transparent)
    pintor = QPainter(imagen)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(pintor, QRectF(0, 0, ancho, alto))
    pintor.end()
    return imagen


# ---------- Generar ----------
def generar():
    """Escribe todos los archivos del logo. Devuelve sus rutas."""
    CARPETA.mkdir(exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    svgs = textos()
    rutas = []
    for nombre, carpeta in (("frameS.svg", CARPETA), ("frameS-icono.svg", CARPETA), ("frameS-claro.svg", DOCS)):
        ruta = carpeta / nombre
        ruta.write_bytes(svgs[nombre].encode("utf-8"))      # en bytes: con \n, igual en cualquier sistema
        rutas.append(ruta)
    ruta = CARPETA / "frameS.ico"
    ruta.write_bytes(ico([(n, png(imagen_icono(n, svgs["frameS-icono.svg"]))) for n in TAMANOS_ICO]))
    rutas.append(ruta)
    ancho = 2048
    ruta = DOCS / "frameS.png"
    render(svgs["frameS.svg"], ancho, round(ancho * ALTO_LOGO / ANCHO_LOGO)).save(str(ruta))
    rutas.append(ruta)
    ruta = DOCS / "frameS-icono-512.png"
    render(svgs["frameS-icono.svg"], 512, 512).save(str(ruta))
    rutas.append(ruta)
    return rutas


# ---------- Comparar con el original ----------
VENTANAS = {        # dónde está cada letra en el PNG: rectángulos (x0, y0, x1, y1) que no se pisan
    "f": [(95, 490, 216, 700), (216, 490, 232, 545)],
    "f sin el travesaño": [(95, 490, 139, 700), (139, 490, 216, 545), (139, 610, 216, 700), (216, 490, 232, 545)],
    "r": [(216, 545, 334, 600), (216, 600, 300, 700)],
    "a": [(334, 545, 490, 600), (300, 600, 490, 700)],
    "m": [(488, 545, 716, 700)],
    "e": [(716, 545, 880, 700)],
    "caja y S": [(895, 468, 1180, 742)],
}


def _gris(imagen):
    imagen = imagen.convertToFormat(QImage.Format.Format_Grayscale8)
    ancho, alto = imagen.width(), imagen.height()
    return np.frombuffer(imagen.constBits(), np.uint8).reshape(alto, imagen.bytesPerLine())[:, :ancho].copy()


def coincidencias():
    """Dibuja el SVG nuevo sobre el PNG original. Devuelve cuánto coincide cada letra {nombre: intersección / unión}
    y las dos siluetas (original, nueva), en arreglos de True donde hay tinta."""
    original = QImage(str(ORIGINAL))
    if original.isNull():
        raise FileNotFoundError(f"No se encontró el original: {ORIGINAL}")
    ref = _gris(original) < 140                          # 140: a mitad entre el fondo (254) y la tinta (26)
    nuevo = QImage(original.width(), original.height(), QImage.Format.Format_ARGB32)
    nuevo.fill(Qt.GlobalColor.white)
    pintor = QPainter(nuevo)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(textos()["frameS.svg"].encode())).render(
        pintor, QRectF(F_IZQ, CAJA[1], ANCHO_LOGO, ALTO_LOGO))
    pintor.end()
    mio = _gris(nuevo) < 128
    resultado = {}
    for nombre, rectangulos in VENTANAS.items():
        zona = np.zeros_like(ref)
        for x0, y0, x1, y1 in rectangulos:
            zona[y0:y1, x0:x1] = True
        union = ((ref | mio) & zona).sum()
        resultado[nombre] = ((ref & mio) & zona).sum() / union if union else 1.0
    return resultado, ref, mio


def comparar(destino=None):
    """Imprime cuánto coincide cada letra con el original y, con destino, guarda la superposición."""
    resultado, ref, mio = coincidencias()
    print("Coincidencia con el original (intersección / unión):")
    for nombre, valor in resultado.items():
        print(f"  {nombre:20s} {valor:.1%}")
    if destino:
        color = np.full(ref.shape + (3,), 255, np.uint8)
        color[ref & mio] = (60, 60, 60)
        color[ref & ~mio] = (70, 130, 255)
        color[~ref & mio] = (230, 60, 60)
        alto, ancho = ref.shape
        QImage(color.tobytes(), ancho, alto, 3 * ancho, QImage.Format.Format_RGB888).save(str(destino))
        print(f"Superposición: {destino}")
    return resultado


def main():
    parser = argparse.ArgumentParser(description="Genera el logo de frameS (SVG, ICO y PNG).")
    parser.add_argument("--comparar", nargs="?", const="", default=None, metavar="IMAGEN",
                        help="compararlo con el PNG original y, con una ruta, guardar la superposición")
    argumentos = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")                          # los ✓, también con la salida a un archivo
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841 (QPainter y QSvgRenderer la piden)
    for ruta in generar():
        print("✓", ruta.relative_to(RAIZ))
    if argumentos.comparar is not None:
        comparar(argumentos.comparar or None)


if __name__ == "__main__":
    main()
