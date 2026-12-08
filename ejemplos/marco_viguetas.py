"""Marco transversal de la escuela de la tarea: sótano y 3 pisos de 3.50 m, cargado con la losa de viguetas.

    python -m ejemplos.marco_viguetas     -> imprime el sismo y guarda ejemplos/marco viguetas.json

Geometría (elevación de la tarea, 2026-12-01; antes, 2026-11-24, sin el sótano): N.P.A. −100 (la base), 000,
100 y 200 cada 3.50 m y las vigas del techo a 14.00 m; el caballete de acero del techo de lámina sube 1.12 m más
(no se modela: sus cargas van a las vigas del techo). El marco va en Y, sobre un eje interior que recibe las
viguetas (el eje D de la planta, entre los claros de 7.55 y 7.43 m): salón de 7.70 m y pasillo de 3.00 m. Ancho
tributario 7.15/2 + 0.25 + 7.05/2 + 0.25 = 7.60 m (el de respaldo/VIGAS.sm). Vigas de 40 × 70 (la de
respaldo/VIGAS.sm, 2026-12-03; antes 45 × 70, 50 × 65 y 40 × 60).

Columnas (2026-12-07, pedido del usuario: "busca la mejor configuración y haz que cumpla", con barras #8 como
máximo, una sección para todas y la base articulada que él decidió): **70 × 70 con 16 #8** (5 por cara, ρ = 1.65 %),
la más chica que cumple a la vez:
- la deriva con Cd = 5.5, Ie = 1.25 y Δa = 0.015·hsx/ρ = 40.4 mm (modelo/deriva.py): Δ/(Δa/ρ) máx 0.94, en el
  primer piso; 65 × 65 da 1.008 y 60 × 60, 1.10;
- P–M con las 13 combinaciones (D/C máx 0.53) y 1 % ≤ ρ ≤ 6 % (ACI 318-19 §18.7.4.1, PDF p. 308);
- columna fuerte–viga débil (§18.7.3.2, p. 308) en los nudos con columna arriba y abajo, con la Pu de las
  combinaciones con sismo que da el menor Mnc: ΣMnc ≥ 1.12·(6/5)ΣMnb (con 12 #8, 0.87: no);
- la separación libre de §25.2.3 (p. 469: 11.8 cm ≥ 1.5 in) y hx ≤ 14 in (§18.7.5.2(e)); como Pu < 0.3·Ag·f'c,
  no hace falta apoyar cada barra (§18.7.5.2(f), p. 310).
Con la base empotrada bastaría 60 × 60 con 20 #8, pero la base es articulada (sin zapatas que tomen el momento).
Antes: 50 × 50 con 20 #8 y con 12 #10 (cumplían P–M, pero no la deriva ni §18.7.3.2) y 40 × 40. Sin revisar el
cortante, los aros ni la esbeltez (etapa 4).

Apoyos (2026-12-02, antes empotrados): articulados en −100, sin modelar las zapatas. Dejan girar la base en el
plano del marco. Como los tres están en una línea, el primero restringe también φy: si no, el marco se vuelca
fuera de su plano (mecanismo). No cambia los resultados.

Viga sísmica: une las columnas en −100, en los dos claros. La pide el ACI 318-19 §18.13.4.2 (categoría D sobre
suelo clase E, PDF p. 347). Con los apoyos articulados es la que sujeta la base de las columnas y toma su momento,
así que debe cumplir §18.6 (§18.13.3.1, PDF p. 346): 40 × 60 con 4 #8 arriba, 4 #8 abajo y estribos #4 a 10 cm
(antes 40 × 50 con 2 #6, cuando la base empotrada la dejaba solo con su peso).

Cargas (respaldo/VIGAS.sm), por metro de viga = q × 7.60 m:
- Carga muerta adicional: qD = 474.30 (baldosas, topping y paredes) + 492 (la vigueta) = 966.30 kgf/m² en
  los pisos 000, 100 y 200 (no hay losa en el modelo: el peso de la vigueta entra aquí), y la del techo,
  lámina + gypsum + carriolas = 0.35 kN/m². El peso propio de vigas y columnas lo pone el programa.
- Carga viva (ASCE 7-05 Tabla 4-1, PDF p. 42): 40 psf en los salones; en el pasillo, 100 psf en el primer piso
  (N.P.A. 000) y 80 psf en los de arriba (100 y 200). Viva de techo: 20 psf.
- Sismo: fuerza lateral equivalente (abajo, `sismo`), con el peso tributario del marco. El del techo va a
  14.00 + 1.12 = 15.12 m (el techo está 1.12 m sobre la última losa, decisión del usuario), que es también hn.
  La fuerza de cada nivel va completa en su primer nodo (y = 0), como en ETABS (decisión del usuario); la del
  techo, en el nodo de arriba de la columna (14.00 m), porque el caballete no tiene nodos.
"""
import math
from pathlib import Path

