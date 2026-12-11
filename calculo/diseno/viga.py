"""Vigas y viguetas de concreto reforzado: flexión, cortante y deflexiones. SAGRADO.

Fórmulas del ACI 318-19 (páginas del PDF de docs/codigos/), para secciones rectangulares o T (alma
bw y ala de ancho b y espesor hf del lado comprimido). Reciben números y devuelven números.

Unidades: todo en unidades internas (m, m², kN, kN/m², kN·m). Las fórmulas del ACI que llevan √f'c
están escritas en psi: se pasa f'c a psi, se calcula el esfuerzo en psi y se vuelve a kN/m²
(como Ec en calculo/concreto.py).

Flexión (bloque rectangular equivalente):
- εcu = 0.003 (§22.2.2.1, p. 400); 0.85f'c sobre a = β1·c (§22.2.2.4.1, p. 400); β1 de la Tabla
  22.2.2.4.3 (p. 401, la de calculo/interaccion/comun.py); Es = 29 000 ksi (§20.2.2.2, p. 376).
- a = As·fy / (0.85·f'c·b). Si a cabe en el ala (a ≤ hf) la T trabaja como rectángulo de ancho b;
  si no, como T: el ala saliente da Cf = 0.85·f'c·(b − bw)·hf y el alma el resto.
  Mn = As·fy·(d − a/2) (rectángulo) o Cf·(d − hf/2) + 0.85·f'c·bw·a·(d − a/2) (T).
  Supone que el acero en tracción fluye; si no fluye (εt < εty), la sección es controlada por
  compresión, que una viga no puede ser (§9.3.3.1).
- εt = 0.003·(dt − c)/c y εty = fy/Es (§21.2.2.1, p. 394). εt es la de la capa de afuera del acero en
  tracción (§2.2, p. 31): con barras en dos o más capas, dt llega a esa capa y d (el de Mn) al centroide
  de todas; con una sola capa, dt = d. φ de la Tabla 21.2.2 (p. 395), columna "otros": 0.65 si
  εt ≤ εty; 0.90 si εt ≥ εty + 0.003; entre ambos, 0.65 + 0.25·(εt − εty)/0.003.
- Vigas con Pu < 0.10·f'c·Ag: controladas por tracción, εt ≥ εty + 0.003 (§9.3.3.1, p. 132).
- As,min = el mayor de 3√f'c/fy·bw·d y 200/fy·bw·d, con fy ≤ 80 000 psi (§9.6.1.2, p. 137); no
  hace falta si As ≥ 4/3 del requerido (§9.6.1.3, p. 138).

Separación de las barras (§25.2.1 y 25.2.2, p. 469):
- En una capa, la separación libre es al menos el mayor de 1 in, db y (4/3)·dagg (aquí sin el
  agregado: con agregado de 3/4 in también da 1 in). Caben n barras si n·db + (n − 1)·s ≤ el ancho
  entre las ramas del estribo, bw − 2·(rec + d_estribo) (como el SMath del usuario; sin el radio de
  doblado del estribo).
- En dos o más capas, las de arriba van sobre las de abajo con 1 in libre entre capas. Las capas se
  llenan desde afuera: dt = h − rec − d_estribo − db/2 y d es el centroide de todas las barras.

Cortante (vigas y viguetas sin carga axial, Nu = 0; las columnas, con su Nu):
- Vc de la Tabla 22.5.5.1 (p. 406). Con Av ≥ Av,min: el mayor de (a) [2λ√f'c + Nu/(6Ag)]·bw·d y (b)
  [8λ·ρw^(1/3)·√f'c + Nu/(6Ag)]·bw·d (la tabla permite cualquiera de las dos). Con Av < Av,min (sin
  estribos): (c) [8·λs·λ·ρw^(1/3)·√f'c + Nu/(6Ag)]·bw·d, con λs = √(2/(1 + d/10)) ≤ 1, d en pulgadas
  (§22.5.5.1.3, p. 407) y ρw = As/(bw·d). Nu positiva en compresión y negativa en tracción, con
  Nu/(6Ag) ≤ 0.05f'c (§22.5.5.1.2, p. 407); Vc ≥ 0 y Vc ≤ 5λ√f'c·bw·d (§22.5.5.1.1, p. 407).
- Av,min/s = el mayor de 0.75√f'c·bw/fyt y 50·bw/fyt (Tabla 9.6.3.4, p. 140).
- Vs = Av·fyt·d/s (§22.5.8.5.3, p. 412). φ = 0.75 (Tabla 21.2.1(b), p. 393).
- Vs requerido: φVn ≥ Vu (§9.5.1.1, p. 135) con Vn = Vc + Vs (§22.5.1.1, p. 403), así que
  Vs = Vu/φ − Vc; con estribos de área Av, la separación requerida es Av·fyt·d/Vs.
- Av,min donde Vu > φλ√f'c·bw·d (§9.6.3.1, p. 138; sin las excepciones de la Tabla 9.6.3.1, que en
  vigas bajas, integradas con la losa o viguetas lo piden solo si Vu > φVc).
- Separación máxima de las ramas en vigas no presforzadas (Tabla 9.7.6.2.2, p. 149): con
  Vs ≤ 4√f'c·bw·d, a lo largo el menor de d/2 y 24 in y a lo ancho el menor de d y 24 in; si no,
  d/4 y 12 in a lo largo y d/2 y 12 in a lo ancho.
- Dimensiones: Vu ≤ φ(Vc + 8√f'c·bw·d) (§22.5.1.2, p. 404).
- Viguetas: Vc se puede tomar 1.1 veces el de 22.5 (§9.8.1.5, p. 153).

Deflexiones:
- fr = 7.5λ√f'c (§19.2.3.1, p. 358) y Mcr = fr·Ig/yt (Ec. 24.2.3.5, p. 459).
- Icr: sección transformada agrietada, n = Es/Ec, sin acero en compresión (como el SMath del usuario).
  Eje neutro kd: en el ala, rectángulo de ancho b; si pasa al alma, T.
- Ie de la Tabla 24.2.3.5 (p. 459): Ig si Ma ≤ (2/3)Mcr; si no,
  Icr / [1 − ((2/3)Mcr/Ma)²·(1 − Icr/Ig)].
- λΔ = ξ/(1 + 50ρ') (Ec. 24.2.4.1.1, p. 460), ξ de la Tabla 24.2.4.1.3 (p. 460).

Viguetas (§9.8, p. 153–154) y geometría:
- nervio de al menos 4 in de ancho (§9.8.1.2); altura del nervio ≤ 3.5 veces su ancho mínimo
  (§9.8.1.3: se mide bajo la losa, h − hf, como en el SMath; el ACI dice "overall depth of ribs" sin
  definirla); separación libre entre nervios ≤ 30 in (§9.8.1.4); losa sobre encofrado removible de
  al menos 1/12 de la distancia libre entre nervios y 2 in (§9.8.3.1, p. 154).
- Ancho efectivo del ala (Tabla 6.3.2.1, p. 75): a cada lado del alma, el menor de 8h, sw/2 y ℓn/8;
  de un solo lado, el menor de 6h, sw/2 y ℓn/12 (h = espesor de la losa).
- Altura mínima de vigas no presforzadas (Tabla 9.3.1.1, p. 131): ℓ/16 simplemente apoyada, ℓ/18.5
  con un extremo continuo, ℓ/21 con ambos y ℓ/8 en voladizo; con fy ≠ 60 000 psi, por
  (0.4 + fy/100 000) (§9.3.1.1.1). Solo vale si no sostiene elementos que se dañen (§9.3.1.1, p. 130).
- Momento negativo en la cara interior del apoyo exterior de un miembro monolítico con su viga de
  borde (Tabla 6.5.2, p. 76): wu·ℓn²/24.

Corte de barras y desarrollo (diciembre de 2026, para los bastones de las vigas):
- Una barra sigue más allá del punto donde ya no hace falta para la flexión el mayor de d y 12db
  (§9.7.3.3, p. 143), salvo en los apoyos de tramos simples y en la punta de un voladizo.
- ℓd en tracción con la ecuación general (§25.4.2.4, Ec. 25.4.2.4a, p. 475):
  ℓd = 3/40 · fy/(λ√f'c) · ψt·ψe·ψs·ψg / ((cb + Ktr)/db) · db, con (cb + Ktr)/db ≤ 2.5; Ktr = 40·Atr/(s·n)
  (Ec. 25.4.2.4b) o Ktr = 0, que se permite (del lado seguro). Factores de la Tabla 25.4.2.5 (p. 476):
  ψt = 1.3 con más de 12 in de concreto fresco debajo (barras de arriba de una viga), ψe = 1.0 (sin
  epóxica), ψs = 0.8 hasta la #6, ψg = 1.0 (Grado 40 o 60), 1.15 (Grado 80) o 1.3 (Grado 100);
  ψt·ψe ≤ 1.7. √f'c ≤ 100 psi (§25.4.1.4, p. 473) y ℓd ≥ 12 in (§25.4.2.1, p. 473–474). cb: el menor de la
  distancia del centro de la barra a la cara de concreto más cercana y la mitad de la separación entre
  centros de las barras que se desarrollan.
"""
import math
from dataclasses import dataclass

