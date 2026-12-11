"""Capítulo 6: Columnas: estribos y cortante (calculo/diseno/columna.py, calculo/diseno/viga.vc y
modelo/diseno_columna.py).

Fórmulas y código. Las citas del ACI 318-19 se confirmaron en el PDF de docs/codigos/ (páginas del PDF).
"""
from calculo.diseno import columna, viga
from modelo import diseno_columna


def capitulo(m):
    m.titulo("Columnas: estribos y cortante")
    m.parrafo("Revisión de los estribos de las columnas rectangulares de concreto del modelo 3D: cortante en las dos "
              "direcciones con las 13 combinaciones de resistencia y, en pórtico especial, el cortante por capacidad "
              "$V_e$ y el confinamiento de la zona $\\ell_o$. Los estribos son un dato de la sección (aro y ganchos, "
              "con una separación en $\\ell_o$ y otra afuera). Fórmulas: `calculo/diseno/columna.py` y `vc`; cómo se "
              "juntan: `modelo/diseno_columna.py`.")

    m.titulo("Hipótesis", 2)
    m.lista([
        "Dos direcciones: $V_z$ (a lo largo de $h$, con las ramas paralelas a $h$, $d = h - d'$ y $b_w = b$) y "
        "$V_y$ (a lo largo de $b$, con las paralelas a $b$). Las caras están a media viga, la más peraltada que "
        "llega a cada nudo: $\\ell_u = x_j - x_i$.",
        "$V_c$ con $N_u$ = la menor $P_u$ de las 13 (del lado seguro) y $V_s$ con $f_{yt} \\le 60$ ksi; $A_{sh}$ "
        "con $f_{yt} \\le 100$ ksi (Tabla 20.2.2.4(a), p. 378).",
        "$M_{pr}$ de la columna: el mayor $M_n$ del diagrama nominal con $1.25 f_y$ ($\\phi = 1$) para $P$ entre la "
        "menor y la mayor $P_u$ de las 13 en sus extremos.",
    ])

    m.titulo("Cortante", 2)
    m.ecuacion(r"V_c = \left( 2\lambda\sqrt{f'_c} + \frac{N_u}{6A_g} \right) b_w d, \qquad "
               r"\frac{N_u}{6A_g} \le 0.05 f'_c, \qquad 0 \le V_c \le 5\lambda\sqrt{f'_c}\,b_w d",
               cita="ACI 318-19 Tabla 22.5.5.1 (p. 406) y §22.5.5.1.2 (p. 407); $N_u$ positiva en compresión; "
                    "lo mismo en (b) y (c)")
    m.ecuacion(r"V_s = n_{ramas} A_b f_{yt} \frac{d}{s}, \qquad \phi (V_c + V_s) \ge V_u, \qquad "
               r"V_s \le 8\sqrt{f'_c}\,b_w d",
               cita="Ec. 22.5.8.5.3 (p. 412) y §22.5.1.2 (p. 404); $\\phi = 0.75$")
    m.ecuacion(r"\frac{v_{u,y}}{\phi v_{n,y}} + \frac{v_{u,z}}{\phi v_{n,z}} \le 1.5 \;\; \text{si las dos pasan "
               r"de } 0.5",
               cita="ACI 318-19 §22.5.1.10–11 (p. 404–405), combinación por combinación")
    m.codigo(viga.vc)
    m.codigo(columna.interaccion_biaxial)

    m.titulo("Cortante por capacidad", 2)
    m.ecuacion(r"V_e = \frac{M_{abajo} + M_{arriba}}{\ell_u}, \qquad M = \min\left( M_{pr,col}, \; "
               r"\frac{\sum M_{pr,vigas}}{n_{col}} \right), \qquad V_{diseño} = \max(V_e, \; V_u)",
               cita="ACI 318-19 §18.7.6.1.1 (p. 312): $V_e$ no necesita pasar del que dan los $M_{pr}$ de las vigas "
                    "del nudo, repartidos entre sus $n_{col}$ columnas, y no es menor que el del análisis")
    m.ecuacion(r"V_c = 0 \;\; \text{en } \ell_o \;\; \text{si} \;\; V_e \ge \frac{1}{2} V_{diseño} \;\; "
               r"\text{y} \;\; P_u < \frac{A_g f'_c}{20}",
               cita="ACI 318-19 §18.7.6.2.1 (p. 312), con la menor $P_u$ de las combinaciones con sismo")
    m.parrafo("$\\sum M_{pr,vigas}$: las vigas con sección de viga que llegan al nudo en esa dirección, $M_{pr}^-$ de "
              "un lado y $M_{pr}^+$ del otro (en el peor sentido). Sin vigas en esa dirección en ninguno de los dos "
              "nudos no hay $V_e$.")
    m.codigo(diseno_columna.mpr_columna)
    m.codigo(diseno_columna.mpr_vigas)

    m.titulo("Confinamiento (pórtico especial)", 2)
    m.ecuacion(r"\ell_o \ge \max\left( h, \; \frac{\ell_u}{6}, \; 18\ \text{in} \right)",
               cita="ACI 318-19 §18.7.5.1 (p. 309)")
    m.ecuacion(r"s \le \min\left( \frac{b_{min}}{4}, \; 6d_b, \; s_o \right), \qquad s_o = 4 + "
               r"\frac{14 - h_x}{3}\ \text{in}, \quad 4 \le s_o \le 6\ \text{in}",
               cita="ACI 318-19 §18.7.5.3 (p. 310–311); $5d_b$ con Grado 80; $h_x \\le 14$ in (§18.7.5.2, p. 310)")
    m.ecuacion(r"\frac{A_{sh}}{s\,b_c} \ge \max\left( 0.3\left( \frac{A_g}{A_{ch}} - 1 \right) \frac{f'_c}{f_{yt}}, "
               r"\; 0.09 \frac{f'_c}{f_{yt}}, \; 0.2 k_f k_n \frac{P_u}{f_{yt} A_{ch}} \right)",
               cita="ACI 318-19 Tabla 18.7.5.4 (p. 311); el tercero solo si $P_u > 0.3A_g f'_c$ o $f'_c > 10$ ksi")
    m.ecuacion(r"k_f = \frac{f'_c}{25\,000} + 0.6 \ge 1, \qquad k_n = \frac{n_l}{n_l - 2}",
               cita="Ec. 18.7.5.4a y 18.7.5.4b (p. 311); $n_l$ las barras con apoyo lateral")
    m.parrafo("Fuera de $\\ell_o$: $s \\le \\min(6\\ \\text{in}, 6d_b)$ (§18.7.5.5, p. 311). Siempre: $s \\le "
              "\\min(16 d_b, 48 d_{e}, b_{min})$, el estribo #3 hasta la #10 y #4 desde la #11, y las esquinas y una "
              "barra de por medio con apoyo, ninguna a más de 6 in libres (§25.7.2.1–3, p. 501).")
    m.codigo(columna.so)
    m.codigo(columna.s_maxima_confinada)
    m.codigo(columna.ash_por_s)

    m.titulo("Limitaciones", 2)
    m.lista([
        "Solo columnas rectangulares; sin esbeltez (los momentos son de primer orden).",
        "Sin §18.7.5.6 (columnas bajo muros discontinuos) ni §18.7.5.7 (recubrimiento de más de 4 in), ni los "
        "pórticos ordinario e intermedio (§18.3 y §18.4): solo especial o no especial.",
        "$V_c$ con la menor $P_u$ en las dos zonas; el primer estribo se dibuja a 5 cm de la cara (§10.7.6.2 pide "
        "a lo más $s/2$).",
        "El D/C de cortante de las columnas no se pinta todavía en 3D.",
    ])