from modelo import Modelo
from modelo import concreto as cc
from modelo.archivo import guardar
from modelo.ejes import desde_nodos

PSI = 6.894757293168361          # kN/m² por psi
PSF = 0.04788025898033584        # kN/m² por lb/ft²
KGF = 0.00980665                 # kN por kgf
PIE = 0.3048                     # m por ft

# Geometría
Y_EJES = (0.0, 7.70, 10.70)              # salón de 7.70 m y pasillo de 3.00 m
COTAS = (0.0, 3.50, 7.00, 10.50, 14.00)  # N.P.A. −100 (base), 000, 100, 200 y techo
NOMBRES_NIVELES = ("N.P.A. -100", "N.P.A. 000", "N.P.A. 100", "N.P.A. 200", "Techo")
ALTURA_CABALLETE = 1.12                  # el techo de lámina, sobre la última losa (para el peso sísmico y hn)
ANCHO_TRIB = (7.15 / 2 + 0.25) + (7.05 / 2 + 0.25)   # 3.825 + 3.775 = 7.60 m

# Cargas de área (kN/m²)
Q_D = (474.3022 + 2400 * 0.205) * KGF     # 966.30 kgf/m²: muerta adicional + vigueta (2.4 tonf/m³ × 0.205 m)
Q_D_TECHO = 0.15 + 0.10 + 0.10           # lámina, gypsum y carriolas
Q_L_SALON = 40 * PSF
Q_L_PASILLO_1 = 100 * PSF                # pasillo del primer piso (N.P.A. 000)
Q_L_PASILLO = 80 * PSF                   # pasillos arriba del primer piso (N.P.A. 100 y 200)
Q_LR = 20 * PSF

# Sismo (ASCE 7-05 cap. 11 y 12 con el REP 2021 cap. 5)
SS, S1 = 0.988, 0.42                     # los de respaldo/CALCULOS.sm
FA_E = ((0.25, 2.5), (0.50, 1.7), (0.75, 1.2), (1.00, 0.9), (1.25, 0.9))   # Tabla 11.4-1, clase E
FV_E = ((0.1, 3.5), (0.2, 3.2), (0.3, 2.8), (0.4, 2.4), (0.5, 2.4))        # Tabla 11.4-2, clase E
CU = ((0.1, 1.7), (0.15, 1.6), (0.2, 1.5), (0.3, 1.4), (0.4, 1.4))         # Tabla 12.8-1 (con SD1)
# R = 5: el que pidió el profesor (2026-12-01; Tabla 12.2-1, fila 6, pórtico intermedio de concreto). Ojo: con
# SDS = 0.60 y SD1 = 0.67 la escuela queda en categoría D (Tablas 11.6-1 y 11.6-2) y ahí el ASCE 7-05 no permite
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
    fa, fv = _interpolar(FA_E, SS), _interpolar(FV_E, S1)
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
            "F marco": [TORSION * f for f in fx]}


def alturas_sismo():
    """Las alturas de los pesos sísmicos sobre la base (−100): los pisos 000, 100 y 200 y el techo, que está
    ALTURA_CABALLETE sobre la última losa."""
    return list(COTAS[1:-1]) + [COTAS[-1] + ALTURA_CABALLETE]


def datos_sismo():
    """El sismo del marco: W de cada nivel = q × ancho tributario × largo del marco (ASCE 7-05 §12.7.2; la qD
    ya trae las paredes), con qD en los pisos 000, 100 y 200 y la del techo arriba."""
    largo = Y_EJES[-1] - Y_EJES[0]
    pesos = [q * ANCHO_TRIB * largo for q in (Q_D, Q_D, Q_D, Q_D_TECHO)]
    return sismo(pesos, alturas_sismo())