from calculo.concreto import PSI
from calculo.interaccion.comun import DIAM_ESPECIAL, beta1 as _beta1, ureg

PULGADA = 0.0254                     # m
ES = 29000e3 * PSI                   # §20.2.2.2: 29 000 ksi, en kN/m²
EPS_CU = 0.003                       # §22.2.2.1
PHI_CORTANTE = 0.75                  # Tabla 21.2.1(b)
FACTOR_VC_VIGUETA = 1.1              # §9.8.1.5
FY_MAXIMO_AS_MIN = 80000 * PSI       # §9.6.1.2: fy no pasa de 80 000 psi en As,min
SEPARACION_LIBRE = 1 * PULGADA       # §25.2.1 y 25.2.2: 1 in libre (entre barras de una capa y entre capas)
XI = {3: 1.0, 6: 1.2, 12: 1.4, 60: 2.0}      # Tabla 24.2.4.1.3: meses de carga sostenida -> ξ
H_MINIMA = {"simple": 16.0, "un_extremo": 18.5, "ambos": 21.0, "voladizo": 8.0}   # Tabla 9.3.1.1: ℓ / esto


def _raiz(fc):
    """√f'c con f'c en psi: el número de las fórmulas del ACI (un esfuerzo en psi)."""
    return math.sqrt(fc / PSI)


