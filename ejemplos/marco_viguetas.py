"""Marco transversal de la escuela de la tarea: sótano, 3 pisos de 3.50 m y techo con pendiente, cargado con la
losa de viguetas.

    python -m ejemplos.marco_viguetas     -> imprime el sismo y guarda ejemplos/marco viguetas.json

Geometría (corte de la tarea, 2026-12-08; antes, 2026-12-01, con el techo horizontal, y 2026-11-24, sin el
sótano): N.P.A. −100 (la base), 000, 100 y 200 cada 3.50 m y el techo de lámina sobre **vigas de concreto
inclinadas**: el alero (la cara de arriba de las columnas exteriores) a 14.00 m y la cumbrera 1.12 m más arriba, a
media luz entre las columnas exteriores (y = 5.35 m: pendiente 1.12/5.35 = 20.9 %; el plano dice 20 %), con
**aleros de 1.10 m en horizontal** a cada lado que siguen la misma pendiente (la punta a 13.77 m). La columna del
medio sube hasta la viga inclinada (14.628 m); no hay viga horizontal a 14.00 m. En el plano, "caballete" es la
tapa de lámina de la cumbrera (antes se había tomado como una armadura de acero que no se modelaba). El marco va
en Y, sobre un eje interior que recibe las viguetas (el eje D de la planta, entre los claros de 7.55 y 7.43 m):
salón de 7.70 m y pasillo de 3.00 m. Ancho tributario 7.15/2 + 0.25 + 7.05/2 + 0.25 = 7.60 m (el de
respaldo/VIGAS.sm).

Secciones (2026-12-08, pedido del usuario: "las columnas todas iguales pero las vigas que vayan variando según la
altura, que cumplan, que no sea más de #8 y lo más óptimo"; y después: "como que vigas de 110 cm": ninguna viga
pasa de 75 cm, tampoco la sísmica): COLUMNA y VIGAS, abajo. Hoy (2026-12-08, "coloca las vigas todas como la
más crítica"): columnas de 70 × 70 con 16 #8 y **una sola viga de 60 × 75 en todos los pisos** (−100 a 200, salón
y pasillo), y 25 × 55 en el techo. Desde el 2026-12-10, con acero por partes y cada piso (salón + pasillo) y el
techo (de alero a alero) como **vigas continuas**; y, el mismo día, con el **cortante por capacidad Ve** (Mpr con
1.25fy, §18.6.5) y el apoyo lateral de las barras (§18.6.4.2): 6 #7 abajo, 4 #8 corridas arriba + 2 #8 en cada
apoyo, estribos #4 de 4 ramas (ver VIGA_PISOS). Antes las vigas iban por
nivel (55 × 75 a 60 × 75, 30 × 75 en el 200, pasillos de 60–65) con columnas de 24 #7; con la de 60 × 75 en el
pasillo ya no se cumple ℓn ≥ 4d (§18.6.2.1(a): 2.30 < 2.76 m), que frameS no revisa. Las de antes las buscó un optimizador (búsqueda por coordenadas, unos 5 000 diseños) con el menor
costo, un índice con precios supuestos ($250/m³ de concreto con encofrado y $1.50/kg de acero colocado), que cumple:
- las comprobaciones de vigas del programa, la flecha del techo quebrado (la cumbrera y la punta del alero) y lo
  de pórtico especial que depende solo de la geometría y el acero (ACI 318-19 §18.6.2.1, con ℓn ≥ 4d en el
  pasillo, §18.6.3.1, §18.6.3.2, §18.6.4.4 y §18.6.4.6);
- los nudos (§18.8: cortante, 20db y h/2 de la viga, ℓdh en los exteriores) y el anclaje de las barras de las
  columnas en la viga del techo (§18.8.2.2: ℓdh con gancho y ℓdc recto, con aros a 10 cm en ese nudo; con #8, la
  viga del techo tendría que ser de 55 cm);
- las columnas: P–M con las 13 combinaciones, 1 % ≤ ρ ≤ 6 %, la separación libre de §25.2.3 y columna
  fuerte–viga débil (§18.7.3.2) en los nudos de los pisos, sin los de la base (ver "Columnas"); el techo queda
  exento por §18.7.3.1;
- la viga sísmica a tracción y compresión (§18.13.4.3) y la deriva con Cd = 5.5, Ie = 1.25 y Δa = 0.015·hsx.
Con columnas de 65 × 65 no hay vigas de 75 cm que cumplan la deriva; sin el tope salían vigas de 110 cm con
columnas de 60 × 60, alrededor de 15 % más baratas. Sin el cortante, los aros y la esbeltez de las columnas
(etapa 4).

Columnas (2026-12-08, pedido del usuario: "mejor hazlo como Emilio… 32 #8 me parecen demasiadas"): columna fuerte–viga
débil (§18.7.3.2) se revisa en los nudos de los pisos y **no en los de la base**, como en la hoja de Emilio
(respaldo/Analisis_Estructural_2D_Sotano.xlsm): ahí llega una sola columna, contra la viga sísmica, y su rótula
sobre la cimentación es parte del mecanismo que acepta la regla (lo que ella evita es la rótula en las dos puntas
de las columnas de un piso). Con la base revisada, como estaba antes, hacían falta 32 #8 (ρ = 3.31 %: con 28 #8 el
mínimo queda en 1.17 < 1.2); sin ella, 70 × 70 con 16 #8 (ρ = 1.65 %) da un mínimo de 1.34, D/C P–M de 0.74 y la
misma deriva (el acero no cambia la rigidez). Es el mismo armado de la variante empotrada. Se sigue sumando la
loseta (malla ρ = 0.0018, hf = 10 cm) a Mnb, como pide §18.7.3.2.

Estribos (2026-12-10, con Ve; decisión del usuario: "más ramas"): las vigas de los pisos llevan #4 (fyt = 60 ksi)
de **4 ramas**, que también dan el apoyo lateral de §18.6.4.2 con §25.7.2.3 (esquinas y una barra de por medio,
a 6 in libres o menos y a 14 in entre apoyadas). En los 2h de cada cara del pasillo y de la viga sísmica Vc = 0
(§18.6.5.2: el sismo da más de la mitad del cortante); en el salón no (la gravedad pesa más). El techo sigue con
#3 de 2 ramas (fyt = 40 ksi, FY_ESTRIBO): sus aleros y las vigas de la cumbrera no tienen columna en los dos
extremos (sin el mecanismo de §18.6.5.1) y la del pasillo alcanza. Del 2026-12-08 al 2026-12-10 todas llevaban
2 ramas (pedido del usuario) y §18.6.4.2 quedaba sin cumplir a sabiendas. El cortante de los nudos (§18.8) cambia
menos de 1 % (1.25fy·As de las vigas: 53.6 cm² contra 53.2).

Apoyos (2026-12-02, antes empotrados): articulados en −100, sin modelar las zapatas. Dejan girar la base en el
plano del marco. Como los tres están en una línea, el primero restringe también φy: si no, el marco se vuelca
fuera de su plano (mecanismo). No cambia los resultados.

Base empotrada (2026-12-08, pedido del usuario: "el mismo modelo pero con empotramiento en la base"):
`crear_marco(empotrado=True)` guarda también ejemplos/marco viguetas empotrado.json, con COLUMNA_EMPOTRADO y
VIGAS_EMPOTRADO, que salieron del mismo optimizador y cumplen lo mismo, salvo columna fuerte–viga débil en la
base (igual que ahora en el articulado): ahí la rótula de la columna es parte del mecanismo que busca la regla. Las
columnas siguen en 70 × 70 (16 #8; con 65 × 65 no alcanza el cortante de los nudos); las vigas de los pisos,
desde el 2026-12-08, también una sola de 60 × 75 (VIGA_PISOS_EMPOTRADO); desde el 2026-12-10, con Ve, la misma
del articulado.
El momento de la base pasa a la cimentación, que no se modela (con la base articulada, ninguno).

Viga sísmica: une las columnas en −100, en los dos claros. Con el suelo clase E de antes la pedía el ACI 318-19
§18.13.4.2 (PDF p. 347); con la clase D (la de Emilio, 2026-12-08) ya no es obligatoria, pero se deja: con los
apoyos articulados es la que sujeta la base de las columnas y toma su momento, así que debe cumplir §18.6
(§18.13.3.1, PDF p. 346).

Cargas (respaldo/VIGAS.sm), por metro de viga = q × 7.60 m:
- Carga muerta adicional: qD = 474.30 (baldosas, topping y paredes) + 492 (la vigueta) = 966.30 kgf/m² en
  los pisos 000, 100 y 200 (no hay losa en el modelo: el peso de la vigueta entra aquí), y la del techo,
  lámina + gypsum + carriolas = 0.35 kN/m², por metro de viga inclinada (es por área de techo). El peso propio
  de vigas y columnas lo pone el programa.
- Carga viva (ASCE 7-05 Tabla 4-1, PDF p. 42): 40 psf en los salones; en el pasillo, 100 psf en el primer piso
  (N.P.A. 000) y 80 psf en los de arriba (100 y 200). Viva de techo: 20 psf por proyección horizontal
  (§4.9.1, Ec. 4-2, PDF p. 39): en la viga inclinada, × cos θ por metro de viga.
- Sismo: fuerza lateral equivalente (abajo, `sismo`), con el peso tributario del marco: W de cada nivel = las
  cargas de área más el **peso propio de sus vigas y de la mitad de las columnas** de abajo y de arriba
  (ASCE 7-05 §12.7.2, PDF p. 157: "the total dead load"; decisión del usuario, 2026-12-08: antes faltaba, ≈ 25 %
  de W). El del techo va a 14.00 + 1.12 = 15.12 m (decisión del usuario), que es también hn. La fuerza de cada
  nivel va completa en su primer nodo (y = 0), como en ETABS (decisión del usuario); la del techo, en el alero de
  la columna (14.00 m).
"""
import math
from pathlib import Path

