"""Capítulo 5: Viga rectangular de un pórtico y demanda/capacidad (calculo/diseno/viga.py,
modelo/diseno_viga.py y modelo/interaccion.py).

Fórmulas y código. Las citas del ACI 318-19 se confirmaron en el PDF de docs/codigos/ (páginas del PDF).
"""
from calculo.diseno import viga
from modelo import diseno_viga, interaccion


def capitulo(m):
    m.titulo("Viga rectangular de un pórtico")
    m.parrafo("Diseño de las vigas de concreto del modelo 3D con sección de viga (b × h, barras corridas abajo y "
              "arriba en capas, bastones en los apoyos y abajo, y estribos en dos zonas con sus ramas), como la hoja "
              "de SMath del usuario: flexión positiva y negativa a lo largo de la viga, el largo de los bastones, "
              "cortante, altura mínima y deflexión por carga muerta, con las 13 combinaciones de resistencia; y la "
              "relación demanda/capacidad (D/C) de vigas y columnas. Fórmulas: "
              "`calculo/diseno/viga.py`; cómo se juntan: `modelo/diseno_viga.py` y `modelo/interaccion.py`.")

    m.titulo("Hipótesis", 2)
    m.lista([
        "Fuerzas del análisis con la inercia agrietada (Tabla 6.6.3.1.1(a), p. 78): el acero no cambia la "
        "rigidez, así que cambiarlo solo vuelve a diseñar.",
        "$M_u$ y $V_u$ entre las caras de las columnas (§9.4.2.1 y §9.4.3.1, p. 132); la cara está a media "
        "columna, medida en la dirección de la viga.",
        "Bloque rectangular equivalente con $\\varepsilon_{cu} = 0.003$ (§22.2.2.1, p. 400) y "
        "$E_s = 29\\,000$ ksi (§20.2.2.2, p. 376); sin acero en compresión.",
        "Estribos de $n$ ramas con una separación en los extremos y otra en el centro: 2 ramas son un estribo "
        "cerrado; con más, ganchos sobre barras de abajo. $A_v = n \\, A_b$.",
        "La capacidad a flexión va en escalón: en cada punto, las corridas y los bastones que llegan ahí; en el "
        "corte de un bastón solo cuentan las corridas.",
    ])
    m.ecuacion(r"x_i = \frac{c_i}{2}, \qquad x_j = L - \frac{c_j}{2}",
               cita="$c$: ancho de la columna en la dirección de la viga · `caras`")

    m.titulo("Barras en capas", 2)
    m.ecuacion(r"n_{capa} = \left\lfloor \frac{b - 2(r + d_e) + s_\ell}{d_b + s_\ell} \right\rfloor, \qquad "
               r"s_\ell = \max(1\ \text{in}, \; d_b)",
               cita="ACI 318-19 §25.2.1 (p. 469); $r$ recubrimiento libre y $d_e$ diámetro del estribo")
    m.ecuacion(r"d_t = h - r - d_e - \frac{d_b}{2}, \qquad d = \frac{1}{n} \sum_k n_k \left( d_t - k \,(d_b + 1\ "
               r"\text{in}) \right)",
               cita="§25.2.2 (p. 469): 1 in libre entre capas; $d_t$ a la capa de afuera y $d$ al centroide")
    m.codigo(viga.barras_por_capa)
    m.codigo(viga.peraltes)

    m.titulo("Flexión", 2)
    m.parrafo("La misma `flexion` de la vigueta (capítulo anterior), con $b$ el ancho de la viga: $M_n$ con $d$ y "
              "$\\varepsilon_t$ en la capa de afuera.")
    m.ecuacion(r"\varepsilon_t = 0.003 \, \frac{d_t - c}{c} \ge \varepsilon_{ty} + 0.003, \qquad "
               r"\phi M_n^{\pm} \ge M_u^{\pm}",
               cita="ACI 318-19 Tabla 21.2.2 (p. 395) y §9.3.3.1 (p. 132); $M_u^-$ con las barras de arriba")
    m.parrafo("Además $A_s \\ge A_{s,min}$ (§9.6.1.2, p. 137, o $\\frac{4}{3} A_{s,req}$, §9.6.1.3, p. 138), "
              "a lo más dos capas (recomendada) y $P_u < 0.10 f'_c A_g$ (§9.5.2.1, p. 135).")

    m.titulo("Bastones (acero por partes)", 2)
    m.parrafo("Un bastón de arriba va desde la cara hasta donde las corridas ya alcanzan, más la extensión, y "
              "nunca menos que $\\ell_d$; uno de abajo cubre el tramo donde las corridas no alcanzan, con la "
              "extensión a cada lado, y $\\ell_d$ a cada lado del mayor momento.")
    m.ecuacion(r"\ell_{ext} = \max(d, \; 12 d_b)",
               cita="ACI 318-19 §9.7.3.3 (p. 143)")
    m.ecuacion(r"\ell_d = \frac{3}{40} \frac{f_y}{\lambda \sqrt{f'_c}} \frac{\psi_t \psi_e \psi_s \psi_g}"
               r"{\left( \frac{c_b + K_{tr}}{d_b} \right)} d_b \ge 12\ \text{in}, \qquad "
               r"\frac{c_b + K_{tr}}{d_b} \le 2.5",
               cita="Ec. 25.4.2.4a (p. 475), $\\sqrt{f'_c} \\le 100$ psi (§25.4.1.4, p. 473); $\\psi_t = 1.3$ "
                    "arriba, $\\psi_s = 0.8$ hasta la #6 y $\\psi_g$ de la Tabla 25.4.2.5 (p. 476)")
    m.ecuacion(r"K_{tr} = \frac{40 A_{tr}}{s \, n}",
               cita="Ec. 25.4.2.4b (p. 475): $A_{tr}$ las ramas del estribo a la mayor separación y $n$ las barras "
                    "de la capa de afuera")
    m.parrafo("Además, en un corte en zona de tracción $V_u \\le \\frac{2}{3} \\phi V_n$ (§9.7.3.5(a), p. 144), "
              "las corridas de abajo llevan al menos ¼ del acero de abajo al apoyo (⅓ en una viga simple, §9.7.3.8.1 "
              "y §9.7.3.8.2, p. 144) y las de arriba al menos ⅓ del acero del apoyo (§9.7.3.8.4, p. 146). En pórtico "
              "especial, $\\rho \\le 0.025$ y dos barras continuas (§18.6.3.1, p. 303), $M_n^+ \\ge M_n^-/2$ en la "
              "cara y $\\ge$ ¼ del mayor en toda sección (§18.6.3.2, p. 303) y la separación de los estribos de "
              "§18.6.4.4 (p. 304) y §18.6.4.6 (p. 305).")
    m.codigo(viga.extension_corte)
    m.codigo(viga.indice_transversal)
    m.codigo(viga.longitud_desarrollo)

    m.titulo("Cortante", 2)
    m.ecuacion(r"V_c = \max\left( 2\lambda\sqrt{f'_c}\,b_w d, \;\; 8\lambda\,\rho_w^{1/3}\sqrt{f'_c}\,b_w d \right) "
               r"\quad (A_v \ge A_{v,min})",
               cita="ACI 318-19 Tabla 22.5.5.1 (a) y (b) (p. 406): «cualquiera de»; la hoja usa la (a)")
    m.ecuacion(r"V_{s,req} = \frac{V_u}{\phi} - V_c, \qquad s_{req} = \frac{A_v f_{yt} d}{V_{s,req}}, \qquad "
               r"V_{s,req} \le 8\sqrt{f'_c}\,b_w d",
               cita="Ec. 22.5.8.5.3 (p. 412) y §22.5.1.2 (p. 404); $\\phi = 0.75$, $f_{yt} \\le 60$ ksi "
                    "(Tabla 20.2.2.4(a), p. 378)")
    m.ecuacion(r"A_v \ge A_{v,min} \;\; \text{si} \;\; V_u > \phi\lambda\sqrt{f'_c}\,b_w d",
               cita="ACI 318-19 §9.6.3.1 (p. 138); $A_{v,min}$ de la Tabla 9.6.3.4 (p. 140)")
    m.tabla(["$V_s$", "A lo largo", "A lo ancho"], [
        ["$\\le 4\\sqrt{f'_c}\\,b_w d$", "$\\min(d/2, \\; 24$ in$)$", "$\\min(d, \\; 24$ in$)$"],
        ["$> 4\\sqrt{f'_c}\\,b_w d$", "$\\min(d/4, \\; 12$ in$)$", "$\\min(d/2, \\; 12$ in$)$"],
    ], anchos_cm=[4.5, 4.5, 4.5])
    m.parrafo("Separación máxima de las ramas (Tabla 9.7.6.2.2, p. 149), con el $V_s$ requerido, como la hoja. "
              "A lo ancho se mide de centro a centro entre ramas vecinas.")
    m.codigo(viga.necesita_av_min)
    m.codigo(viga.s_maxima)

    m.titulo("Pórtico especial: cortante por capacidad y apoyo lateral", 2)
    m.parrafo("En una viga con columna en los dos extremos, el cortante de diseño es el mayor del de las 13 "
              "combinaciones y $V_e$: los momentos probables de signo contrario en las dos caras más la gravedad, "
              "como viga simple entre caras.")
    m.ecuacion(r"M_{pr} = T\left(d - \frac{a}{2}\right), \qquad T = 1.25 f_y A_s, \qquad a = \frac{T}{0.85 f'_c b}",
               cita="ACI 318-19 §18.6.5.1 (p. 305), $M_{pr}$ con $1.25f_y$ y $\\phi = 1$ (§2.2)")
    m.ecuacion(r"V_e(x) = \max\left( \left| V_g(x) + \frac{M_{pr,i}^- + M_{pr,j}^+}{\ell_n} \right|, \; "
               r"\left| V_g(x) - \frac{M_{pr,i}^+ + M_{pr,j}^-}{\ell_n} \right| \right), \qquad "
               r"V_g(x) = V(x) - \frac{M(x_j) - M(x_i)}{\ell_n}",
               cita="ACI 318-19 §18.6.5.1 (p. 305); $V$ y $M$ de $(1.2 + 0.2S_{DS})D + 1.0L$ (R18.6.5)")
    m.ecuacion(r"V_c = 0 \;\; \text{en } 2h \;\; \text{si} \;\; \frac{M_{pr,i} + M_{pr,j}}{\ell_n} \ge "
               r"\frac{1}{2} V_{e,max} \;\; \text{y} \;\; P_u < \frac{A_g f'_c}{20}",
               cita="ACI 318-19 §18.6.5.2 (p. 305–306)")
    m.parrafo("Apoyo lateral (§18.6.4.2, p. 304, con §25.7.2.3, p. 501): en la capa de afuera, las esquinas y una "
              "barra de por medio con una rama del estribo, ninguna sin apoyo a más de 6 in libres de una apoyada y "
              "las apoyadas a no más de 14 in.")
    m.codigo(diseno_viga.mpr)
    m.codigo(diseno_viga._ve)
    m.codigo(diseno_viga.apoyo_lateral)

    m.titulo("Altura mínima y deflexión", 2)
    m.ecuacion(r"h \ge \frac{\ell_n}{16, \; 18.5, \; 21 \; \text{u} \; 8} \left( 0.4 + \frac{f_y}{100\,000} \right)",
               cita="ACI 318-19 Tabla 9.3.1.1 y §9.3.1.1.1 (p. 131), con $\\ell_n$ como la hoja; los extremos "
                    "continuos son los que siguen en otra viga en línea")
    m.ecuacion(r"I_e = \frac{I_{cr}}{1 - \left( \frac{(2/3) M_{cr}}{M_a} \right)^2 \left( 1 - \frac{I_{cr}}{I_g} "
               r"\right)} \le I_g",
               cita="Tabla 24.2.3.5 (p. 459), con $M_a$ el mayor momento positivo de la carga muerta (D) en el tramo")
    m.ecuacion(r"\lambda_\Delta \Delta_D \le \frac{\ell_n}{480} \;\; \left(\text{o } \frac{\ell_n}{240}\right), "
               r"\qquad \lambda_\Delta = \frac{\xi}{1 + 50\rho'}, \quad \xi = 2.0, \quad "
               r"\rho' = \frac{A'_{s,corrida}}{b\,d}",
               cita="Tabla 24.2.2 (p. 458), Ec. 24.2.4.1.1 y Tabla 24.2.4.1.3 (p. 460)")
    m.parrafo("$\\Delta_D$ se obtiene volviendo a resolver los casos D con $I = I_e$ en las vigas (las columnas con "
              "$I_g$) y se mide desde la cuerda entre los extremos. $\\Delta_L = \\Delta_{D+L} - \\Delta_D \\le "
              "\\ell_n/360$ queda como recomendada.")
    m.codigo(viga.h_minima)

    m.titulo("Demanda/capacidad", 2)
    m.ecuacion(r"\frac{D}{C}_{flexión} = \max_x \left( \frac{M_u^+(x)}{\phi M_n^+(x)}, \; "
               r"\frac{M_u^-(x)}{\phi M_n^-(x)} \right), \qquad \frac{D}{C}_{cortante} = \max_x "
               r"\frac{V_u(x)}{\phi V_n(x)}",
               cita="vigas, entre las caras, con las barras y los estribos de cada punto · `relacion_viga`")
    m.ecuacion(r"\frac{D}{C}_{P\text{–}M} = \frac{\left| (M_u, P_u) \right|}{\left| (\phi M_n, \phi P_n)_{borde} "
               r"\right|}",
               cita="columnas: sobre la recta desde el origen, en el corte del diagrama en la dirección de su momento "
                    "(radial, como ETABS); < 1 adentro y > 1 afuera")
    m.codigo(diseno_viga.curva_dc)
    m.codigo(interaccion.relacion_pm)

    m.titulo("Limitaciones", 2)
    m.lista([
        "$V_e$ sin nieve ($0.2S$) y solo en vigas con columna en los dos extremos (un alero o la cumbrera se "
        "diseñan con el $V_u$ de las 13); con estribos uniformes, $V_c = 0$ en toda la viga si se anula en los "
        "extremos (del lado seguro).",
        "Los ganchos de las ramas van sobre las barras de abajo: una barra de arriba tiene apoyo solo si cae "
        "en el mismo lugar.",
        "Sin patrones de carga viva en las vigas del 3D (la viva en todos los claros) ni torsión.",
        "Un bastón usa la misma barra que las corridas de su cara; no se revisa el anclaje en el nudo del que llega "
        "a la otra cara; $\\rho'$ cuenta solo las corridas.",
        "Columnas: D/C de primer orden (sin esbeltez ni momento mínimo, §6.6.4) y sin revisar su cortante.",
    ])