def diametro_barra(n):
    """Diámetro nominal de la barra #n, en m (n/8 in hasta la #8; Apéndice B desde la #9)."""
    return DIAM_ESPECIAL.get(n, n / 8) * PULGADA


def area_barra(n, cantidad=1):
    """Área de `cantidad` barras #n, en m² (π·db²/4, como en los diagramas de interacción)."""
    return cantidad * math.pi * diametro_barra(n) ** 2 / 4


def beta1(fc):
    """β1 (Tabla 22.2.2.4.3) para f'c en kN/m²."""
    return _beta1(fc / PSI / 1000 * ureg.ksi)


def phi_flexion(et, ety):
    """φ de la Tabla 21.2.2, columna "otros" (sin espiral)."""
    if et <= ety:
        return 0.65
    if et >= ety + 0.003:
        return 0.90
    return 0.65 + 0.25 * (et - ety) / 0.003


@dataclass
class Flexion:
    """Resistencia a flexión de una sección. a, c en m; mn y phi_mn en kN·m."""
    a: float
    c: float
    et: float
    ety: float
    phi: float
    mn: float
    phi_mn: float
    como_t: bool                     # el bloque de compresión pasó del ala al alma (trabaja como T)

    @property
    def controlada_traccion(self):
        """εt ≥ εty + 0.003 (§9.3.3.1 y Tabla 21.2.2)."""
        return self.et >= self.ety + 0.003 - 1e-12