from calculo.diseno.viga import diametro_barra
from modelo import Modelo
from modelo import concreto as cc
from modelo import vigas_continuas
from modelo.archivo import guardar
from modelo.ejes import Nivel, desde_nodos

PSI = 6.894757293168361          # kN/m² por psi
PSF = 0.04788025898033584        # kN/m² por lb/ft²
KGF = 0.00980665                 # kN por kgf
PIE = 0.3048                     # m por ft
PULGADA = 0.0254                 # m por in

# Geometría
Y_EJES = (0.0, 7.70, 10.70)              # salón de 7.70 m y pasillo de 3.00 m
COTAS = (0.0, 3.50, 7.00, 10.50, 14.00)  # N.P.A. −100 (base), 000, 100, 200 y techo (el alero)
NOMBRES_NIVELES = ("N.P.A. -100", "N.P.A. 000", "N.P.A. 100", "N.P.A. 200", "Techo")
ALTURA_CUMBRERA = 1.12                   # la cumbrera, sobre el alero (para la geometría, el peso sísmico y hn)
Y_CUMBRERA = (Y_EJES[0] + Y_EJES[-1]) / 2                 # a media luz entre las columnas exteriores: 5.35 m
ALERO = 1.10                             # largo horizontal de cada alero
PENDIENTE = ALTURA_CUMBRERA / (Y_CUMBRERA - Y_EJES[0])   # 0.2093 (el plano dice 20 %)
COS_TECHO = 1 / math.hypot(1.0, PENDIENTE)               # cos θ, θ = 11.82°
Y_TECHO = (Y_EJES[0] - ALERO, Y_EJES[0], Y_CUMBRERA, Y_EJES[1], Y_EJES[2], Y_EJES[2] + ALERO)
ANCHO_TRIB = (7.15 / 2 + 0.25) + (7.05 / 2 + 0.25)   # 3.825 + 3.775 = 7.60 m