def crear_marco():
    m = Modelo()
    concreto = cc.crear_material(m, "", fc=4000 * PSI, gamma=2.4 * 9.80665)
    # Columnas de 70 × 70 con 16 #8 (Nx = Ny = 5); d = rec 1.5 in + aro #4 + #8/2 = 6.35 cm (Tabla 20.5.1.3.1)
    columna = cc.crear_seccion(m, concreto, 0.70, 0.70, (1.5 + 0.5 + 1.0 / 2) * 0.0254, 8, 5, 5)
    # Las vigas de respaldo/VIGAS.sm: 40 × 70, rec 1.5 in, 5 #8 abajo, 8 #8 arriba en dos capas (6 corridas) y
    # estribos #4, a 13 cm en el salón (2 ramas) y a 11 cm en el pasillo (3 ramas, 2026-12-07: con 2, la del piso
    # 000 no cumple la distancia entre ramas a lo ancho de la Tabla 9.7.6.2.2)
    acero_viga = dict(b=0.40, h=0.70, n=5, barra=8, n_sup=8, barra_sup=8, rec=1.5 * 0.0254, estribo=4,
                      n_corridas=6)
    viga = {Y_EJES[0]: cc.crear_seccion_viga(m, concreto, **acero_viga, ramas=2, s_estribo=0.13),
            Y_EJES[1]: cc.crear_seccion_viga(m, concreto, **acero_viga, ramas=3, s_estribo=0.11)}
    # Viga sísmica: 40 × 60, 4 #8 arriba y 4 abajo, estribos #4 a 10 cm
    sismica = cc.crear_seccion_viga(m, concreto, b=0.40, h=0.60, n=4, barra=8, n_sup=4, barra_sup=8,
                                    rec=1.5 * 0.0254, estribo=4, s_estribo=0.10)

    nodo = {(y, z): m.agregar_nodo(0.0, y, z) for z in COTAS for y in Y_EJES}
    for y in Y_EJES:
        m.restringir(nodo[(y, 0.0)], phix=False, phiy=(y == Y_EJES[0]), phiz=False)   # articulado en −100
        for z0, z1 in zip(COTAS, COTAS[1:]):
            m.agregar_elemento(nodo[(y, z0)], nodo[(y, z1)], concreto, columna)
    for y0, y1 in zip(Y_EJES, Y_EJES[1:]):                               # viga sísmica, en −100
        m.agregar_elemento(nodo[(y0, 0.0)], nodo[(y1, 0.0)], concreto, sismica)
    vigas = {}
    for z in COTAS[1:]:
        for y0, y1 in zip(Y_EJES, Y_EJES[1:]):
            vigas[(z, y0)] = m.agregar_elemento(nodo[(y0, z)], nodo[(y1, z)], concreto, viga[y0])

    muerta, viva = m.caso_inicial(), m.caso_viva()
    techo = m.agregar_caso("Viva de techo", "Lr")
    sis = m.agregar_caso("Sismo en Y", "E")
    salon, pasillo = Y_EJES[0], Y_EJES[1]
    for z in COTAS[1:-1]:                                                # pisos 000, 100 y 200
        q_pasillo = Q_L_PASILLO_1 if z == COTAS[1] else Q_L_PASILLO
        for y0, q_l in ((salon, Q_L_SALON), (pasillo, q_pasillo)):
            m.agregar_carga_barra(vigas[(z, y0)], "uniforme", -Q_D * ANCHO_TRIB, "Z", caso=muerta)
            m.agregar_carga_barra(vigas[(z, y0)], "uniforme", -q_l * ANCHO_TRIB, "Z", caso=viva)
    for y0 in (salon, pasillo):                                          # techo
        m.agregar_carga_barra(vigas[(COTAS[-1], y0)], "uniforme", -Q_D_TECHO * ANCHO_TRIB, "Z", caso=muerta)
        m.agregar_carga_barra(vigas[(COTAS[-1], y0)], "uniforme", -Q_LR * ANCHO_TRIB, "Z", caso=techo)

    datos = datos_sismo()
    for z, f in zip(COTAS[1:], datos["F marco"]):                       # completa, en el primer nodo (la del
        m.cargar(nodo[(Y_EJES[0], z)], fy=f, caso=sis)                  # techo, arriba de la columna)
    m.poner_sismo(datos["SDS"], RHO, portico_especial=True, r=R, cd=CD, importancia=IE, coef_deriva=COEF_DERIVA)

    m.ejes = desde_nodos(m)
    m.ejes.x[0].nombre = "D"
    for nivel, nombre in zip(m.ejes.niveles, NOMBRES_NIVELES):
        nivel.nombre = nombre
    return m


def imprimir_sismo():
    d = datos_sismo()
    tonf = 9.80665
    print(f"Fa = {d['Fa']:.4f}  Fv = {d['Fv']:.4f}  SDS = {d['SDS']:.4f}  SD1 = {d['SD1']:.4f}")
    print(f"Ta = {d['Ta']:.4f} s  Cu = {d['Cu']:.2f}  T = {d['T']:.4f} s  k = {d['k']:.4f}")
    print(f"Cs = {d['Cs']:.4f}  (tope {d['Cs tope']:.4f}, mínimo {d['Cs min']:.4f})")
    print(f"R = {R:g}  Ie = {IE:g}  hn = {max(alturas_sismo()):.2f} m")
    print(f"W = {d['W'] / tonf:.3f} tonf  V = {d['V'] / tonf:.3f} tonf")
    for nombre, h, c, f, fm in zip(NOMBRES_NIVELES[1:], alturas_sismo(), d["Cvx"], d["Fx"], d["F marco"]):
        print(f"{nombre:<11} h = {h:5.2f} m  Cvx = {c:.4f}  Fx = {f / tonf:.3f} tonf  Fx·{TORSION} = "
              f"{fm / tonf:.3f} tonf ({fm:.2f} kN)")
    assert math.isclose(sum(d["Fx"]), d["V"])


if __name__ == "__main__":
    imprimir_sismo()
    ruta = Path(__file__).with_name("marco viguetas.json")
    guardar(crear_marco(), ruta)
    print(f"Guardado: {ruta}")