def flexion(As, d, fc, fy, b, bw=None, hf=None, dt=None):
    """Mn y φMn de una sección con As (m²) en tracción a la profundidad d (m), con el lado comprimido
    de ancho b. Si se dan bw y hf (y b > bw), es una T: ala de b × hf sobre un alma de ancho bw.
    El lado comprimido de una vigueta en momento positivo es el ala (b = bf); en momento negativo,
    el alma (b = bw, sin bw ni hf). dt: hasta la capa de afuera del acero en tracción, donde se mide
    εt (con barras en varias capas; d es su centroide); sin dt, εt se mide en d."""
    if As <= 0 or d <= 0 or b <= 0:
        raise ValueError("As, d y b deben ser positivos")
    k = 0.85 * fc
    a = As * fy / (k * b)
    como_t = bw is not None and hf is not None and b > bw and a > hf
    if como_t:
        cf = k * (b - bw) * hf                          # el ala saliente
        a = (As * fy - cf) / (k * bw)                   # el bloque del alma
        mn = cf * (d - hf / 2) + k * bw * a * (d - a / 2)
    else:
        mn = As * fy * (d - a / 2)
    c = a / beta1(fc)
    et = EPS_CU * ((d if dt is None else dt) - c) / c
    ety = fy / ES
    phi = phi_flexion(et, ety)
    return Flexion(a, c, et, ety, phi, mn, phi * mn, como_t)


def separacion_libre_minima(db):
    """Separación libre mínima (m) entre barras paralelas de una capa (§25.2.1): el mayor de 1 in y db
    (sin el (4/3)·dagg del agregado: con agregado de 3/4 in también es 1 in)."""
    return max(SEPARACION_LIBRE, db)


def barras_por_capa(bw, rec, d_estribo, db):
    """Cuántas barras de diámetro db caben en una capa (§25.2.1), en el ancho entre las ramas del
    estribo: n·db + (n − 1)·s ≤ bw − 2·(rec + d_estribo), con s la separación libre mínima.
    rec: recubrimiento libre (al estribo); d_estribo: su diámetro (0 sin estribos)."""
    s = separacion_libre_minima(db)
    return max(0, math.floor((bw - 2 * (rec + d_estribo) + s) / (db + s) + 1e-9))


def peraltes(h, rec, d_estribo, db, n, por_capa):
    """(dt, d) en m de n barras de diámetro db en capas de por_capa barras, llenas desde afuera; las de
    adentro, sobre las de afuera, con 1 in libre entre capas (§25.2.2). dt: del borde comprimido a la
    capa de afuera (la de εt); d: al centroide de las n barras (el de Mn)."""
    if n < 1 or por_capa < 1:
        raise ValueError("Hace falta al menos una barra, y que quepa una por capa")
    dt = h - rec - d_estribo - db / 2
    paso = db + SEPARACION_LIBRE                     # de centro a centro entre capas
    suma, quedan, capa = 0.0, n, 0
    while quedan > 0:
        k = min(quedan, por_capa)
        suma += k * (dt - capa * paso)
        quedan -= k
        capa += 1
    return dt, suma / n


def as_maximo_traccion(d, fc, fy, b, bw=None, hf=None):
    """El As (m²) con el que la sección queda justo en el límite de tracción controlada,
    εt = εty + 0.003. Con más acero deja de serlo."""
    ety = fy / ES
    c = EPS_CU * d / (EPS_CU + ety + 0.003)
    a = beta1(fc) * c
    k = 0.85 * fc
    if bw is not None and hf is not None and b > bw and a > hf:
        return (k * (b - bw) * hf + k * bw * a) / fy
    return k * b * a / fy


def as_requerido(mu, d, fc, fy, b, bw=None, hf=None):
    """El As (m²) que da φMn = mu (kN·m), con la sección controlada por tracción. None si ni con el
    máximo de tracción controlada alcanza. 0 si mu ≤ 0."""
    if mu <= 0:
        return 0.0
    maximo = as_maximo_traccion(d, fc, fy, b, bw, hf)
    if flexion(maximo, d, fc, fy, b, bw, hf).phi_mn < mu:
        return None
    bajo, alto = 0.0, maximo
    for _ in range(80):                                  # bisección: φMn crece con As
        medio = (bajo + alto) / 2
        if medio > 0 and flexion(medio, d, fc, fy, b, bw, hf).phi_mn >= mu:
            alto = medio
        else:
            bajo = medio
    return alto