# Cargas de área (kN/m²)
Q_D = (474.3022 + 2400 * 0.205) * KGF     # 966.30 kgf/m²: muerta adicional + vigueta (2.4 tonf/m³ × 0.205 m)
Q_D_TECHO = 0.15 + 0.10 + 0.10           # lámina, gypsum y carriolas
Q_L_SALON = 40 * PSF
Q_L_PASILLO_1 = 100 * PSF                # pasillo del primer piso (N.P.A. 000)
Q_L_PASILLO = 80 * PSF                   # pasillos arriba del primer piso (N.P.A. 100 y 200)
Q_LR = 20 * PSF

# Sismo (ASCE 7-05 cap. 11 y 12 con el REP 2021 cap. 5)
# Ss, S1 y la clase de sitio de la memoria de Emilio (Burunga; respaldo/Memoria_Tecnica_Marco_Sotano.pdf, Tabla 4),
# desde el 2026-12-08 a pedido del usuario. Antes: Ss 0.988, S1 0.42 y clase E (de respaldo/CALCULOS.sm)
SS, S1 = 1.21, 0.41
FA_D = ((0.25, 1.6), (0.50, 1.4), (0.75, 1.2), (1.00, 1.1), (1.25, 1.0))   # Tabla 11.4-1, clase D (PDF p. 144)
FV_D = ((0.1, 2.4), (0.2, 2.0), (0.3, 1.8), (0.4, 1.6), (0.5, 1.5))        # Tabla 11.4-2, clase D (PDF p. 144)
CU = ((0.1, 1.7), (0.15, 1.6), (0.2, 1.5), (0.3, 1.4), (0.4, 1.4))         # Tabla 12.8-1 (con SD1)
# R = 5: el que pidió el profesor (2026-12-01; Tabla 12.2-1, fila 6, pórtico intermedio de concreto). Ojo: con
# SDS = 0.82 y SD1 = 0.43 la escuela queda en categoría D (Tablas 11.6-1 y 11.6-2) y ahí el ASCE 7-05 no permite
# el pórtico intermedio; el modelo sigue como pórtico especial (decisión del usuario: solo cambia R)
R, IE = 5.0, 1.25                        # escuela: ocupación III, Ie = 1.25 (Tabla 11.5-1)
# Cd = 5.5 (decisión del usuario, 2026-12-07, para todo el proyecto): el del pórtico especial; la Tabla 12.2-1
# da 4.5 para R = 5 (pórtico intermedio). Del lado seguro y coherente con el detallado de pórtico especial
CD = 5.5
COEF_DERIVA = 0.015                      # Tabla 12.12-1: ocupación III, "todas las demás" (Δa = 0.015·hsx)
CT, X = 0.016, 0.9                       # Tabla 12.8-2, pórtico de concreto (hn en ft)
TL = 10.0                                # REP 2021 §5.13
TORSION = 1.15                           # el factor de la hoja (torsión accidental, simplificado)
RHO = 1.3                                # CDS D (§12.3.4)

