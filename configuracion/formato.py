"""Formato de los números: decimales de cada magnitud (como en Ftool), tablas de consola y nombres."""
from configuracion import unidades

# ---------- Decimales en pantalla, uno por magnitud (personalización base) ----------
DECIMALES_LONGITUD = 3
DECIMALES_SECCION = 1
DECIMALES_DESPLAZAMIENTO = 3
DECIMALES_AREA = 2
DECIMALES_INERCIA = 1
DECIMALES_FUERZA = 2
DECIMALES_MOMENTO = 2
DECIMALES_CARGA_LINEAL = 2
DECIMALES_CARGA_AREA = 2
DECIMALES_ESFUERZO = 2
DECIMALES_PESO_UNITARIO = 2   # magnitud derivada (F/L³): no tiene fila en Configuración
DECIMALES_TABLAS = 3          # tablas de numpy y pandas en la consola (no se configura)

# ---------- Nombres para mostrar resultados ----------
GDL = ["Dx", "Dy", "Dz", "Phix", "Phiy", "Phiz"]       # desplazamientos (consola y CSV)
GDL_PANTALLA = ["Δx", "Δy", "Δz", "φx", "φy", "φz"]    # los mismos, con Δ y φ (interfaz)
FUERZAS = ["Fx", "Fy", "Fz", "Mx", "My", "Mz"]         # ejes globales (cargas, reacciones)
FUERZAS_LOCALES = ["N", "Vy", "Vz", "T", "My", "Mz"]   # ejes locales de barra


# ---------- Fechas y tamaños de archivo (pantalla de inicio) ----------
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")


def hora(momento):
    """'9:41 a. m.' (la hora de 12, como se usa en Panamá)."""
    return f"{momento.hour % 12 or 12}:{momento.minute:02d} {'a. m.' if momento.hour < 12 else 'p. m.'}"


def fecha(momento):
    """'miércoles, 18 de noviembre de 2026, 9:41 a. m.' (un datetime)."""
    return f"{DIAS[momento.weekday()]}, {fecha_corta(momento)}, {hora(momento)}"


def fecha_corta(momento):
    """'21 de noviembre de 2026'."""
    return f"{momento.day} de {MESES[momento.month - 1]} de {momento.year}"


def fecha_relativa(momento, ahora):
    """La de las tarjetas de la pantalla de inicio, corta para que quepa: 'Hoy, 9:41 a. m.', 'Ayer, 4:05 p. m.',
    'Miércoles, 4:05 p. m.' (en la última semana) o '12 de octubre de 2026'."""
    dias = (ahora.date() - momento.date()).days
    if dias == 0:
        return f"Hoy, {hora(momento)}"
    if dias == 1:
        return f"Ayer, {hora(momento)}"
    if 1 < dias < 7:
        return f"{DIAS[momento.weekday()].capitalize()}, {hora(momento)}"
    return fecha_corta(momento)


def tamano_archivo(octetos):
    """'850 B', '12 KB' o '1.4 MB'."""
    if octetos < 1024:
        return f"{octetos} B"
    if octetos < 1024 ** 2:
        return f"{octetos / 1024:.0f} KB"
    return f"{octetos / 1024 ** 2:.1f} MB"


def decimales(magnitud):
    """Decimales vigentes de esa magnitud (lee el valor actual, por si el usuario lo cambió)."""
    return globals()[f"DECIMALES_{magnitud.upper()}"]


def numero(valor, d):
    """Número con d decimales. Evita mostrar "-0.000"."""
    if abs(valor) < 0.5 * 10.0 ** -d:
        valor = 0.0
    return f"{valor:.{d}f}"


def cantidad(valor_interno, magnitud, con_unidad=True):
    """Valor interno convertido a pantalla y con formato: cantidad(2.5, "longitud") -> "2.500 m"."""
    texto = numero(unidades.a_pantalla(valor_interno, magnitud), decimales(magnitud))
    return f"{texto} {unidades.simbolo(magnitud)}" if con_unidad else texto


def compacto(valor_interno, magnitud):
    """Como cantidad(), sin unidad y sin ceros de más (para nombres): 0.30 m en cm -> "30";
    0.255 m -> "25.5"."""
    texto = numero(unidades.a_pantalla(valor_interno, magnitud), decimales(magnitud))
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return "0" if texto in ("-0", "") else texto


def configurar():
    """Salida de la consola en UTF-8 y formato de las tablas de numpy y pandas."""
    import sys

    import numpy as np
    import pandas as pd

    sys.stdout.reconfigure(encoding="utf-8")
    pd.set_option("display.max_columns", None)
    pd.set_option("display.max_rows", None)
    pd.set_option("display.width", 250)
    pd.set_option("display.float_format", f"{{:.{DECIMALES_TABLAS}e}}".format)
    np.set_printoptions(precision=DECIMALES_TABLAS, suppress=True, linewidth=250)