def as_minimo(fc, fy, bw, d):
    """As,min (m²) de §9.6.1.2: el mayor de 3√f'c/fy·bw·d y 200/fy·bw·d (f'c y fy en psi; fy hasta
    80 000 psi). En una viga isostática con el ala en tracción, bw es el menor de bf y 2bw: eso lo
    decide quien llama."""
    fy_psi = min(fy, FY_MAXIMO_AS_MIN) / PSI
    return max(3 * _raiz(fc) / fy_psi, 200 / fy_psi) * bw * d


def momento_agrietamiento(fc, ig, yt, lam=1.0):
    """(fr, Mcr): fr = 7.5λ√f'c (kN/m²) y Mcr = fr·Ig/yt (kN·m). yt: del centroide a la fibra en
    tracción (m)."""
    fr = 7.5 * lam * _raiz(fc) * PSI
    return fr, fr * ig / yt


def inercia_agrietada(As, d, n, b, bw=None, hf=None):
    """(kd, Icr): profundidad del eje neutro (m) e inercia de la sección transformada agrietada (m⁴),
    sin acero en compresión. n = Es/Ec. Lado comprimido de ancho b; con bw y hf, una T."""
    if As <= 0 or d <= 0 or b <= 0:
        raise ValueError("As, d y b deben ser positivos")
    rho = As / (b * d)
    kd = (math.sqrt((n * rho) ** 2 + 2 * n * rho) - n * rho) * d        # rectángulo de ancho b
    if bw is not None and hf is not None and b > bw and kd > hf:
        # T: b·hf·(kd − hf/2) + bw·(kd − hf)²/2 = n·As·(d − kd)  ->  A·kd² + B·kd + C = 0
        a2 = bw / 2
        b1 = (b - bw) * hf + n * As
        c0 = -((b - bw) * hf ** 2 / 2 + n * As * d)
        kd = (-b1 + math.sqrt(b1 ** 2 - 4 * a2 * c0)) / (2 * a2)
        # Comprimido: el ala saliente (b − bw) × hf y el alma bw × kd; más el acero transformado
        icr = ((b - bw) * hf ** 3 / 12 + (b - bw) * hf * (kd - hf / 2) ** 2 + bw * kd ** 3 / 3
               + n * As * (d - kd) ** 2)
        return kd, icr
    return kd, b * kd ** 3 / 3 + n * As * (d - kd) ** 2


def inercia_efectiva(ma, mcr, ig, icr):
    """Ie de la Tabla 24.2.3.5 (m⁴), con el momento de servicio Ma (kN·m, en valor absoluto)."""
    ma = abs(ma)
    if ma <= 2 / 3 * mcr:
        return ig
    return min(ig, icr / (1 - (2 / 3 * mcr / ma) ** 2 * (1 - icr / ig)))


def lambda_delta(xi, rho_prima=0.0):
    """λΔ = ξ/(1 + 50ρ') (Ec. 24.2.4.1.1): multiplica la deflexión inmediata por carga sostenida."""
    return xi / (1 + 50 * rho_prima)


def lambda_s(d):
    """Factor de tamaño λs = √(2/(1 + d/10)) ≤ 1, con d en pulgadas (Ec. 22.5.5.1.3)."""
    return min(1.0, math.sqrt(2 / (1 + d / PULGADA / 10)))