# Secciones. Recubrimiento libre de las vigas 1.5 in (Tabla 20.5.1.3.1); el de las columnas, 1.5 in al aro #4
REC = 1.5 * PULGADA
# fyt de los estribos según la barra (decisión del usuario, 2026-12-08): los #3 son Grado 40 y los #4, Grado 60
FY_ESTRIBO = {3: 40000 * PSI, 4: 60000 * PSI}
# Todas las columnas iguales: lado del cuadrado (m), número de barra y barras por cara (Nx = Ny): 16 #8, ρ = 1.65 %
# (columna fuerte–viga débil sin los nudos de la base, como Emilio: mínimo 1.34 ≥ 1.2; revisando también la base
# harían falta 32 #8, ρ = 3.31 %). Estribos (2026-12-10, etapa 4, modelo/diseno_columna.py): #4 de 4 × 4 ramas a
# 10 cm en la zona confinada lo (la mínima, 70 cm) y a 15 cm afuera; los buscó un script (el más liviano que pasa
# todo en los dos marcos era 3 × 4, un 14 % menos, pero se dejan 4 × 4, simétricos: en el edificio también hay
# vigas en X). Los manda Ve (con el tope de las vigas del nudo) y el confinamiento Ash de §18.7.5.4.
ESTRIBOS_COLUMNA = {"estribo": 4, "s_estribo": 0.10, "s_centro": 0.15, "ramas": 4, "ramas_b": 4}
COLUMNA = {"lado": 0.70, "barra": 8, "por_cara": 5, "estribos": ESTRIBOS_COLUMNA}
# Vigas por nivel y por claro ("salon": y de 0 a 7.70; "pasillo": de 7.70 a 10.70; en el techo, cada lado con su
# alero): los datos de modelo/concreto.crear_seccion_viga sin el material ni el recubrimiento. Estribos en dos zonas:
# s_estribo en los extremos (2h desde cada cara, §18.6.4.4) y s_centro en el resto (≤ d/2, §18.6.4.6). Desde el
# 2026-12-08 (pedido del usuario: "coloca las vigas todas como la más crítica"), una sola sección en todas las vigas
# de los pisos (−100 a 200, salón y pasillo): la de 60 × 75, con el acero de la más exigida; el techo, aparte.
# Desde el 2026-12-10, con el cortante por capacidad Ve (Mpr con 1.25fy, §18.6.5) y el apoyo lateral de las barras
# (§18.6.4.2), por pedido del usuario ("más ramas"): 6 #7 abajo y arriba 4 #8 corridas + 2 #8 en cada apoyo (las
# mismas 6 #8 en la cara), estribos #4 de 4 ramas. En el salón, bastones de 1.15 m desde la cara y estribos a
# 12.5 cm en 2h y 32.5 en el centro; en el pasillo (ℓn = 2.30 m, Ve ≈ 1067 kN con Vc = 0, §18.6.5.2) los bastones
# llegan de cara a cara (en un corte, Vu pasaría de ⅔φVn, §9.7.3.5) y los estribos van a 10 cm en todo el claro.
# Los buscó modelo/armado_viga.buscar_armado (el de la viga más exigida, el 000) y cumplen en los cuatro pisos de
# los dos marcos, con columna fuerte–viga débil en 1.24 (antes: 8 #6 abajo, 3 + 3 #8 arriba y 2 ramas). Desde el
# 2026-12-11, Mpr− del pasillo cuenta las 8 #8 que llegan a cada cara (los bastones de los dos apoyos): Ve
# pasó de 940 a 1067 kN (D/C de cortante 0.99) y columna fuerte–viga débil de 1.33 a 1.24
VIGA_PISOS = dict(b=0.60, h=0.75, n=6, barra=7, n_sup=4, barra_sup=8, bastones_i=2, bastones_j=2, estribo=4,
                  s_estribo=0.125, s_centro=0.325, ramas=4)