def vc(fc, bw, d, As, con_av_min, lam=1.0, nu=0.0, ag=None):
    """(Vc en kN, ecuación de la Tabla 22.5.5.1 usada: "a", "b" o "c").
    con_av_min: True si Av ≥ Av,min (entonces el mayor de (a) y (b)); False: la (c), con λs.
    nu: la fuerza axial Nu en kN, positiva en compresión y negativa en tracción (nota 1 de la tabla), con
    ag el área bruta (m²): suma Nu/(6Ag) dentro del corchete, como esfuerzo, sin pasar de 0.05f'c
    (§22.5.5.1.2, p. 407). Con nu = 0 (vigas y viguetas), lo de siempre.
    Vc ≥ 0 (nota 2) y con el tope de §22.5.5.1.1."""
    raiz = _raiz(fc) * PSI                           # √f'c, como esfuerzo en kN/m²
    rho_w = max(As, 0.0) / (bw * d)
    axial = min(nu / (6 * ag), 0.05 * fc) if nu and ag else 0.0      # kN/m²
    if con_av_min:
        va = (2 * lam * raiz + axial) * bw * d
        vb = (8 * lam * rho_w ** (1 / 3) * raiz + axial) * bw * d
        valor, ecuacion = (va, "a") if va >= vb else (vb, "b")
    else:
        valor, ecuacion = (8 * lambda_s(d) * lam * rho_w ** (1 / 3) * raiz + axial) * bw * d, "c"
    return max(0.0, min(valor, 5 * lam * raiz * bw * d)), ecuacion


def av_minimo_por_s(fc, fyt, bw):
    """Av,min/s (m²/m) de la Tabla 9.6.3.4: el mayor de 0.75√f'c·bw/fyt y 50·bw/fyt (en psi)."""
    fyt_psi = fyt / PSI
    return max(0.75 * _raiz(fc) / fyt_psi, 50 / fyt_psi) * bw


def vs(av, fyt, d, s):
    """Vs = Av·fyt·d/s (kN), Ec. 22.5.8.5.3."""
    return av * fyt * d / s


def vn_maximo(fc, bw, d, vc_):
    """Vc + 8√f'c·bw·d (kN): Vu no puede pasar de φ veces esto (§22.5.1.2)."""
    return vc_ + 8 * _raiz(fc) * PSI * bw * d


def vs_requerido(vu, vc_, phi=PHI_CORTANTE):
    """El Vs (kN) que hace falta para que φ(Vc + Vs) alcance Vu (§9.5.1.1 y §22.5.1.1): Vu/φ − Vc, o 0
    si el concreto solo alcanza."""
    return max(0.0, vu / phi - vc_)


def s_requerida(av, fyt, d, vs_):
    """La separación (m) de estribos de área Av (la de todas sus ramas, m²) que da ese Vs (kN):
    Av·fyt·d/Vs (Ec. 22.5.8.5.3). Infinita si no hace falta Vs."""
    return math.inf if vs_ <= 0 else av * fyt * d / vs_


def necesita_av_min(vu, fc, bw, d, lam=1.0, phi=PHI_CORTANTE):
    """True si hace falta Av,min: Vu > φλ√f'c·bw·d (§9.6.3.1, vigas no presforzadas; sin las
    excepciones de la Tabla 9.6.3.1)."""
    return vu > phi * lam * _raiz(fc) * PSI * bw * d


def s_maxima(vs_, fc, bw, d):
    """(a lo largo, a lo ancho): separación máxima (m) de las ramas de los estribos de una viga no
    presforzada (Tabla 9.7.6.2.2): con Vs ≤ 4√f'c·bw·d, el menor de d/2 y 24 in a lo largo y el
    menor de d y 24 in a lo ancho; si no, d/4 y 12 in a lo largo y d/2 y 12 in a lo ancho."""
    if vs_ <= 4 * _raiz(fc) * PSI * bw * d:
        return min(d / 2, 24 * PULGADA), min(d, 24 * PULGADA)
    return min(d / 4, 12 * PULGADA), min(d / 2, 12 * PULGADA)


def ancho_efectivo(bw, hf, sw, ln, un_lado=False):
    """bf (m) de la Tabla 6.3.2.1: el alma más el ala que trabaja, a cada lado (o de un solo lado).
    sw: distancia libre al alma vecina; ln: claro libre."""
    if un_lado:
        return bw + min(6 * hf, sw / 2, ln / 12)
    return bw + 2 * min(8 * hf, sw / 2, ln / 8)


def limites_vigueta(bw, h, hf, libre):
    """Límites de §9.8 para una vigueta de nervio bw, altura total h y losa hf, con `libre` la
    distancia libre entre nervios (m). {nombre: valor límite en m}:
    - "ancho_minimo": el nervio debe medir al menos esto (4 in, §9.8.1.2);
    - "altura_maxima": la altura del nervio bajo la losa, h − hf, no debe pasar de esto (3.5·bw, §9.8.1.3);
    - "separacion_maxima": la distancia libre entre nervios no debe pasar de esto (30 in, §9.8.1.4);
    - "losa_minima": la losa debe medir al menos esto (el mayor de libre/12 y 2 in, §9.8.3.1)."""
    return {"ancho_minimo": 4 * PULGADA, "altura_maxima": 3.5 * bw, "separacion_maxima": 30 * PULGADA,
            "losa_minima": max(libre / 12, 2 * PULGADA)}


def h_minima(largo, condicion, fy):
    """Altura mínima (m) de la Tabla 9.3.1.1 para el claro ℓ (m) y la condición de apoyo ("simple",
    "un_extremo", "ambos" o "voladizo"), con la corrección por fy de §9.3.1.1.1 (concreto de peso
    normal)."""
    return largo / H_MINIMA[condicion] * (0.4 + fy / PSI / 100000)


def extension_corte(d, db):
    """Lo que una barra sigue más allá del punto donde ya no hace falta para la flexión (m): el mayor de
    d y 12db (§9.7.3.3)."""
    return max(d, 12 * db)


def factor_grado(fy):
    """ψg de la Tabla 25.4.2.5: 1.0 hasta el Grado 60, 1.15 en el Grado 80 y 1.3 en el Grado 100."""
    ksi = fy / PSI / 1000
    if ksi <= 60 + 1e-6:
        return 1.0
    return 1.15 if ksi <= 80 + 1e-6 else 1.3


def indice_transversal(atr, s, n):
    """Ktr = 40·Atr/(s·n) (Ec. 25.4.2.4b, m): Atr, el área de todo el refuerzo transversal a la separación s
    que cruza el plano de falla (m²), y n las barras que se desarrollan en ese plano. El 40 no tiene
    unidades: la ecuación da lo mismo en pulgadas o en metros."""
    if s <= 0 or n < 1:
        return 0.0
    return 40 * atr / (s * n)


def longitud_desarrollo(db, fy, fc, cb, superior=False, lam=1.0, ktr=0.0):
    """ℓd en tracción (m) de una barra de diámetro db (m) sin epóxica, con la ecuación general
    (Ec. 25.4.2.4a): 3/40 · fy/(λ√f'c) · ψt·ψe·ψs·ψg / ((cb + Ktr)/db) · db, con (cb + Ktr)/db ≤ 2.5,
    √f'c ≤ 100 psi (§25.4.1.4) y ℓd ≥ 12 in (§25.4.2.1). superior: más de 12 in de concreto fresco
    debajo (ψt = 1.3). ψs = 0.8 hasta la #6 (db ≤ 3/4 in). Ktr (m): indice_transversal, o 0 (se permite, del
    lado seguro)."""
    if db <= 0 or cb <= 0:
        raise ValueError("db y cb deben ser positivos")
    raiz = min(_raiz(fc), 100.0)
    psi_t = 1.3 if superior else 1.0
    psi_s = 0.8 if db <= 0.75 * PULGADA + 1e-9 else 1.0
    confinamiento = min((cb + ktr) / db, 2.5)
    ld = 3 / 40 * (fy / PSI) / (lam * raiz) * min(psi_t * 1.0, 1.7) * psi_s * factor_grado(fy) / confinamiento * db
    return max(ld, 12 * PULGADA)


def momento_negativo_exterior(wu, ln):
    """wu·ℓn²/24 (kN·m): Tabla 6.5.2, cara interior del apoyo exterior de un miembro construido
    monolíticamente con su viga de borde."""
    return wu * ln ** 2 / 24