VIGA_SALON = dict(VIGA_PISOS, largo_i=1.15, largo_j=1.15)
VIGA_PASILLO = dict(VIGA_PISOS, largo_i=2.30, largo_j=2.30, s_estribo=0.10, s_centro=0.0)
VIGAS = {
    **{nivel: {"salon": VIGA_SALON, "pasillo": VIGA_PASILLO} for nivel in ("N.P.A. -100", "N.P.A. 000", "N.P.A. 100",
                                                                        "N.P.A. 200")},
    # el techo de 25 × 55: con las barras #8 de las columnas, el anclaje en su nudo (§18.8.2.2) pide 55 cm
    "Techo": {"salon": dict(b=0.25, h=0.55, n=2, barra=6, n_sup=2, barra_sup=6, estribo=3,
                            s_estribo=0.11, s_centro=0.24, ramas=2),
              "pasillo": dict(b=0.25, h=0.55, n=2, barra=6, n_sup=2, barra_sup=6, estribo=3,
                              s_estribo=0.11, s_centro=0.24, ramas=2)},
}
# El mismo marco con la base empotrada (2026-12-08, pedido del usuario): las mismas reglas y el mismo optimizador.
# Las columnas no bajan de 70 × 70 (con 65 × 65 no alcanza el cortante de los nudos, §18.8.4, y la deriva queda en
# 0.99), pero llevan 16 #8 (ρ = 1.65 %). Las vigas de los pisos, también aquí una sola sección de 60 × 75
COLUMNA_EMPOTRADO = {"lado": 0.70, "barra": 8, "por_cara": 5, "estribos": ESTRIBOS_COLUMNA}
# (desde el 2026-12-10, con Ve, la misma que la del articulado: es la que pide el cortante por capacidad, que
# depende del acero y no de los apoyos)
VIGA_PISOS_EMPOTRADO = VIGA_PISOS
VIGA_SALON_EMPOTRADO = VIGA_SALON
VIGA_PASILLO_EMPOTRADO = VIGA_PASILLO
VIGAS_EMPOTRADO = {
    **{nivel: {"salon": VIGA_SALON_EMPOTRADO, "pasillo": VIGA_PASILLO_EMPOTRADO}
       for nivel in ("N.P.A. -100", "N.P.A. 000", "N.P.A. 100", "N.P.A. 200")},
    "Techo": {"salon": dict(b=0.25, h=0.55, n=2, barra=6, n_sup=2, barra_sup=6, estribo=3,
                            s_estribo=0.11, s_centro=0.24, ramas=2),
              "pasillo": dict(b=0.25, h=0.55, n=2, barra=6, n_sup=2, barra_sup=6, estribo=3,
                              s_estribo=0.11, s_centro=0.24, ramas=2)},
}


def z_techo(y):
    """Cota de la viga del techo en y (m): 14.00 en las columnas exteriores, 15.12 en la cumbrera, y la misma
    pendiente en los aleros."""
    return COTAS[-1] + ALTURA_CUMBRERA * (1 - abs(y - Y_CUMBRERA) / (Y_CUMBRERA - Y_EJES[0]))


def _interpolar(tabla, x):
    """Interpolación lineal en una tabla [(x, y)…]; fuera de ella, el valor del extremo (notas de las
    Tablas 11.4-1, 11.4-2 y 12.8-1)."""
    if x <= tabla[0][0]:
        return tabla[0][1]
    for (x0, y0), (x1, y1) in zip(tabla, tabla[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return tabla[-1][1]


def sismo(pesos, alturas):
    """Fuerza lateral equivalente (ASCE 7-05 §12.8) para los pesos w (kN) a las alturas h (m) sobre la base.
    Devuelve un diccionario con los pasos (SDS, SD1, Ta, T, Cs, V, k, Cvx y Fx) y las fuerzas del marco
    (Fx × torsión). Es de este ejemplo: el sismo del programa es la etapa 7."""
    fa, fv = _interpolar(FA_D, SS), _interpolar(FV_D, S1)
    sds, sd1 = 2 / 3 * fa * SS, 2 / 3 * fv * S1                       # Ec. 11.4-1 a 11.4-4
    ta = CT * (max(alturas) / PIE) ** X                                # Ec. 12.8-7
    cu = _interpolar(CU, sd1)
    t = cu * ta                                                        # §12.8.2: T ≤ Cu·Ta
    cs = sds / (R / IE)                                                # Ec. 12.8-2
    tope = sd1 / (t * R / IE) if t <= TL else sd1 * TL / (t ** 2 * R / IE)   # Ec. 12.8-3 y 12.8-4
    minimo = max(0.044 * sds * IE, 0.01)                               # REP 2021 §5.2.1
    if S1 >= 0.6:
        minimo = max(minimo, 0.5 * S1 / (R / IE))                      # Ec. 12.8-6
    cs = max(min(cs, tope), minimo)
    w = sum(pesos)
    v = cs * w                                                         # Ec. 12.8-1
    k = 1.0 if t <= 0.5 else 2.0 if t >= 2.5 else 1 + (t - 0.5) / 2   # §12.8.3
    whk = [wi * hi ** k for wi, hi in zip(pesos, alturas)]
    cvx = [x / sum(whk) for x in whk]                                  # Ec. 12.8-12
    fx = [c * v for c in cvx]                                          # Ec. 12.8-11
    return {"Fa": fa, "Fv": fv, "SDS": sds, "SD1": sd1, "Ta": ta, "Cu": cu, "T": t, "Cs": cs,
            "Cs tope": tope, "Cs min": minimo, "W": w, "V": v, "k": k, "Cvx": cvx, "Fx": fx,
            "F marco": [TORSION * f for f in fx], "pesos": list(pesos)}


def alturas_sismo():
    """Las alturas de los pesos sísmicos sobre la base (−100): los pisos 000, 100 y 200 y el techo, en la
    cumbrera (ALTURA_CUMBRERA sobre el alero; decisión del usuario)."""
    return list(COTAS[1:-1]) + [COTAS[-1] + ALTURA_CUMBRERA]


def _nivel(z):
    """Índice en COTAS del nivel más cercano a z (el techo junta el alero, la columna del medio y la cumbrera)."""
    return min(range(len(COTAS)), key=lambda i: abs(COTAS[i] - z))


def pesos_sismicos(m):
    """W de los niveles 000, 100, 200 y techo (kN), ASCE 7-05 §12.7.2 (PDF p. 157: "the total dead load"):
    - las cargas de área por el largo de las vigas del nivel: qD × 7.60 m en los pisos (losa, acabados y
      paredes) y la del techo por el largo inclinado de sus vigas, con los aleros;
    - el peso propio (A·γ·L) de las vigas del nivel y de la mitad de cada columna que llega a él, desde abajo
      y desde arriba.
    La base (−100, con la viga sísmica) no cuenta."""
    pesos = [0.0] * len(COTAS)
    for eid, el in m.elementos.items():
        ni, nj = m.nodos[el.ni], m.nodos[el.nj]
        largo = math.dist(ni.coords, nj.coords)
        peso = m.secciones[el.seccion].a * m.materiales[el.material].gamma * largo
        if m.es_columna(eid):
            pesos[_nivel(ni.z)] += peso / 2
            pesos[_nivel(nj.z)] += peso / 2
        else:
            k = _nivel((ni.z + nj.z) / 2)
            area = 0.0 if k == 0 else (Q_D_TECHO if k == len(COTAS) - 1 else Q_D) * ANCHO_TRIB * largo
            pesos[k] += peso + area
    return pesos[1:]


def datos_sismo(m):
    """El sismo del marco m (con sus secciones): W de cada nivel (pesos_sismicos) a las alturas de
    alturas_sismo."""
    return sismo(pesos_sismicos(m), alturas_sismo())


def crear_marco(columna=None, vigas=None, empotrado=False):
    """El marco con la columna única y las vigas por nivel dadas, articulado en la base o, con empotrado,
    empotrado. Sin columna ni vigas, las de su base: COLUMNA y VIGAS, o COLUMNA_EMPOTRADO y VIGAS_EMPOTRADO."""
    columna = (COLUMNA_EMPOTRADO if empotrado else COLUMNA) if columna is None else columna
    vigas = (VIGAS_EMPOTRADO if empotrado else VIGAS) if vigas is None else vigas
    m = Modelo()
    concreto = cc.crear_material(m, "", fc=4000 * PSI, gamma=2.4 * 9.80665)
    # d de la columna = rec 1.5 in + aro #4 + db/2 (Tabla 20.5.1.3.1)
    lado, barra = columna["lado"], columna["barra"]
    estribos = dict(columna.get("estribos") or {})
    if estribos:
        estribos["acero_estribo"] = cc.acero_para(m, FY_ESTRIBO.get(estribos["estribo"], cc.FY_DEFECTO))
    seccion_columna = cc.crear_seccion(m, concreto, lado, lado, 2.0 * PULGADA + diametro_barra(barra) / 2, barra,
                                       columna["por_cara"], columna["por_cara"], estribos=estribos or None)
    secciones = {}

    def seccion_viga(datos):
        clave = tuple(sorted(datos.items()))
        if clave not in secciones:
            acero_estribo = cc.acero_para(m, FY_ESTRIBO.get(datos["estribo"], cc.FY_DEFECTO))
            secciones[clave] = cc.crear_seccion_viga(m, concreto, rec=REC, acero_estribo=acero_estribo, **datos)
        return secciones[clave]

    pisos = COTAS[:-1]                                                   # −100, 000, 100 y 200
    nodo = {(y, z): m.agregar_nodo(0.0, y, z) for z in pisos for y in Y_EJES}
    techo = {y: m.agregar_nodo(0.0, y, z_techo(y)) for y in Y_TECHO}
    for y in Y_EJES:
        if empotrado:
            m.restringir(nodo[(y, 0.0)])                                 # empotrado en −100
        else:
            m.restringir(nodo[(y, 0.0)], phix=False, phiy=(y == Y_EJES[0]), phiz=False)   # articulado en −100
        for z0, z1 in zip(pisos, pisos[1:]):
            m.agregar_elemento(nodo[(y, z0)], nodo[(y, z1)], concreto, seccion_columna)
        m.agregar_elemento(nodo[(y, pisos[-1])], techo[y], concreto, seccion_columna)   # hasta la viga del techo
    barras = {}                                                          # (nivel, y del nodo de la izquierda)
    for z, nivel in zip(pisos, NOMBRES_NIVELES):                         # la viga sísmica y los pisos
        for y0, y1, tramo in ((Y_EJES[0], Y_EJES[1], "salon"), (Y_EJES[1], Y_EJES[2], "pasillo")):
            barras[(nivel, y0)] = m.agregar_elemento(nodo[(y0, z)], nodo[(y1, z)], concreto,
                                                     seccion_viga(vigas[nivel][tramo]))
    for y0, y1 in zip(Y_TECHO, Y_TECHO[1:]):                             # el techo, de alero a alero
        tramo = "salon" if (y0 + y1) / 2 < Y_EJES[1] else "pasillo"
        barras[("Techo", y0)] = m.agregar_elemento(techo[y0], techo[y1], concreto,
                                                   seccion_viga(vigas["Techo"][tramo]))

    muerta, viva = m.caso_inicial(), m.caso_viva()
    lr = m.agregar_caso("Viva de techo", "Lr")
    sis = m.agregar_caso("Sismo en Y", "E")
    for z, nivel in zip(pisos[1:], NOMBRES_NIVELES[1:-1]):              # pisos 000, 100 y 200
        q_pasillo = Q_L_PASILLO_1 if z == pisos[1] else Q_L_PASILLO
        for y0, q_l in ((Y_EJES[0], Q_L_SALON), (Y_EJES[1], q_pasillo)):
            m.agregar_carga_barra(barras[(nivel, y0)], "uniforme", -Q_D * ANCHO_TRIB, "Z", caso=muerta)
            m.agregar_carga_barra(barras[(nivel, y0)], "uniforme", -q_l * ANCHO_TRIB, "Z", caso=viva)
    for y0 in Y_TECHO[:-1]:                                              # techo: por metro de viga inclinada
        m.agregar_carga_barra(barras[("Techo", y0)], "uniforme", -Q_D_TECHO * ANCHO_TRIB, "Z", caso=muerta)
        m.agregar_carga_barra(barras[("Techo", y0)], "uniforme", -Q_LR * ANCHO_TRIB * COS_TECHO, "Z", caso=lr)

    datos = datos_sismo(m)
    for z, f in zip(pisos[1:], datos["F marco"]):                       # completa, en el primer nodo
        m.cargar(nodo[(Y_EJES[0], z)], fy=f, caso=sis)
    m.cargar(techo[Y_EJES[0]], fy=datos["F marco"][-1], caso=sis)       # la del techo, en el alero

    m.poner_sismo(datos["SDS"], RHO, portico_especial=True, r=R, cd=CD, importancia=IE, coef_deriva=COEF_DERIVA)

    # Vigas continuas (despiece continuo): cada piso, salón y pasillo; el techo, de alero a alero
    for nivel in NOMBRES_NIVELES[:-1]:
        vigas_continuas.unir(m, [barras[(nivel, y)] for y in Y_EJES[:2]])
    vigas_continuas.unir(m, [barras[("Techo", y)] for y in Y_TECHO[:-1]])

    m.ejes = desde_nodos(m)                                              # los ejes, por las columnas
    m.ejes.x[0].nombre = "D"
    m.ejes.niveles = [Nivel(nombre, cota) for nombre, cota in zip(NOMBRES_NIVELES, COTAS)]   # sin la cumbrera
    return m


def imprimir_sismo(m=None):
    m = crear_marco() if m is None else m
    d = datos_sismo(m)
    tonf = 9.80665
    print(f"Fa = {d['Fa']:.4f}  Fv = {d['Fv']:.4f}  SDS = {d['SDS']:.4f}  SD1 = {d['SD1']:.4f}")
    print(f"Ta = {d['Ta']:.4f} s  Cu = {d['Cu']:.2f}  T = {d['T']:.4f} s  k = {d['k']:.4f}")
    print(f"Cs = {d['Cs']:.4f}  (tope {d['Cs tope']:.4f}, mínimo {d['Cs min']:.4f})")
    print(f"R = {R:g}  Ie = {IE:g}  hn = {max(alturas_sismo()):.2f} m")
    print(f"W = {d['W'] / tonf:.3f} tonf  V = {d['V'] / tonf:.3f} tonf")
    for nombre, h, w, c, f, fm in zip(NOMBRES_NIVELES[1:], alturas_sismo(), d["pesos"], d["Cvx"], d["Fx"],
                                      d["F marco"]):
        print(f"{nombre:<11} h = {h:5.2f} m  W = {w / tonf:7.3f} tonf  Cvx = {c:.4f}  Fx = {f / tonf:.3f} tonf  "
              f"Fx·{TORSION} = {fm / tonf:.3f} tonf ({fm:.2f} kN)")
    assert math.isclose(sum(d["Fx"]), d["V"])


if __name__ == "__main__":
    for empotrado, nombre in ((False, "marco viguetas.json"), (True, "marco viguetas empotrado.json")):
        marco = crear_marco(empotrado=empotrado)
        print("Base empotrada" if empotrado else "Base articulada")
        imprimir_sismo(marco)
        ruta = Path(__file__).with_name(nombre)
        guardar(marco, ruta)
        print(f"Guardado: {ruta}\n")
