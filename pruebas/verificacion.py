"""Comprobaciones automáticas del cálculo. Ejecutar desde la carpeta raíz:
    python -m pruebas.verificacion
"""
import copy

import numpy as np
from configuracion.formato import configurar
from modelo import Modelo
from modelo import combinaciones as comb
from calculo.rigidez import diagramas
from modelo.analisis import (analizar, analizar_caso, combinar, desplazamientos_globales, envolvente, envolvente_en_x,
                             fuerzas_en, fuerzas_en_x, geometria, peso_propio_total)
from modelo.estructura import CargaNodal
from ejemplos.portico import crear_portico
from salida.consola import mostrar, mostrar_resultados


def comprobar(descripcion, condicion):
    print(f"  {'✓' if condicion else '✗'} {descripcion}")


def verificar_portico():
    m = crear_portico()
    mostrar(m, "PÓRTICO DE PRUEBA")
    # La carga muerta total: peso propio (automático) + carga muerta adicional (la carga del nodo 3)
    res = combinar(m, analizar(m), comb.predeterminadas(m.sds, m.rho)[comb.MUERTA]).res

    print("\n===== MATRIZ K GLOBAL =====")
    print("Nodos en orden:", res.ids, "  Tamaño:", res.K.shape)
    mostrar_resultados(m, res)

    print("\n===== COMPROBACIONES =====")
    K, F, R = res.K, res.F, res.R

    # K simétrica
    comprobar("K es simétrica", np.allclose(K, K.T))

    # Traslación rígida: mover todo en bloque no genera fuerzas
    for nombre, d in [("X", 0), ("Y", 1), ("Z", 2)]:
        u_rigido = np.zeros(K.shape[0])
        u_rigido[d::6] = 1.0
        comprobar(f"Traslación rígida en {nombre} no genera fuerzas",
                  np.allclose(K @ u_rigido, 0, atol=1e-6 * np.abs(K).max()))

    # Equilibrio global de fuerzas y de momentos (respecto al origen)
    total = (F + R).reshape(-1, 6)
    coords = np.array([m.nodos[nid].coords for nid in res.ids], dtype=float)
    suma_f = total[:, :3].sum(axis=0)
    suma_m = total[:, 3:].sum(axis=0) + np.cross(coords, total[:, :3]).sum(axis=0)
    comprobar(f"Equilibrio de fuerzas  ΣF = {np.round(suma_f, 8)}", np.allclose(suma_f, 0, atol=1e-8))
    comprobar(f"Equilibrio de momentos ΣM = {np.round(suma_m, 8)}", np.allclose(suma_m, 0, atol=1e-8))


def verificar_voladizo():
    v = Modelo()
    v.agregar_material("Acero", e=200e6, g=77e6)
    v.agregar_seccion("Prueba", a=0.01, iy=8e-5, iz=4e-5, j=1.6e-4)
    v.agregar_nodo(0, 0, 0)
    v.agregar_nodo(3, 0, 0)
    v.agregar_elemento(1, 2, 1, 1)
    v.restringir(1)
    v.cargar(2, fz=-10)

    rv = analizar_caso(v, v.caso_inicial()).res
    dz = rv.desplazamientos[2][2]
    teorico = -10 * 3**3 / (3 * 200e6 * 8e-5)
    comprobar(f"Voladizo: Dz = {dz:.6e}  (teórico P·L³/3EI = {teorico:.6e})", np.isclose(dz, teorico))
    comprobar(f"Voladizo: reacción Fz = {rv.reacciones[1][2]:.3f}  (teórico 10)",
              np.isclose(rv.reacciones[1][2], 10))
    comprobar(f"Voladizo: momento en el empotramiento = {abs(rv.fuerzas[1][4]):.3f}  (teórico P·L = 30)",
              np.isclose(abs(rv.fuerzas[1][4]), 30))


def verificar_inestable():
    print("\n===== ERRORES ESPERADOS =====")
    m = Modelo()
    m.agregar_material("A", 200e6, 77e6)
    m.agregar_seccion("S", 0.01, 8e-5, 4e-5, 1.6e-4)
    m.agregar_nodo(0, 0, 0)
    m.agregar_nodo(3, 0, 0)
    m.agregar_elemento(1, 2, 1, 1)
    m.restringir(1, phix=False, phiy=False, phiz=False)   # solo una articulación
    m.cargar(2, fz=-10)
    try:
        analizar_caso(m, m.caso_inicial())
        comprobar("Estructura inestable detectada", False)
    except ValueError as e:
        comprobar(f"Estructura inestable detectada: {e}", True)


def verificar_peso_propio():
    """El peso propio va en su propio caso, automático: A·γ de cada barra, hacia abajo.

    Equilibrio: la suma de las reacciones verticales debe ser el peso de todas las barras, Σ A·γ·L.
    Y la carga muerta total (D) debe ser peso propio + carga muerta adicional."""
    print("\n===== PESO PROPIO Y CARGA MUERTA =====")
    m = crear_portico()
    propio, adicional = [c for c in m.casos if m.es_automatico(c)][0], m.caso_inicial()
    resultados = analizar(m)
    rz = sum(r[2] for r in resultados[propio].res.reacciones.values())
    peso = peso_propio_total(m, propio)
    comprobar(f"Peso propio: ΣRz = {rz:.4f} kN  (Σ A·γ·L = {peso:.4f} kN)", np.isclose(rz, peso))
    muerta = combinar(m, resultados, comb.predeterminadas(m.sds, m.rho)[comb.MUERTA])
    suma = resultados[propio].res.U + resultados[adicional].res.U
    comprobar("Carga muerta (D) = peso propio + carga muerta adicional", np.allclose(muerta.res.U, suma))


def verificar_desplazamientos_globales():
    """Desplazamientos a lo largo de una barra en ejes globales (modelo/analisis.desplazamientos_globales):
    los locales (u, v, w) girados con Rᵀ. Es lo que muestran la deformada y el panel Diagrama.

    1. Pórtico (vigas en X y en Y, y columnas): en x = 0 y x = L deben ser los desplazamientos de
       los nodos de la barra, que salen de resolver K·U = F (otro camino). Los dos del análisis con
       la inercia bruta (rc.deformacion), que es de donde sale la deformada.
    2. Voladizo de 3 m en X con P = 10 kN hacia abajo en la punta: a la mitad,
       Dz = −P·x²·(3L − x)/(6EI) = −1.7578 mm, y Dx = Dy = 0.
    3. El mismo voladizo de pie (una columna) con P en +X: a media altura, Dx = +1.7578 mm. Aquí el
       eje local z es −X global: si se confundieran locales y globales, saldría con otro signo."""
    print("\n===== DESPLAZAMIENTOS EN EJES GLOBALES =====")
    m = crear_portico()
    rc = combinar(m, analizar(m), comb.predeterminadas(m.sds, m.rho)[comb.MUERTA])
    peor = 0.0
    for eid, el in m.elementos.items():
        d = desplazamientos_globales(m, rc, eid, x=[0.0, geometria(m, eid)[2]])
        for k, nid in enumerate((el.ni, el.nj)):
            barra = np.array([d["Dx"][k], d["Dy"][k], d["Dz"][k]])
            peor = max(peor, float(np.abs(barra - np.asarray(rc.deformacion.desplazamientos[nid][:3])).max()))
    comprobar(f"Pórtico: en los extremos de cada barra = desplazamientos de los nodos (dif. {peor:.1e})",
              peor < 1e-12)
    # La deformada que se dibuja se guarda en el resultado (rc.curvas): la segunda vez sale de ahí, igual a la de
    # desplazamientos_globales, y un resultado nuevo (otra combinación) empieza sin nada guardado
    from modelo.analisis import deformada_de, preparar_deformadas
    preparar_deformadas(m, rc)
    eid = next(iter(m.elementos))
    _puntos, u = deformada_de(m, rc, eid)
    d = desplazamientos_globales(m, rc, eid)
    otro = combinar(m, analizar(m), comb.predeterminadas(m.sds, m.rho)[comb.MUERTA])
    comprobar(f"Deformada guardada: las {len(rc.curvas)} barras, la misma la segunda vez, igual a la calculada y un "
              "resultado nuevo sin nada guardado",
              set(rc.curvas) == set(m.elementos) and deformada_de(m, rc, eid)[1] is u
              and np.array_equal(u, np.column_stack([d["Dx"], d["Dy"], d["Dz"]])) and not otro.curvas)

    teorico = -10 * 1.5 ** 2 * (3 * 3 - 1.5) / (6 * 200e6 * 8e-5)
    for nombre, punta, carga, clave, esperado in (("Voladizo en X", (3, 0, 0), {"fz": -10}, "Dz", teorico),
                                                  ("Columna", (0, 0, 3), {"fx": 10}, "Dx", -teorico)):
        v = Modelo()
        v.agregar_material("Acero", e=200e6, g=77e6)
        v.agregar_seccion("Prueba", a=0.01, iy=8e-5, iz=8e-5, j=1.6e-4)
        v.agregar_nodo(0, 0, 0)
        v.agregar_nodo(*punta)
        v.agregar_elemento(1, 2, 1, 1)
        v.restringir(1)
        v.cargar(2, **carga)
        d = desplazamientos_globales(v, analizar_caso(v, v.caso_inicial()), 1, x=[1.5])
        otros = max(abs(d[k][0]) for k in ("Dx", "Dy", "Dz") if k != clave)
        comprobar(f"{nombre}: {clave} a la mitad = {d[clave][0]:.6e}  (teórico ∓P·x²(3L − x)/6EI = {esperado:.6e})",
                  np.isclose(d[clave][0], esperado) and otros < 1e-12)


def verificar_fuerzas_globales():
    """Cortantes y momentos por plano global (modelo/analisis.coeficientes_globales; decisión del usuario,
    2026-12-06): lo que muestran el dibujo y el panel Diagrama. Los locales (My, Mz, Vy, Vz) siguen para el diseño.

    1. Marco del ejemplo (plano Y–Z): en una columna (y local = Y, z local = −X) M_YZ = −Mz y en una viga
       (y local = −X, z local = Z) M_YZ = My: las dos en el mismo plano, nada en X–Z ni en X–Y.
    2. En cada nudo del marco, ΣM_YZ(0) de las barras que salen − ΣM_YZ(L) de las que llegan = 0 (equilibrio de
       momentos alrededor de X: ningún nudo tiene momento aplicado y los apoyos dejan girar alrededor de X).
    3. dM/dx = V a lo largo de una viga y de una columna (diferencias finitas de 2.º orden).
    4. Viga simple de 6 m en X con w = 10 kN/m: M_XZ = My = wL²/8 = 45 kN·m en el centro (positivo: tracción
       abajo, se dibuja hacia −Z) y V_XZ = w(L/2 − x); M_YZ = 0 (la barra es paralela a la normal del plano Y–Z,
       +X: no se dibuja)."""
    from pathlib import Path
    from modelo import archivo
    from modelo.analisis import direccion_global
    print("\n===== CORTANTES Y MOMENTOS POR PLANO GLOBAL =====")
    m, _vista = archivo.abrir(Path(__file__).resolve().parent.parent / "ejemplos" / "marco viguetas.json")
    co = next(c for c in comb.aplicables(m).values() if c.factores.get("E"))
    rc = combinar(m, analizar(m), co)
    columna = next(e for e in sorted(m.elementos) if m.es_columna(e))
    viga = next(e for e in sorted(m.elementos) if not m.es_columna(e))

    def puntos(eid, n=9):
        largo = geometria(m, eid)[2]
        return [(x, fuerzas_en_x(m, rc, eid, x)) for x in np.linspace(0.0, largo, n)]

    dif_col = max(abs(f["M_YZ"] + f["Mz"]) for _x, f in puntos(columna))
    dif_viga = max(abs(f["M_YZ"] - f["My"]) for _x, f in puntos(viga))
    otros = max(abs(f[k]) for e in (columna, viga) for _x, f in puntos(e) for k in ("M_XZ", "M_XY", "V_XZ", "V_XY"))
    escala = max(abs(f["M_YZ"]) for e in (columna, viga) for _x, f in puntos(e))
    comprobar(f"Marco ({co.nombre}): columna M_YZ = −Mz (dif. {dif_col:.1e}), viga M_YZ = My (dif. {dif_viga:.1e}) "
              f"y nada en X–Z ni X–Y ({otros:.1e} frente a {escala:.0f} kN·m)",
              dif_col < 1e-9 and dif_viga < 1e-9 and otros < 1e-6 * escala)
    peor = 0.0
    for nid in m.nodos:
        suma = 0.0
        for eid, el in m.elementos.items():
            if el.ni == nid:
                suma += fuerzas_en_x(m, rc, eid, 0.0)["M_YZ"]
            elif el.nj == nid:
                suma -= fuerzas_en_x(m, rc, eid, geometria(m, eid)[2])["M_YZ"]
        peor = max(peor, abs(suma))
    comprobar(f"Equilibrio de cada nudo con los M_YZ de los extremos: desbalance máximo {peor:.1e} kN·m",
              peor < 1e-9 * escala)
    errores = []
    for eid in (viga, columna):
        largo = geometria(m, eid)[2]
        x = np.linspace(0.05 * largo, 0.95 * largo, 41)
        f = [fuerzas_en_x(m, rc, eid, xi) for xi in x]
        mm, vv = np.array([g["M_YZ"] for g in f]), np.array([g["V_YZ"] for g in f])
        errores.append(float(np.abs(np.gradient(mm, x, edge_order=2) - vv).max() / max(np.abs(vv).max(), 1e-9)))
    comprobar(f"dM/dx = V en el plano Y–Z: viga {errores[0]:.1e}, columna {errores[1]:.1e} (error relativo)",
              max(errores) < 1e-6)

    s = Modelo()
    s.agregar_material("Acero", e=200e6, g=77e6)
    s.agregar_seccion("Prueba", a=0.01, iy=8e-5, iz=8e-5, j=1.6e-4)
    n1, n2 = s.agregar_nodo(0, 0, 0), s.agregar_nodo(6, 0, 0)
    s.restringir(n1, phiy=False, phiz=False)
    s.restringir(n2, phix=False, phiy=False, phiz=False)
    eid = s.agregar_elemento(n1, n2, 1, 1)
    s.agregar_carga_barra(eid, "uniforme", -10.0, "Z", caso=s.caso_inicial())
    rs = analizar_caso(s, s.caso_inicial())
    centro, cerca = fuerzas_en_x(s, rs, eid, 3.0), fuerzas_en_x(s, rs, eid, 0.5)
    abajo = direccion_global(s, eid, "M_XZ")
    comprobar(f"Viga simple en X: M_XZ = {centro['M_XZ']:.4f} = My = wL²/8 = 45 kN·m, dibujado hacia {abajo} (abajo), "
              f"V_XZ(0.5) = {cerca['V_XZ']:.4f} = 25 kN y M_YZ = {centro['M_YZ']:.1e} (sin dibujo)",
              abs(centro["M_XZ"] - 45) < 1e-9 and abs(centro["My"] - 45) < 1e-9 and abs(cerca["V_XZ"] - 25) < 1e-9
              and centro["M_YZ"] == 0 and direccion_global(s, eid, "M_YZ") is None
              and np.allclose(abajo, [0, 0, -1]))


def verificar_inercia_agrietada():
    """Dos análisis (modelo/analisis.analizar_caso): el de resistencia con la inercia agrietada de las
    barras de concreto (ACI 318-19 Tabla 6.6.3.1.1(a), PDF p. 78: 0.70·Ig columnas, 0.35·Ig vigas) y
    otro con la bruta Ig, del que sale la deformada.

    1. Los factores: 0.70 y 0.35 (calculo/concreto.factor_inercia).
    2. Columna de concreto en voladizo, 3 m, H = 10 kN en la punta, I = 2.1333e-3 m⁴, E = 25e6 kN/m².
       A mano: con Ig, Δ = H·L³/(3·E·Ig) = 1.6875 mm; con la agrietada, Δ/0.70 = 2.4108 mm. Es
       isostática: el momento en la base es H·L = 30 kN·m en los dos.
    3. Pórtico de concreto (dos columnas de 3 m y una viga de 5 m, empotrado): el de resistencia
       debe ser igual a otro modelo armado a mano con las inercias ya multiplicadas (y sin f'c, para
       que no se vuelvan a reducir), y el de Ig igual al modelo sin reducir. Es hiperestático: los
       momentos cambian con la rigidez de cada barra.
    4. Sin concreto (un material sin f'c, de la familia "Otros") se resuelve una sola vez (bruta = None).
    5. Una combinación lleva también su análisis con Ig, por superposición."""
    from calculo.concreto import factor_inercia

    print("\n===== INERCIA AGRIETADA (ACI 318-19 Tabla 6.6.3.1.1(a)) =====")
    comprobar(f"Factores: columna {factor_inercia(True)}, viga {factor_inercia(False)}",
              factor_inercia(True) == 0.70 and factor_inercia(False) == 0.35)

    e, g, ig = 25e6, 10e6, 2.1333e-3
    v = Modelo()
    v.agregar_material("Concreto", e=e, g=g, fc=27.6e3)
    v.agregar_seccion("Col 40x40", a=0.16, iy=ig, iz=ig, j=3.6e-3)
    v.agregar_nodo(0, 0, 0)
    v.agregar_nodo(0, 0, 3)
    v.agregar_elemento(1, 2, 1, 1)
    v.restringir(1)
    v.cargar(2, fx=10)
    rc = analizar_caso(v, v.caso_inicial())
    bruta, agrietada = rc.deformacion.desplazamientos[2][0], rc.res.desplazamientos[2][0]
    a_mano = 10 * 3 ** 3 / (3 * e * ig)
    comprobar(f"Voladizo: Δ con Ig = {bruta * 1000:.4f} mm (a mano {a_mano * 1000:.4f}); con 0.70·Ig = "
              f"{agrietada * 1000:.4f} mm (a mano {a_mano / 0.70 * 1000:.4f})",
              np.isclose(bruta, a_mano) and np.isclose(agrietada, a_mano / 0.70))
    m_res, m_bruta = rc.res.fuerzas[1][4], rc.bruta.fuerzas[1][4]
    comprobar(f"Voladizo: momento en la base igual en los dos (|My| {abs(m_res):.3f} y {abs(m_bruta):.3f}; "
              f"a mano 30)", np.isclose(abs(m_res), 30) and np.isclose(abs(m_bruta), 30))

    def portico(con_fc, factor_col=1.0, factor_viga=1.0):
        p = Modelo()
        p.agregar_material("Concreto", e=e, g=g, fc=27.6e3 if con_fc else None)
        col = p.agregar_seccion("Col", a=0.16, iy=ig * factor_col, iz=ig * factor_col, j=3.6e-3)
        viga = p.agregar_seccion("Viga", a=0.15, iy=3.125e-3 * factor_viga, iz=1.125e-3 * factor_viga, j=2.8e-3)
        for punto in ((0, 0, 0), (0, 0, 3), (5, 0, 3), (5, 0, 0)):
            p.agregar_nodo(*punto)
        p.agregar_elemento(1, 2, 1, col)
        b = p.agregar_elemento(2, 3, 1, viga)
        p.agregar_elemento(4, 3, 1, col)
        p.restringir(1)
        p.restringir(4)
        p.cargar(2, fx=10)
        p.agregar_carga_barra(b, "uniforme", -20, "Z")
        return p

    real = portico(True)
    rc = analizar_caso(real, real.caso_inicial())
    def caso_inicial(p):
        return analizar_caso(p, p.caso_inicial()).res

    a_mano = caso_inicial(portico(False, 0.70, 0.35))
    sin_reducir = caso_inicial(portico(False))
    iguales = (np.allclose(rc.res.U, a_mano.U, atol=1e-14) and np.allclose(rc.res.R, a_mano.R, atol=1e-9)
               and all(np.allclose(rc.res.fuerzas[k], a_mano.fuerzas[k], atol=1e-9) for k in a_mano.fuerzas))
    comprobar("Pórtico, resistencia = modelo a mano con 0.70·Ig en columnas y 0.35·Ig en la viga (U, R y fuerzas)",
              iguales)
    comprobar("Pórtico, análisis con Ig = modelo sin reducir (U)", np.allclose(rc.bruta.U, sin_reducir.U, atol=1e-14))
    comprobar(f"Pórtico hiperestático: el momento en la base izquierda cambia con la rigidez (|My| con la "
              f"agrietada {abs(rc.res.fuerzas[1][4]):.3f} y con Ig {abs(rc.bruta.fuerzas[1][4]):.3f} kN·m)",
              not np.isclose(rc.res.fuerzas[1][4], rc.bruta.fuerzas[1][4]))

    otro = portico(False)
    comprobar("Sin concreto: un solo análisis (bruta = None)",
              analizar_caso(otro, otro.caso_inicial()).bruta is None)

    resultados = analizar(real)
    rcomb = combinar(real, resultados, comb.predeterminadas(real.sds, real.rho)["C1"])     # 1.4D
    comprobar("Combinación 1.4D: su análisis con Ig = 1.4 × el del caso (U)",
              np.allclose(rcomb.deformacion.U, 1.4 * resultados[real.caso_inicial()].bruta.U, atol=1e-14))


def verificar_interaccion():
    """Correcciones del diagrama de interacción (noviembre de 2026), contra el ACI 318-19:
    - β1 con f'c = 2.5 ksi es 0.85 (Tabla 22.2.2.4.3, PDF p. 401);
    - diámetros nominales de las barras #14 y #18: 1.693 y 2.257 in (Apéndice B, PDF p. 583);
    - fy es un dato: con 40 ksi, Po = 0.85·f'c·(Ag − Ast) + fy·Ast se calcula a mano igual;
    - columna circular (siempre con aros): techo de diseño 0.65·0.80·Po (Tablas 21.2.2 y 22.4.2.1,
      PDF p. 395 y 402);
    - cuantía: 1–8 % y, en pórtico especial, 1–6 % (§10.6.1.1 y §18.7.4.1);
    - unidades: εy = fy/Es no depende de en qué unidad llegue fy (ksi, MPa o kN/m², que es como lo
      manda la interfaz), y el diagrama armado por el puente del modelo (modelo/interaccion.py) es el
      mismo que el calculado directamente en cm y ksi. Es la prueba que faltaba: en noviembre de 2026
      εy salía 14.27 por el camino de la interfaz y el diagrama quedaba inservible."""
    import math
    from calculo.interaccion import circular, rectangular
    from calculo.interaccion.comun import area_barra, beta1, limites_cuantia, propiedades_seccion, ureg
    from modelo import interaccion as puente

    print("\n===== DIAGRAMA DE INTERACCIÓN =====")
    comprobar(f"β1 con f'c = 2.5 ksi: {beta1(2.5 * ureg.ksi)}  (Tabla 22.2.2.4.3: 0.85)",
              beta1(2.5 * ureg.ksi) == 0.85)
    for n, diametro in ((14, 1.693), (18, 2.257)):
        a = area_barra(n).to("inch**2").magnitude
        comprobar(f"Barra #{n}: área {a:.4f} in²  (π·{diametro}²/4 = {math.pi * diametro ** 2 / 4:.4f})",
                  math.isclose(a, math.pi * diametro ** 2 / 4))

    b = h = 16.0                                                  # in
    ast = 8 * math.pi * 0.75 ** 2 / 4                             # 8 barras #6
    sec = propiedades_seccion(b * ureg.inch, h * ureg.inch, 2.5 * ureg.inch, 3, 3, 4 * ureg.ksi, 6, 40 * ureg.ksi)
    _phi, pn, *_ = rectangular.phipnmn(3 * h * ureg.inch, sec)
    po = (0.85 * 4 * (b * h - ast) + 40 * ast) * 0.45359237      # tonf
    comprobar(f"fy = 40 ksi: Po = {pn.magnitude:.3f} tonf  (a mano {po:.3f})", math.isclose(pn.magnitude, po))

    sc = circular.propiedades_circular(20 * ureg.inch, 2.5 * ureg.inch, 8, 4 * ureg.ksi, 8)
    _phi, p_o, _m, phi_p, _pm = circular.phipnmn_circ(60.0, sc)
    comprobar(f"Circular (aros): φPn,max / Po = {phi_p / p_o:.4f}  (esperado 0.65·0.80 = 0.5200)",
              math.isclose(phi_p / p_o, 0.65 * 0.80))
    comprobar(f"Cuantía: {limites_cuantia(False)} y en pórtico especial {limites_cuantia(True)}  (1–8 % y 1–6 %)",
              limites_cuantia(False) == (1.0, 8.0) and limites_cuantia(True) == (1.0, 6.0))

    # εy no depende de la unidad en que llegue fy: 60 ksi = 413.685 MPa = 413 685 kN/m²
    esperado = 60 / 29000
    kn_m2 = ureg.kilonewton / ureg.meter ** 2
    for unidad, fy in (("ksi", 60 * ureg.ksi), ("MPa", 413.6854375901 * ureg.MPa), ("kN/m²", 413685.4375901 * kn_m2)):
        rect = propiedades_seccion(b * ureg.inch, h * ureg.inch, 2.5 * ureg.inch, 3, 3, 4 * ureg.ksi, 6, fy)
        circ = circular.propiedades_circular(20 * ureg.inch, 2.5 * ureg.inch, 8, 4 * ureg.ksi, 8, fy)
        comprobar(f"εy con fy en {unidad}: {rect['epsilon_y']:.7f} y {circ['epsilon_y']:.7f} (circular)  "
                  f"(fy/Es = {esperado:.7f})",
                  math.isclose(rect["epsilon_y"], esperado, rel_tol=1e-9)
                  and math.isclose(circ["epsilon_y"], esperado, rel_tol=1e-9))

    # El diagrama por el camino de la interfaz (Concreto del modelo -> puente) = el directo en cm y ksi
    concreto = next(s.concreto for s in crear_portico().secciones.values()
                    if s.concreto is not None and abs(s.concreto.b - s.concreto.h) < 1e-9)     # la columna 40x40
    por_puente = rectangular.curva(puente.propiedades(concreto))
    directo = rectangular.curva(propiedades_seccion(
        concreto.b * 100 * ureg.cm, concreto.h * 100 * ureg.cm, concreto.d * 100 * ureg.cm, concreto.nx, concreto.ny,
        4 * ureg.ksi, concreto.barra, 60 * ureg.ksi))
    peor = max(float(np.max(np.abs(a - d_))) for a, d_ in zip(por_puente, directo))
    comprobar(f"Columna del ejemplo por el puente del modelo = cálculo directo: Mn máx {por_puente[1].max():.3f} "
              f"y {directo[1].max():.3f} tonf·m (dif. máx {peor:.1e})", peor < 1e-6)


def verificar_combinaciones():
    """Combinaciones por superposición (modelo/analisis.combinar) contra otro método, a mano y
    contra la norma (ASCE 7-05 §2.3.2, PDF p. 34, y §12.4.2.3, PDF p. 156).

    1. Factores de la norma: con SDS = 0.5 y ρ = 1.3, la 5 es 1.3D + 1.3E + L (1.2 + 0.2·SDS = 1.3)
       y la 7 es 0.8D + 1.3E (0.9 − 0.2·SDS = 0.8).
    2. Pórtico con peso propio, carga muerta adicional, viva y viento: 1.2D + 1.6L y 1.2D − 1.6W + L
       sumando resultados deben dar lo mismo que UN análisis con todas las cargas ya multiplicadas
       (y el peso propio × 1.2). Vale porque el análisis es lineal (primer orden). El factor de D
       se aplica a los dos casos tipo D.
    3. Viga simple de 6 m con D = 10, L = 5 y Lr = 4 kN/m y un viento de servicio de 10 kN al centro
       (M = wL²/8 + PL/4 = 4.5w + 1.5P y V = wL/2 + P/2 = 3w + P/2):
       - 1.4D: w = 14 → 63 kN·m y 42 kN;
       - 1.2D + 1.6L + 0.5Lr: w = 12 + 8 + 2 = 22 → 99 kN·m y 66 kN;
       - 1.2D + 1.6Lr + L: w = 12 + 6.4 + 5 = 23.4 → 105.3 kN·m y 70.2 kN;
       - 1.2D + 1.6Lr + 0.8W: w = 18.4 y P = 8 → 94.8 kN·m y 59.2 kN;
       - 1.2D + 1.6W + L + 0.5Lr: w = 19 y P = 16 → 109.5 kN·m y 65 kN (el viento del REP es de
         servicio: va con 1.6, REP 2021 §8.4). L va con 1.0: no se usa la opción de 0.5L.
    4. Las de servicio (ASCE 7-05 Apéndice C, ec. CC-1a, CC-2 y CC-3, PDF p. 413–414), en la misma viga:
       - D + L: w = 15 → 67.5 kN·m y 45 kN;
       - D + 0.5L: w = 12.5 → 56.25 kN·m y 37.5 kN;
       - D + 0.5L + 0.7W: w = 12.5 y P = 7 → 66.75 kN·m y 41 kN.
       No entran en la envolvente ni en los puntos Pu–Mu (comb.aplicables: solo las 13 de resistencia)."""
    print("\n===== COMBINACIONES (SUPERPOSICIÓN) =====")
    pre = comb.predeterminadas(0.5, 1.3)
    norma = comb.resistencia(0.5, 1.3)
    comprobar(f"ASCE 7-05: 13 de resistencia y 4 de servicio, más la carga muerta total: {len(pre) - 1}",
              len(norma) == 13 and len(comb.servicio()) == 4 and len(pre) == 18)
    comprobar(f"3 con L (sin reducir): {pre['C3'].nombre}", pre["C3"].factores == {"D": 1.2, "Lr": 1.6, "L": 1.0})
    comprobar(f"5 con SDS = 0.5 y ρ = 1.3: {pre['C5a'].nombre}  (1.2 + 0.2·SDS = 1.3)",
              pre["C5a"].factores == {"D": 1.3, "E": 1.3, "L": 1.0})
    comprobar(f"7 con SDS = 0.5 y ρ = 1.3: {pre['C7a'].nombre}  (0.9 − 0.2·SDS = 0.8)",
              pre["C7a"].factores == {"D": 0.8, "E": 1.3})

    m = crear_portico()
    adicional = m.caso_inicial()
    viva, viento = m.agregar_caso("", "L"), m.agregar_caso("", "W")
    m.agregar_carga_barra(2, "uniforme", -15.0, "Z")
    m.agregar_carga_barra(4, "uniforme", -8.0, "z", caso=viva)
    m.agregar_carga_barra(2, "puntual", -12.0, "Z", a=1.5, caso=viva)
    m.cargar(5, fy=3.0, mz=2.0, caso=viva)
    m.cargar(3, fx=6.0, caso=viento)
    resultados = analizar(m)
    for clave in ("C2", "C4b"):
        co = pre[clave]
        rc = combinar(m, resultados, co)
        directo = copy.deepcopy(m)             # un solo caso con todas las cargas ya multiplicadas
        directo.casos[adicional].peso_propio = co.factores["D"]
        for c in directo.cargas.values():
            f = co.factores.get(m.casos[c.caso].tipo, 0.0)
            if isinstance(c, CargaNodal):
                c.fuerzas = [f * v for v in c.fuerzas]
            else:
                c.valor *= f
            c.caso = adicional
        for cid in [c for c in directo.casos if c != adicional]:
            del directo.casos[cid]
        rd = analizar_caso(directo, adicional)
        iguales = (np.allclose(rc.res.U, rd.res.U) and np.allclose(rc.res.R, rd.res.R, atol=1e-9)
                   and all(np.allclose(fuerzas_en(m, rc, e)[k], fuerzas_en(directo, rd, e)[k], atol=1e-9)
                           for e in m.elementos for k in ("N", "Vy", "Vz", "T", "My", "Mz")))
        comprobar(f"{co.nombre}: desplazamientos, reacciones y diagramas = análisis directo", iguales)

    v = Modelo()
    v.agregar_material("A", 200e6, 77e6)                      # γ = 0: sin peso propio
    v.agregar_seccion("S", 0.01, 8e-5, 4e-5, 1.6e-4)
    v.agregar_nodo(0, 0, 0)
    v.agregar_nodo(6, 0, 0)
    v.agregar_elemento(1, 2, 1, 1)
    v.restringir(1, phiy=False, phiz=False)                   # apoyo fijo (con torsión)
    v.restringir(2, dx=False, phix=False, phiy=False, phiz=False)
    viva, techo, viento = v.agregar_caso("", "L"), v.agregar_caso("", "Lr"), v.agregar_caso("", "W")
    v.agregar_carga_barra(1, "uniforme", -10.0, "Z")
    v.agregar_carga_barra(1, "uniforme", -5.0, "Z", caso=viva)
    v.agregar_carga_barra(1, "uniforme", -4.0, "Z", caso=techo)
    v.agregar_carga_barra(1, "puntual", -10.0, "Z", a=3.0, caso=viento)
    resultados = analizar(v)
    for clave, w, p in (("C1", 14.0, 0.0), ("C2", 22.0, 0.0), ("C3", 23.4, 0.0), ("C3a", 18.4, 8.0),
                        ("C4a", 19.0, 16.0)):
        r = combinar(v, resultados, pre[clave])
        centro, apoyo = fuerzas_en_x(v, r, 1, 3.0), fuerzas_en_x(v, r, 1, 0.0)
        momento, cortante = w * 6 ** 2 / 8 + p * 6 / 4, w * 6 / 2 + p / 2
        comprobar(f"{pre[clave].nombre}: M centro = {centro['My']:.3f} (a mano {momento:.3f}), "
                  f"V apoyo = {apoyo['Vz']:.3f} (a mano {cortante:.3f})",
                  np.isclose(centro["My"], momento) and np.isclose(apoyo["Vz"], cortante))
    for clave, w, p in (("S1", 15.0, 0.0), ("S2", 12.5, 0.0), ("S3a", 12.5, 7.0)):
        r = combinar(v, resultados, pre[clave])
        centro, apoyo = fuerzas_en_x(v, r, 1, 3.0), fuerzas_en_x(v, r, 1, 0.0)
        momento, cortante = w * 6 ** 2 / 8 + p * 6 / 4, w * 6 / 2 + p / 2
        comprobar(f"{pre[clave].nombre}: M centro = {centro['My']:.3f} (a mano {momento:.3f}), "
                  f"V apoyo = {apoyo['Vz']:.3f} (a mano {cortante:.3f})",
                  np.isclose(centro["My"], momento) and np.isclose(apoyo["Vz"], cortante))
    comprobar("Las de servicio no están entre las aplicables (envolvente y Pu–Mu): solo las 13 de resistencia",
              set(comb.aplicables(v)) == set(norma) and not any(comb.es_servicio(k) for k in comb.aplicables(v)))

    # Envolvente de la misma viga: M al centro = 4.5w + 1.5P en cada combinación de la norma.
    # El mayor es 1.2D + 1.6W + L + 0.5Lr (w = 19, P = 16): 109.5. El menor, 0.9D − 1.6W (w = 9,
    # P = −16, el viento hacia arriba): 40.5 − 24 = 16.5. Y la envolvente no queda por debajo de
    # ninguna combinación en ningún punto, ni por encima en el mínimo.
    env = envolvente(v, resultados, norma)
    vmax, vmin, cmax, cmin = envolvente_en_x(env, 1, "My", 3.0)
    comprobar(f"Envolvente al centro: máx {vmax:.3f} ({cmax}), a mano 109.500 (1.2D + 1.6W + L + 0.5Lr)",
              np.isclose(vmax, 109.5) and cmax == "1.2D + 1.6W + L + 0.5Lr")
    comprobar(f"Envolvente al centro: mín {vmin:.3f} ({cmin}), a mano 16.500 (0.9D - 1.6W)",
              np.isclose(vmin, 16.5) and cmin == "0.9D - 1.6W")
    d = env.barras[1]
    cubre = True
    for co in norma.values():
        rc = combinar(v, resultados, co)
        valores = diagramas.internas(6.0, rc.res.fuerzas[1], rc.cargas_locales.get(1, []), d["x"], d["lado"])
        for k in diagramas.NOMBRES:
            cubre &= bool(np.all(valores[k] <= d[k][0] + 1e-9) and np.all(valores[k] >= d[k][1] - 1e-9))
    comprobar("Envolvente: ninguna combinación se sale del máximo ni del mínimo, en ningún punto", cubre)


def verificar_demandas():
    """Puntos Pu–Mu de una columna para el diagrama de interacción (modelo/analisis.demandas_columna,
    modelo/combinaciones.aplicables y calculo/interaccion/biaxial.curva_direccion).

    1. Columna en voladizo de 3 m (empotrada abajo), sin peso propio. Arriba, D: 100 kN hacia abajo y
       10 kN en +X; L: 50 kN hacia abajo y 5 kN en +X. A mano:
       - 1.4D: Pu = 140 kN en los dos extremos; M abajo = 1.4·10·3 = 42 kN·m y arriba 0;
       - 1.2D + 1.6L: Pu = 120 + 80 = 200 kN; M abajo = (12 + 8)·3 = 60 kN·m;
       - en general, con los factores fD y fL de cada combinación: Pu = 100·fD + 50·fL y
         M abajo = 30·fD + 15·fL (arriba 0).
       Se grafican las 13, aunque Lr, W y E no tengan cargas (valen cero): 0.9D ± 1.6W da Pu = 90 kN
       y M = 27 kN·m, dos veces.
       La fuerza va en X global y el eje local z de una columna es −X: flexiona hacia h, o sea My.
    2. El corte de la superficie en la dirección del momento: en 0° y 90° es la curva de un eje; en
       una sección cuadrada, a 45°, es la curva con θ = 45° (por simetría); y en cualquier dirección
       llega al mismo Po y al mismo techo 0.52·Po (ACI 318-19 Tabla 22.4.2.1, PDF p. 402)."""
    import math
    from calculo.interaccion import biaxial
    from calculo.interaccion.comun import KIP_TF, propiedades_seccion, ureg
    from modelo.analisis import demandas_columna

    print("\n===== PUNTOS Pu–Mu DE UNA COLUMNA =====")
    m = Modelo()
    m.agregar_material("C", e=25e6, g=10e6)
    m.agregar_seccion("S", a=0.16, iy=2.133e-3, iz=2.133e-3, j=3.6e-3)
    m.agregar_nodo(0, 0, 0)
    m.agregar_nodo(0, 0, 3)
    m.agregar_elemento(1, 2, 1, 1)
    m.restringir(1)
    m.cargar(2, fx=10, fz=-100)
    viva = m.agregar_caso("Viva", "L")
    m.cargar(2, fx=5, fz=-50, caso=viva)
    aplican = comb.aplicables(m)
    comprobar(f"Se grafican las 13 combinaciones de la norma, aunque falten Lr, W y E: {len(aplican)}",
              len(aplican) == 13 and comb.MUERTA not in aplican)
    resultados = analizar(m)
    puntos = demandas_columna(m, {k: combinar(m, resultados, c) for k, c in aplican.items()}, 1)
    comprobar(f"Dos puntos por combinación (inferior y superior): {len(puntos)}", len(puntos) == 26)

    def a_mano(p):
        """(Pu, |My|) a mano con los factores de la combinación del punto (lo que no está vale cero)."""
        f = aplican[p.clave].factores
        fd, fl = f.get("D", 0.0), f.get("L", 0.0)
        return 100 * fd + 50 * fl, (30 * fd + 15 * fl) if p.lugar == "inferior" else 0.0

    def igual(p):
        pu, mu = a_mano(p)
        return bool(np.isclose(p.p, pu) and np.isclose(abs(p.my), mu, atol=1e-9) and abs(p.mz) < 1e-9)

    for p in puntos:
        if p.clave in ("C1", "C2", "C6a"):              # a la vista: la 1, la 2 y una sin su carga (W)
            pu, mu = a_mano(p)
            comprobar(f"{p.combinacion}, {p.lugar}: Pu = {p.p:.3f} (a mano {pu:g}), |My| = {abs(p.my):.3f} "
                      f"(a mano {mu:g}), Mz = {p.mz:.1e}", igual(p))
    comprobar("Los 26 puntos: Pu = 100·fD + 50·fL y M abajo = 30·fD + 15·fL (arriba 0), con los factores de "
              "cada combinación", all(igual(p) for p in puntos))

    for nombre, (b, h) in (("40x40", (0.40, 0.40)), ("30x60", (0.30, 0.60))):
        sec = propiedades_seccion(b * ureg.m, h * ureg.m, 0.06 * ureg.m, 3, 4 if h > b else 3, 4 * ureg.ksi, 8)
        for grados in (0, 90) + ((45,) if b == h else ()):
            corte = biaxial.curva_direccion(sec, math.radians(grados))
            curva = biaxial.curva(sec, math.radians(grados), 60)
            dif = max(float(np.abs(np.array(a) - (np.abs(np.array(c)) if i in (1, 3) else np.array(c))).max())
                      for i, (a, c) in enumerate(zip(corte, curva)))      # los momentos, en valor absoluto
            comprobar(f"{nombre}: corte en la dirección {grados}° = curva con θ = {grados}° (dif. máx {dif:.1e})", dif < 1e-6)
        pn, _mn, ppn, _pmn = (np.array(v) for v in biaxial.curva_direccion(sec, math.radians(35)))
        ast = sec["As_total"].to("inch**2").magnitude
        ag = (sec["b"] * sec["h"]).to("inch**2").magnitude
        po = (0.85 * 4 * (ag - ast) + 60 * ast) * KIP_TF
        comprobar(f"{nombre}: corte a 35°, Pn máx = {pn.max():.2f} tonf (Po a mano {po:.2f}) y techo {ppn.max():.2f} "
                  f"(0.52·Po = {0.52 * po:.2f})", np.isclose(pn.max(), po, rtol=0.02) and np.isclose(ppn.max(), 0.52 * po))

    # 3. Por qué el 2D ya no usa la curva con θ: en la 30×60 a 45°, con el mismo φPn, la curva con la
    #    fibra más comprimida hacia θ da más momento que el corte real en esa dirección del momento.
    #    φMn a φPn = 100 tonf, interpolado (φPn crece a lo largo de la curva). sec es la 30×60, la última
    #    del ciclo de arriba.
    _, _, ppn_d, pmn_d = (np.array(v) for v in biaxial.curva_direccion(sec, math.radians(45), 200))
    _, _, ppn_t, pmn_t = (np.array(v) for v in biaxial.curva(sec, math.radians(45), 200))
    m_corte, m_theta = np.interp(100, ppn_d, pmn_d), np.interp(100, ppn_t, np.abs(pmn_t))
    comprobar(f"30x60 a 45°, φPn = 100 tonf: corte real φMn = {m_corte:.2f} y curva con θ = 45° {m_theta:.2f} tonf·m "
              f"(+{(m_theta / m_corte - 1) * 100:.0f} %: la de θ da de más)", m_theta > 1.2 * m_corte)

    # 4. El aviso de puntos fuera (modelo/interaccion.dentro_del_diagrama), contra el corte a 90° de la
    #    30×60: φMn a una altura, interpolado aparte, y puntos a cada lado del borde.
    from modelo.interaccion import dentro_del_diagrama
    _, _, ppn, pmn = (np.array(v) for v in biaxial.curva_direccion(sec, math.radians(90)))
    techo, traccion = ppn.max(), ppn.min()
    m100 = np.interp(100, ppn, pmn)
    casos = (("Pu = 0.1·techo, M = 0", 0.1 * techo, 0.0, True),
             ("Pu = 100 tonf, M = 0.99·φMn", 100, 0.99 * m100, True),
             ("Pu = 100 tonf, M = 1.01·φMn", 100, 1.01 * m100, False),
             ("Pu = 100 tonf, M = 2·φMn", 100, 2 * m100, False),
             ("en el techo, M = 0", techo, 0.0, True),
             ("1 % sobre el techo, M = 0", 1.01 * techo, 0.0, False),
             ("1 % más tracción que la del acero, M = 0", 1.01 * traccion, 0.0, False))
    for texto, pu, mu, esperado in casos:
        dentro = dentro_del_diagrama(ppn, pmn, pu, mu)
        comprobar(f"Aviso, {texto}: {'dentro' if dentro else 'fuera'} (debe quedar {'dentro' if esperado else 'fuera'})",
                  dentro == esperado)


def verificar_seccion_T():
    """Propiedades de la sección T (calculo/concreto.propiedades_T) contra otra forma de calcularlas:
    el rectángulo lleno bf × h menos los dos huecos bajo el ala, (bf − bw) × (h − hf), con las
    inercias tomadas respecto al borde inferior (b·h³/3) y pasadas al centroide (Steiner al revés).
    Vigueta de la hoja del usuario: bw 15, h 45, bf 50, hf 10 cm."""
    from calculo.concreto import propiedades_T
    print("\n===== SECCIÓN T =====")
    bw, h, bf, hf = 0.15, 0.45, 0.50, 0.10
    hueco_b, hueco_h = bf - bw, h - hf
    area = bf * h - hueco_b * hueco_h
    yb = (bf * h ** 2 / 2 - hueco_b * hueco_h ** 2 / 2) / area
    iy = bf * h ** 3 / 3 - hueco_b * hueco_h ** 3 / 3 - area * yb ** 2
    iz = (h * bf ** 3 - hueco_h * (bf ** 3 - bw ** 3)) / 12
    a_t, iy_t, iz_t, j_t, yb_t = propiedades_T(bw, h, bf, hf)
    comprobar(f"A = {a_t * 1e4:.1f} cm² (lleno − huecos: {area * 1e4:.1f})", np.isclose(a_t, area))
    comprobar(f"yb = {yb_t * 100:.3f} cm desde abajo ({yb * 100:.3f})", np.isclose(yb_t, yb))
    comprobar(f"Iy = {iy_t * 1e8:.0f} cm⁴ ({iy * 1e8:.0f}; la hoja de SMath: 187 410)", np.isclose(iy_t, iy))
    comprobar(f"Iz = {iz_t * 1e8:.0f} cm⁴ ({iz * 1e8:.0f})", np.isclose(iz_t, iz))
    comprobar(f"J = {j_t * 1e8:.0f} cm⁴ (suma de ala y alma, positiva)", j_t > 0)
    # Con bf = bw la T es un rectángulo bw × h
    from calculo.concreto import propiedades_rectangulo
    comprobar("T con bf = bw = rectángulo (A, Iy, Iz)",
              np.allclose(propiedades_T(0.3, 0.5, 0.3, 0.1)[:3], propiedades_rectangulo(0.3, 0.5)[:3]))


def verificar_vigueta_continua():
    """Vigueta T del salón, de 3 claros (7.60, 7.55 y 7.43 m), sobre apoyos simples (ejemplos/vigueta.py)
    con 1.2D + 1.6L, contra la ecuación de los tres momentos resuelta aquí:
        M_(i−1)·L_i + 2·M_i·(L_i + L_(i+1)) + M_(i+1)·L_(i+1) = −w·(L_i³ + L_(i+1)³)/4
    con M = 0 en los extremos. Momento positivo de cada claro: con su reacción izquierda
    R = w·L/2 + (M_der − M_izq)/L, M+ = M_izq + R²/(2w). Además, ΣRz = w·ΣL, y la restricción de φx
    del nodo 1 (que evita el giro de la línea sobre su eje) no cambia los momentos. La del pasillo, de
    2 claros (7.55 y 7.43 m, 100 psf): con M = 0 en los extremos la misma ecuación da
    M = −w·(L1³ + L2³) / (8·(L1 + L2)) en el apoyo del medio."""
    from ejemplos.vigueta import (CLAROS_PASILLO, CLAROS_SALON, MUERTA_ADICIONAL, VIVA_PASILLO, VIVA_SALON,
                                  crear_vigueta)
    print("\n===== VIGUETA T CONTINUA, 3 CLAROS =====")
    m = crear_vigueta()
    resultados = analizar(m)
    c2 = comb.todas(m)["C2"]                                   # 1.2D + 1.6L (+ 0.5Lr, que no hay)
    rc = combinar(m, resultados, c2)
    sec, mat = m.secciones[1], m.materiales[1]
    w = 1.2 * (sec.a * mat.gamma + MUERTA_ADICIONAL) + 1.6 * VIVA_SALON
    L = CLAROS_SALON
    a = np.array([[2 * (L[0] + L[1]), L[1]], [L[1], 2 * (L[1] + L[2])]])
    b = -w * np.array([(L[0] ** 3 + L[1] ** 3) / 4, (L[1] ** 3 + L[2] ** 3) / 4])
    mb, mc = np.linalg.solve(a, b)
    apoyos = (0.0, mb, mc, 0.0)
    comprobar(f"wu = 1.2D + 1.6L = {w:.3f} kN/m", w > 0)
    barras = sorted(m.elementos)
    for k, eid in enumerate(barras):
        my = np.asarray(fuerzas_en(m, rc, eid)["My"])
        izq, der = apoyos[k], apoyos[k + 1]
        r = w * L[k] / 2 + (der - izq) / L[k]
        positivo = izq + r ** 2 / (2 * w)
        comprobar(f"Claro {k + 1} ({L[k]} m): M i = {my[0]:.2f}, M j = {my[-1]:.2f}, M+ = {my.max():.2f} kN·m "
                  f"(a mano: {izq:.2f}, {der:.2f}, {positivo:.2f})",
                  np.isclose(my[0], izq, atol=1e-6) and np.isclose(my[-1], der, atol=1e-6)
                  and np.isclose(my.max(), positivo, rtol=1e-3))
    rz = sum(v[2] for v in rc.res.reacciones.values())
    comprobar(f"ΣRz = {rz:.3f} kN (w·ΣL = {w * sum(L):.3f})", np.isclose(rz, w * sum(L)))
    # Con φx restringido en los 4 nodos (en vez de solo el 1) los momentos no cambian
    m2 = crear_vigueta()
    for nid in m2.nodos:
        m2.nodos[nid].apoyo[3] = True
    rc2 = combinar(m2, analizar(m2), comb.todas(m2)["C2"])
    iguales = all(np.allclose(fuerzas_en(m, rc, e)["My"], fuerzas_en(m2, rc2, e)["My"]) for e in barras)
    comprobar("φx en un solo nodo o en los 4: los mismos momentos (no hay torsión aplicada)", iguales)

    p = crear_vigueta(CLAROS_PASILLO, VIVA_PASILLO)
    rp = combinar(p, analizar(p), comb.todas(p)["C2"])
    wp = 1.2 * (sec.a * mat.gamma + MUERTA_ADICIONAL) + 1.6 * VIVA_PASILLO
    l1, l2 = CLAROS_PASILLO
    medio = -wp * (l1 ** 3 + l2 ** 3) / (8 * (l1 + l2))
    mp = np.asarray(fuerzas_en(p, rp, min(p.elementos))["My"])
    comprobar(f"Pasillo, 2 claros, wu = {wp:.3f} kN/m: M en el apoyo del medio = {mp[-1]:.2f} kN·m "
              f"(a mano {medio:.2f})", np.isclose(mp[-1], medio, atol=1e-6))


def verificar_diseno_vigueta():
    """calculo/diseno/viga.py contra la hoja de SMath del usuario (VIGUETAS Y VIGA.sm): vigueta T de
    bw 15, h 45, bf 50, hf 10 cm, f'c 4000 psi, γ 2.4 tonf/m³, recubrimiento 3/4 in, estribo #3, 1 #6
    abajo y 2 #5 arriba. Y el cortante y una T con el bloque en el alma, a mano."""
    from calculo.concreto import PSI, modulos, propiedades_T
    from calculo.diseno import viga as v
    print("\n===== DISEÑO DE LA VIGUETA T (contra el SMath) =====")
    tf, in4 = 9.80665, 0.0254 ** 4                    # kN por tonf; m⁴ por in⁴
    fc, fy = 4000 * PSI, 60000 * PSI
    bw, h, bf, hf = 0.15, 0.45, 0.50, 0.10
    rec, est = 0.75 * 0.0254, v.diametro_barra(3)
    _a, ig, _iz, _j, yb = propiedades_T(bw, h, bf, hf)
    ec = modulos(fc, 2.4 * tf)[0]

    def cerca(valor, smath, tol=5e-5):
        return abs(valor / smath - 1) < tol

    fr, mcr = v.momento_agrietamiento(fc, ig, yb)
    comprobar(f"fr = {fr / PSI:.2f} psi y Mcr+ = {mcr / tf:.4f} tonf·m (SMath 474.34 y 2.1949)",
              cerca(fr / PSI, 474.3416) and cerca(mcr / tf, 2.1949, 1e-4))
    dpos = h - rec - est - v.diametro_barra(6) / 2
    fp = v.flexion(v.area_barra(6), dpos, fc, fy, bf, bw, hf)
    comprobar(f"Positivo: d = {dpos * 100:.2f} cm, c = {fp.c * 100:.4f} cm, εt = {fp.et:.4f}, "
              f"φMn = {fp.phi_mn / tf:.4f} tonf·m (SMath 41.19, 1.1835, 0.1014 y 4.4028)",
              cerca(dpos * 100, 41.19, 1e-4) and cerca(fp.c * 100, 1.1835, 1e-4) and cerca(fp.et, 0.1014, 1e-3)
              and cerca(fp.phi_mn / tf, 4.4028, 1e-4) and fp.phi == 0.9 and not fp.como_t)
    dneg = h - rec - est - v.diametro_barra(5) / 2
    fn = v.flexion(v.area_barra(5, 2), dneg, fc, fy, bw)
    comprobar(f"Negativo: d = {dneg * 100:.4f} cm, c = {fn.c * 100:.4f} cm, εt = {fn.et:.4f}, "
              f"φMn = {fn.phi_mn / tf:.4f} tonf·m (SMath 41.3488, 5.4791, 0.0196 y 5.8645)",
              cerca(dneg * 100, 41.3488) and cerca(fn.c * 100, 5.4791, 1e-4) and cerca(fn.et, 0.0196, 5e-3)
              and cerca(fn.phi_mn / tf, 5.8645, 1e-4))
    comprobar("Las dos controladas por tracción (εt ≥ εty + 0.003, §9.3.3.1)",
              fp.controlada_traccion and fn.controlada_traccion)
    kd, icr = v.inercia_agrietada(v.area_barra(6), dpos, v.ES / ec, bf, bw, hf)
    ie = v.inercia_efectiva(19.19, mcr, ig, icr)
    comprobar(f"Ig = {ig / in4:.2f}, Icr = {icr / in4:.3f} e Ie = {ie / in4:.2f} in⁴ con Ma = 19.19 kN·m "
              f"(SMath 4502.54, 727.458 y 1369.48)",
              cerca(ig / in4, 4502.5386) and cerca(icr / in4, 727.4582) and cerca(ie / in4, 1369.4836))
    comprobar("Ie = Ig si Ma ≤ (2/3)Mcr", v.inercia_efectiva(0.6 * mcr, mcr, ig, icr) == ig)
    comprobar("λΔ = 2 con ξ = 2 (60 meses) y ρ' = 0", v.lambda_delta(v.XI[60]) == 2.0)
    # As,min = 200/fy·bw·d (con 4000 psi manda 200/fy: 3√4000 = 189.7 < 200)
    asmin = v.as_minimo(fc, fy, bw, dpos)
    comprobar(f"As,min = {asmin * 1e4:.3f} cm² (a mano 200/60000·15·41.19 = 2.060)",
              np.isclose(asmin * 1e4, 200 / 60000 * 15 * dpos * 100))
    # Cortante, a mano en lb e in: bw = 5.906 in, d = 16.217 in, As = 0.4418 in², √f'c = 63.246 psi
    bw_in, d_in, as_in = 15 / 2.54, dpos / 0.0254, v.area_barra(6) / 0.0254 ** 2
    va_mano = 2 * 63.2456 * bw_in * d_in * 4.448222e-3                     # kN
    rho_w = as_in / (bw_in * d_in)
    ls = (2 / (1 + d_in / 10)) ** 0.5
    vc_mano = 8 * ls * rho_w ** (1 / 3) * 63.2456 * bw_in * d_in * 4.448222e-3
    va, ea = v.vc(fc, bw, dpos, v.area_barra(6), True)
    vcc, ecc = v.vc(fc, bw, dpos, v.area_barra(6), False)
    comprobar(f"Vc con estribos (a) = {va:.2f} kN y sin estribos (c) = {vcc:.2f} kN, λs = {ls:.4f} "
              f"(a mano {va_mano:.2f} y {vc_mano:.2f})",
              ea == "a" and ecc == "c" and np.isclose(va, va_mano, rtol=1e-4) and np.isclose(vcc, vc_mano, rtol=1e-4))
    # T con el bloque en el alma (losa de 3 cm), a mano: Cf = 0.85f'c(b − bw)hf
    k = 0.85 * fc
    asT, d = v.area_barra(8, 3), 0.40
    cf = k * 0.35 * 0.03
    a = (asT * fy - cf) / (k * 0.15)
    mn = cf * (d - 0.015) + k * 0.15 * a * (d - a / 2)
    ft = v.flexion(asT, d, fc, fy, 0.50, 0.15, 0.03)
    comprobar(f"T con a > hf: a = {ft.a * 100:.3f} cm y Mn = {ft.mn:.2f} kN·m (a mano {a * 100:.3f} y {mn:.2f})",
              ft.como_t and np.isclose(ft.a, a) and np.isclose(ft.mn, mn))
    asr = v.as_requerido(43.64, dpos, fc, fy, bf, bw, hf)
    comprobar(f"As requerido para Mu = 43.64 kN·m: {asr * 1e4:.3f} cm², con φMn = Mu",
              np.isclose(v.flexion(asr, dpos, fc, fy, bf, bw, hf).phi_mn, 43.64, rtol=1e-6))
    # Icr de la T con el eje neutro en el alma, contra la suma de partes hecha aparte
    kdt, icrt = v.inercia_agrietada(asT, d, 8.0, 0.50, 0.15, 0.03)
    resto = 0.50 * 0.03 * (kdt - 0.015) + 0.15 * (kdt - 0.03) ** 2 / 2 - 8.0 * asT * (d - kdt)
    comprobar(f"Icr de la T con kd = {kdt * 100:.2f} cm > hf: momentos estáticos en equilibrio",
              kdt > 0.03 and abs(resto) < 1e-12)
    lim = v.limites_vigueta(bw, h, hf, bf - bw)
    comprobar("Límites de §9.8: 4 in, 3.5·bw, 30 in y max(libre/12, 2 in)",
              np.isclose(lim["ancho_minimo"], 0.1016) and np.isclose(lim["altura_maxima"], 0.525)
              and np.isclose(lim["separacion_maxima"], 0.762) and np.isclose(lim["losa_minima"], 0.0508))
    comprobar("bf efectivo = 50 cm con sw = 35 cm (manda sw/2) y ℓ/18.5 de 7.60 m = 41.08 cm",
              np.isclose(v.ancho_efectivo(bw, hf, 0.35, 7.15), 0.50)
              and np.isclose(v.h_minima(7.60, "un_extremo", fy), 7.60 / 18.5))


def verificar_viga_rectangular():
    """La viga del marco de la tarea contra respaldo/VIGAS.sm: 40 × 70, f'c 4000 psi, rec 1.5 in, estribos #4
    de 2 ramas, 5 #8 abajo y 8 #8 arriba en dos capas (6 corridas y 2 bastones en cada apoyo). Las fórmulas de
    calculo/diseno/viga.py para vigas (capas, εt en dt, cortante con s y s máx) y la sección de viga de
    modelo/concreto.py (capas, nombre, ramas, validaciones, el archivo y uno de la versión 13, con n_corridas)."""
    import json
    import math
    import tempfile
    from pathlib import Path
    from calculo.concreto import PSI, modulos
    from calculo.diseno import viga as v
    from modelo import archivo
    from modelo import concreto as cc
    print("\n===== VIGA RECTANGULAR (contra respaldo/VIGAS.sm) =====")
    tf, pul = 9.80665, v.PULGADA
    fc, fy = 4000 * PSI, 60000 * PSI
    bw, h, rec, de, db = 0.40, 0.70, 1.5 * pul, v.diametro_barra(4), v.diametro_barra(8)

    def cerca(valor, hoja, tol=5e-5):
        return abs(valor / hoja - 1) < tol

    por_capa = v.barras_por_capa(bw, rec, de, db)
    dt_p, d_p = v.peraltes(h, rec, de, db, 5, por_capa)
    dt_n, d_n = v.peraltes(h, rec, de, db, 8, por_capa)
    comprobar(f"Capas (§25.2): {por_capa} #8 por capa con 1 in libre; d+ = {d_p * 100:.2f}, dt− = {dt_n * 100:.2f} "
              f"y d− = {d_n * 100:.2f} cm (hoja 6, 63.65, 63.65 y 62.38)",
              por_capa == 6 and dt_p == d_p and cerca(d_p * 100, 63.65, 1e-4) and cerca(dt_n * 100, 63.65, 1e-4)
              and cerca(d_n * 100, 62.38, 1e-4))
    fp = v.flexion(v.area_barra(8, 5), d_p, fc, fy, bw, dt=dt_p)
    fn = v.flexion(v.area_barra(8, 8), d_n, fc, fy, bw, dt=dt_n)
    comprobar(f"Positivo: a = {fp.a * 100:.4f} cm, c = {fp.c * 100:.4f} cm, εt = {fp.et:.4f}, "
              f"φMn = {fp.phi_mn / tf:.4f} tonf·m (hoja 11.1774, 13.1498, 0.0115 y 55.8478)",
              cerca(fp.a * 100, 11.1774) and cerca(fp.c * 100, 13.1498) and abs(fp.et - 0.0115) < 5e-5
              and cerca(fp.phi_mn / tf, 55.8478) and fp.phi == 0.9)
    comprobar(f"Negativo: c = {fn.c * 100:.4f} cm, εt = {fn.et:.4f} en dt (la capa de afuera), "
              f"Mn = {fn.mn / tf:.4f} tonf·m (hoja 21.0398, 0.0061 y 91.3793)",
              cerca(fn.c * 100, 21.0398) and abs(fn.et - 0.0061) < 5e-5 and cerca(fn.mn / tf, 91.3793)
              and fn.et > v.flexion(v.area_barra(8, 8), d_n, fc, fy, bw).et)
    vc_a = 2 * math.sqrt(fc / PSI) * PSI * bw * d_n         # Tabla 22.5.5.1 (a), la que usa la hoja
    av = v.area_barra(4, 2)
    vs_salon = v.vs_requerido(535.56, vc_a)
    s_salon = v.s_requerida(av, fy, d_n, vs_salon)
    s_pasillo = v.s_requerida(av, fy, d_n, v.vs_requerido(607.71, vc_a))
    comprobar(f"Cortante: Vc (a) = {vc_a / tf:.4f} tonf y s req = {s_salon * 100:.3f} cm en el salón y "
              f"{s_pasillo * 100:.2f} en el pasillo (hoja 22.1903, 13.169 y 11.03)",
              cerca(vc_a / tf, 22.1903) and cerca(s_salon * 100, 13.169, 1e-4) and abs(s_pasillo - 0.1103) < 5e-5)
    largo, ancho = v.s_maxima(vs_salon, fc, bw, d_n)
    bajo = v.s_maxima(2 * math.sqrt(fc / PSI) * PSI * bw * d_n, fc, bw, d_n)
    comprobar(f"s máx (Tabla 9.7.6.2.2): con Vs > 4√f'c·bw·d, {largo * 100:.2f} cm a lo largo (d/4) y "
              f"{ancho * 100:.2f} a lo ancho (el menor de d/2 y 12 in); por debajo, d/2 y d (o 24 in)",
              largo == d_n / 4 and ancho == min(d_n / 2, 12 * pul)
              and bajo == (min(d_n / 2, 24 * pul), min(d_n, 24 * pul)))
    umbral = 0.75 * math.sqrt(fc / PSI) * PSI * bw * d_n
    comprobar("Av,min solo si Vu > φλ√f'c·bw·d (§9.6.3.1); sin Vs (Vc alcanza), s req infinita",
              v.necesita_av_min(umbral * 1.001, fc, bw, d_n) and not v.necesita_av_min(umbral * 0.999, fc, bw, d_n)
              and v.vs_requerido(100.0, vc_a) == 0.0 and v.s_requerida(av, fy, d_n, 0.0) == math.inf)
    comprobar(f"Av,min = {v.av_minimo_por_s(fc, fy, bw) * 0.13 * 1e4:.4f} cm² con s = 13 cm y "
              f"8√f'c·bw·d = {v.vn_maximo(fc, bw, d_n, 0.0):.3f} kN (hoja 0.4333 y 870.451)",
              cerca(v.av_minimo_por_s(fc, fy, bw) * 0.13 * 1e4, 0.4333, 1e-4)
              and cerca(v.vn_maximo(fc, bw, d_n, 0.0), 870.451))
    ec = modulos(fc, 2.4 * tf)[0]
    ig = bw * h ** 3 / 12
    _fr, mcr = v.momento_agrietamiento(fc, ig, h / 2)
    _kd, icr = v.inercia_agrietada(v.area_barra(8, 5), d_p, v.ES / ec, bw)
    ie = v.inercia_efectiva(255.87, mcr, ig, icr)
    lam = v.lambda_delta(v.XI[60], v.area_barra(8, 6) / (bw * d_p))
    comprobar(f"Deflexión: Mcr = {mcr / tf:.4f} tonf·m, Icr = {icr / pul ** 4:.1f} e Ie = {ie / pul ** 4:.1f} in⁴ "
              f"con Ma = 255.87 kN·m y λΔ = {lam:.4f} con las 6 corridas (hoja 10.8942, 11346.0, 11886.6 y 1.2523)",
              cerca(mcr / tf, 10.8942) and cerca(icr / pul ** 4, 11345.9933) and cerca(ie / pul ** 4, 11886.5802)
              and abs(lam - 1.2523) < 5e-5)

    m = Modelo()
    mat = cc.crear_material(m, "", fc=fc, gamma=2.4 * tf)
    datos = dict(b=bw, h=h, n=5, barra=8, n_sup=6, barra_sup=8, rec=rec, estribo=4, s_estribo=0.13, bastones_i=2,
                 bastones_j=2)
    sid = cc.crear_seccion_viga(m, mat, **datos)
    sec = m.secciones[sid]
    c = sec.concreto
    comprobar(f"Sección de viga «{sec.nombre}»: sus d+ y d− (en la cara, con los bastones) son los de la hoja; con "
              "las 6 corridas, una capa (d− = dt−); A e I del rectángulo",
              sec.nombre == "Viga 40x70 5#8 sup 6#8+2 apoyos E#4@13" and cc.peralte_positivo(c) == d_p
              and cc.peraltes_viga(cc.en_cara(c, "i"), True)[1] == d_n and cc.peralte_negativo(c) == dt_n
              and cc.corridas(c) == 6 and sec.iy == bw * h ** 3 / 12)
    pos = cc.barras_viga(c)
    capas = sorted({round(z, 6) for _y, z, _n in pos if z > h / 2})
    afuera = sorted(y for y, z, _n in pos if abs(z - capas[-1]) < 1e-9)
    adentro = sorted(y for y, z, _n in pos if abs(z - capas[0]) < 1e-9)
    comprobar(f"Sus barras: 5 abajo y 8 arriba, 6 en la capa de afuera y 2 abajo de sus esquinas",
              len(pos) == 13 and len(capas) == 2 and len(afuera) == 6 and adentro == [afuera[0], afuera[-1]])
    impares = []                                   # 7 y 9 #8 arriba: 1 y 3 en la segunda capa (pedido del usuario)
    for n_sup in (7, 9):
        pos = cc.barras_viga(cc.concreto_viga(fc, bw, h, 5, 8, n_sup, 8, rec, estribo=4, s_estribo=0.13))
        z_adentro = min(z for _y, z, _n in pos if z > h / 2)
        impares.append(sorted(y for y, z, _n in pos if abs(z - z_adentro) < 1e-9))
    comprobar("Con un número impar en la segunda capa, una va al centro: 7 #8 → 1 al centro; 9 #8 → las esquinas y "
              "el centro", len(impares[0]) == 1 and abs(impares[0][0] - bw / 2) < 1e-12 and len(impares[1]) == 3
              and abs(impares[1][1] - bw / 2) < 1e-12 and abs(impares[1][0] + impares[1][2] - bw) < 1e-12)
    ramas = cc.ramas_viga(cc.concreto_viga(fc, bw, h, 6, 8, 8, 8, rec, estribo=4, s_estribo=0.13, ramas=4))
    comprobar("4 ramas: las 2 del estribo y 2 ganchos sobre barras de adentro, simétricos",
              len(ramas) == 4 and abs(ramas[1] + ramas[2] - bw) < 1e-12 and ramas == sorted(ramas))
    rechazos = 0
    for cambio in ({"n": 1}, {"ramas": 7}, {"b": 0.12}, {"h": 0.15, "n": 12, "n_sup": 12}, {"s_estribo": 0.0},
                   {"bastones_i": -1}, {"n_sup": 1, "bastones_i": 7, "bastones_j": 7}, {"bastones_inf": 2},
                   {"h": 0.30, "bastones_i": 18}):
        try:
            cc.crear_seccion_viga(m, mat, **{**datos, **cambio})
        except ValueError:
            rechazos += 1
    comprobar("Se rechazan: una barra abajo, más ramas que barras, barras que no caben a lo ancho o en la altura, "
              "s = 0, bastones negativos, una sola corrida arriba (§18.6.3.1), bastones de abajo sin largo y bastones "
              "que no caben en la altura", rechazos == 9)
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / "viga.json"
        m.vigas_fragiles = False
        archivo.guardar(m, ruta)
        guardado = json.loads(ruta.read_text(encoding="utf-8"))
        abierto, _vista = archivo.abrir(ruta)
        comprobar(f"Archivo versión {archivo.VERSION_FORMATO}: la viga (ramas y corridas) y «Sostiene elementos que "
                  "se dañan» vuelven iguales",
                  guardado["version_formato"] == archivo.VERSION_FORMATO and abierto.secciones[sid].concreto == c
                  and abierto.vigas_fragiles is False)
        # Versión 13: n_sup eran todas las de arriba y n_corridas las que seguían
        viejo13 = json.loads(json.dumps(guardado))
        sec13 = viejo13["secciones"][str(sid)]["concreto"]
        for clave in cc.CAMPOS_BASTONES:
            sec13.pop(clave, None)
        sec13.update(n_sup=8, n_corridas=6)
        viejo13["version_formato"] = 13
        ruta.write_text(json.dumps(viejo13), encoding="utf-8")
        abierto13, _vista = archivo.abrir(ruta)
        c13 = abierto13.secciones[sid].concreto
        comprobar("Un archivo de la versión 13 (8 #8 arriba, 6 corridas) abre con 6 corridas y 2 bastones en cada "
                  "apoyo de largo ℓn/3", (c13.n_sup, c13.bastones_i, c13.bastones_j, c13.largo_i) == (6, 2, 2, 0.0)
                  and cc.largos_bastones(c13, 0.0, 6.0)[0] == 2.0)
        del guardado["vigas"]
        guardado["version_formato"] = 10
        ruta.write_text(json.dumps(guardado), encoding="utf-8")
        viejo, _vista = archivo.abrir(ruta)
        comprobar("Un archivo de la versión 10 abre con ℓn/480 (sostiene elementos que se dañan)",
                  viejo.vigas_fragiles is True)


def _estribos_del_marco(m, disenos):
    """True si las vigas de los pisos (60 × 75) llevan #4 de 4 ramas y las del techo #3 de 2 ramas, cada uno con
    el fyt de su barra: los #3 de 40 ksi y los #4 de 60 ksi (ejemplos/marco_viguetas.FY_ESTRIBO; decisión del
    usuario, 2026-12-10: más ramas con Ve y §18.6.4.2)."""
    from ejemplos.marco_viguetas import FY_ESTRIBO
    secciones = [m.secciones[m.elementos[eid].seccion].concreto for eid in disenos]
    return all(c.ramas == (4 if abs(c.b - 0.60) < 1e-9 else 2) and abs(c.fyt - FY_ESTRIBO[c.estribo]) < 1e-6
               for c in secciones)


def verificar_ve():
    """El cortante por capacidad (ACI 318-19 §18.6.5, PDF p. 305) a mano, en un pórtico de una crujía (columnas de
    3 m de 50 × 50 empotradas y una viga de 6 m de 30 × 50) con una carga muerta uniforme y sin peso propio:
    - Mpr = T·(d − a/2) con T = As·1.25fy y a = T/(0.85·f'c·b), con las barras de cada cara;
    - en la cara, Ve = (Mpr−i + Mpr+j)/ℓn + wu·ℓn/2, con wu = (1.2 + 0.2SDS)·w (el cortante de gravedad como viga
      simple entre caras, aunque el análisis tenga momentos en los apoyos);
    - Vc = 0 en los extremos cuando el sismo da la mitad o más (§18.6.5.2) y no cuando no;
    - sin pórtico especial no hay Ve;
    y el apoyo lateral de las barras (§18.6.4.2 con §25.7.2.3, PDF p. 304 y 501): 6 barras abajo y arriba con 2
    ramas no cumple; con 4 sí."""
    from calculo.concreto import PSI
    from calculo.diseno import viga as v
    from modelo import concreto as cc
    from modelo import diseno_viga as dv
    print("\n===== CORTANTE POR CAPACIDAD Ve CON Mpr (ACI 318-19 §18.6.5) =====")

    def portico(w, especial=True):
        s = Modelo()
        s.portico_especial = especial
        mat = cc.crear_material(s, "", fc=4000 * PSI, gamma=0.0)
        col, _nueva = cc.buscar_o_crear_seccion(s, mat, 0.50, 0.50, 0.06, 8, 3, 3)
        viga = cc.crear_seccion_viga(s, mat, b=0.30, h=0.50, n=3, barra=6, n_sup=4, barra_sup=6,
                                     rec=1.5 * v.PULGADA, estribo=4, s_estribo=0.10, s_centro=0.20)
        n = [s.agregar_nodo(0, 0, 0), s.agregar_nodo(0, 0, 3), s.agregar_nodo(6, 0, 3), s.agregar_nodo(6, 0, 0)]
        for k in (n[0], n[3]):
            s.restringir(k)
        s.agregar_elemento(n[0], n[1], mat, col)
        s.agregar_elemento(n[3], n[2], mat, col)
        eid = s.agregar_elemento(n[1], n[2], mat, viga)
        s.agregar_carga_barra(eid, "uniforme", -w, "Z", caso=s.caso_inicial())
        return s, disenar_vigas_(s, eid)

    def disenar_vigas_(s, eid):
        return dv.disenar_vigas(s, analizar(s))[eid]

    def mpr_a_mano(c, cuantas, arriba):
        area = v.area_barra(c.barra_sup if arriba else c.barra, cuantas)
        dd = cc.peraltes_viga(cc.en_tramo(c, c.nx, cuantas) if arriba else cc.en_tramo(c, cuantas, c.n_sup), arriba)[1]
        t = area * 1.25 * c.fy
        a = t / (0.85 * c.fc * c.b)
        return t * (dd - a / 2)

    w = 8.0
    s, d = portico(w)
    c = d.concreto
    mas, menos = mpr_a_mano(c, c.nx, False), mpr_a_mano(c, c.n_sup, True)
    wu = (1.2 + 0.2 * s.sds) * w
    ve = (menos + mas) / d.ln + wu * d.ln / 2
    comprobar(f"Mpr+ = {d.mpr['i+']:.2f} y Mpr− = {d.mpr['i−']:.2f} kN·m (a mano {mas:.2f} y {menos:.2f}: T·(d − a/2) "
              "con 1.25fy)", abs(d.mpr["i+"] - mas) < 1e-6 and abs(d.mpr["i−"] - menos) < 1e-6)
    comprobar(f"Ve en la cara = {d.ve.valor:.2f} kN = (Mpr− + Mpr+)/ℓn + wu·ℓn/2 = {ve:.2f} (ℓn = {d.ln:.2f} m, "
              f"wu = (1.2 + 0.2·{s.sds:g})·{w:g}); el cortante de gravedad en la cara, {d.v_grav[0]:.3f} = wu·ℓn/2 = "
              f"{wu * d.ln / 2:.3f}, aunque los apoyos tengan momento",
              abs(d.ve.valor - ve) < 1e-6 and abs(d.v_grav[0] - wu * d.ln / 2) < 1e-6
              and abs(d.vu.valor - ve) < 1e-6 and d.vu.combinacion == dv.NOMBRE_VE)
    extremos = d.zonas[0]
    comprobar(f"Sismo {d.ve_sismo[0]:.1f} kN ≥ ½ Ve: Vc = 0 en los extremos y φVn = 0.75·Vs = {extremos.phi_vn:.2f} kN; "
              f"en el centro, Vc = {d.zonas[1].vc:.2f} kN", d.vc_cero and extremos.vc == 0.0
              and abs(extremos.phi_vn - 0.75 * extremos.vs) < 1e-9 and d.zonas[1].vc > 0)
    _s, pesada = portico(160.0)
    comprobar(f"Con w = 160 kN/m la gravedad pasa de la mitad (sismo {pesada.ve_sismo[0]:.1f} de "
              f"{pesada.ve.valor:.1f} kN): Vc no se anula", not pesada.vc_cero and pesada.zonas[0].vc > 0)
    _s, normal = portico(w, especial=False)
    comprobar("Sin pórtico especial no hay Ve: el cortante de diseño es el de las 13",
              normal.v_ve is None and not normal.mpr and abs(normal.vu.valor - max(normal.v_max)) < 1e-9)
    base = cc.Concreto("viga", 4000 * PSI, 0.06, 6, b=0.60, h=0.75, nx=6, n_sup=6, barra_sup=6,
                       recubrimiento=1.5 * v.PULGADA, estribo=4, s_estribo=0.10)
    from dataclasses import replace
    dos, cuatro = replace(base, ramas=2), replace(base, ramas=4)
    comprobar("§18.6.4.2: 6 barras abajo y arriba con 2 ramas, dos seguidas sin apoyo (no cumple); con 4 ramas, "
              "una de por medio", dv.apoyo_lateral(dos, False)[0] and dv.apoyo_lateral(dos, True)[0]
              and not dv.apoyo_lateral(cuatro, False)[0] and not dv.apoyo_lateral(cuatro, True)[0])


def verificar_diseno_viga():
    """El diseño de las vigas (modelo/diseno_viga.py): en el marco de ejemplo, sus caras, demandas y deflexión, y que
    todas cumplen; la viga de respaldo/VIGAS.sm suelta (40 × 70: φMn± y λΔ dependen solo de la sección) y la
    distancia entre ramas a lo ancho; una viga simple a mano (Mu = 1.4wL²/8, Vu = 1.4wL/2 y Δ = 5wL⁴/384EcIe); y el
    D/C de las columnas (relacion_pm): todas cumplen, coherente con el aviso de puntos fuera."""
    import math
    from pathlib import Path
    from calculo.concreto import PSI
    from calculo.diseno import viga as v
    from modelo import archivo
    from modelo import concreto as cc
    from modelo import interaccion as mi
    from modelo.diseno_viga import disenar_vigas, relaciones
    print("\n===== DISEÑO DE VIGAS Y D/C (marco del ejemplo y la viga de respaldo/VIGAS.sm) =====")
    tf = 9.80665
    m, _vista = archivo.abrir(Path(__file__).resolve().parent.parent / "ejemplos" / "marco viguetas.json")
    res = analizar(m)
    combinados = {k: combinar(m, res, co) for k, co in comb.aplicables(m).items()}
    disenos = disenar_vigas(m, res, combinados)

    def viga(z, y):
        return next(d for eid, d in disenos.items() if abs(m.nodos[m.elementos[eid].ni].z - z) < 1e-9
                    and abs(m.nodos[m.elementos[eid].ni].y - y) < 1e-9)

    salon, pasillo = viga(3.5, 0.0), viga(3.5, 7.7)
    comprobar(f"Caras a media columna (70 × 70): ℓn = {salon.ln:.2f} y {pasillo.ln:.2f} m, con un extremo continuo "
              "(ℓn/18.5)", abs(salon.ln - 7.00) < 1e-9 and abs(pasillo.ln - 2.30) < 1e-9
              and salon.condicion == pasillo.condicion == "un_extremo")
    # Demandas con las secciones del 2026-12-08 (techo a dos aguas, W con el peso propio, vigas de 75 cm como
    # máximo: el salón del 000 es de 55 × 75 y su pasillo de 55 × 60). Con las del 2026-12-07 (40 × 70 y el techo
    # horizontal) eran 625.58, 475.25, 394.29 y 529.32; con las columnas de 50 × 50, las de la hoja. El estribo
    # del salón es #4 de 2 ramas (2026-12-08: 2 ramas como máximo; antes #3 de 4 ramas: s req 20.88 cm, λΔ 1.6674).
    # Después, una sola viga de 60 × 75 en todos los pisos (antes 805.44, 540.20, 388.50 y 522.47; s req 18.40 cm,
    # Ma 218.57 y λΔ 1.6661). Con el suelo de Emilio (clase D, SDS 0.82): con la clase E eran 720.50, 520.62,
    # 530.05 y 655.25, y s req 21.48 cm. Desde el 2026-12-10, el cortante de diseño es el mayor del de las 13 y Ve
    # (§18.6.5, ver verificar_ve): en el salón 697.89 (Vc con la (a)) y en el pasillo 940.17 (Vc = 0); s req con 4
    # ramas #4 (antes, con el Vu de las 13 y 2 ramas, 20.72 cm)
    mu_cara = max(salon.mu_neg_i, salon.mu_neg_j, key=lambda x: x.valor)
    comprobar(f"Salón del piso 000: Mu− = {mu_cara.valor:.2f} kN·m y Vu = {max(salon.v_max):.2f} kN en la cara "
              f"(721.82 y 529.88, con {mu_cara.combinacion}); Ve = {salon.vu.valor:.2f} kN (697.89)",
              abs(mu_cara.valor - 721.82) < 0.01 and abs(max(salon.v_max) - 529.88) < 0.01
              and abs(salon.vu.valor - 697.89) < 0.01 and salon.vu.combinacion.startswith("Ve"))
    # En el pasillo los bastones de cada apoyo llegan de cara a cara: en cada cara hay 4 corridas + 2 + 2 = 8 #8
    # arriba, y con ellas va Mpr− (2026-12-11; antes se tomaban solo los 2 de ese apoyo, 6 #8, y Ve daba 940.17)
    cp = pasillo.concreto
    s8 = cc.en_tramo(cp, cp.nx, cp.n_sup + cp.bastones_i + cp.bastones_j)
    t8 = cc.area_superior(s8) * 1.25 * cp.fy
    a8 = t8 / (0.85 * cp.fc * cp.b)
    mpr8 = t8 * (cc.peraltes_viga(s8, True)[1] - a8 / 2)
    comprobar(f"Pasillo: en la cara, {cc.arriba_en_cara(cp, 'i', pasillo.xi, pasillo.xj)} #8 arriba (los bastones de "
              f"los dos apoyos llegan de cara a cara): Mpr− = {pasillo.mpr['i−']:.2f} kN·m = T(d − a/2) con "
              f"T = 8·Ab·1.25fy, a mano {mpr8:.2f}",
              cc.arriba_en_cara(cp, "i", pasillo.xi, pasillo.xj) == 8 and abs(pasillo.mpr["i−"] - mpr8) < 1e-6
              and abs(pasillo.mpr["j−"] - mpr8) < 1e-6)
    comprobar(f"Pasillo: Mu+ = {pasillo.mu_pos_max.valor:.2f} kN·m (en la cara, con {pasillo.mu_pos_max.combinacion}) y "
              f"Vu = {max(pasillo.v_max):.2f} kN (508.86 y 641.25); Ve = {pasillo.vu.valor:.2f} kN (1066.88, con "
              f"Mpr− de 8 #8)",
              abs(pasillo.mu_pos_max.valor - 508.86) < 0.01 and abs(max(pasillo.v_max) - 641.25) < 0.01
              and abs(pasillo.vu.valor - 1066.88) < 0.01)
    comprobar(f"Salón: s req = {salon.s_requerida * 100:.2f} cm con Vc (a) = {salon.vc:.2f} kN (el mayor de (a) y (b) "
              "de la Tabla 22.5.5.1; el sismo no llega a la mitad de Ve: Vc no se anula); en el pasillo Vc = 0",
              salon.ecuacion_vc == "a" and not salon.vc_cero and 0.2518 < salon.s_requerida < 0.2520
              and pasillo.vc_cero and pasillo.vc == 0.0)
    cs = salon.concreto
    lam = 2 / (1 + 50 * v.area_barra(8, cs.n_sup) / (cs.b * cc.peralte_positivo(cs)))
    comprobar(f"Ma(D) = {salon.ma.valor:.2f} kN·m (221.86) e Ie = {salon.ie / salon.ig:.4f}·Ig; λΔ = "
              f"{salon.lambda_d:.4f} = 2/(1 + 50ρ') = {lam:.4f}, con ρ' de las {cs.n_sup} corridas (las barras de arriba a "
              f"media luz); λΔ·ΔD = {salon.delta_largo * 1000:.2f} mm ≤ ℓn/480 = {salon.ln / 480 * 1000:.2f} mm",
              abs(salon.ma.valor - 221.86) < 0.01 and abs(salon.lambda_d - lam) < 1e-12
              and salon.delta_largo < salon.ln / 480)
    fallan = [(eid, x.nombre) for eid, dv in disenos.items() for x in dv.comprobaciones if x.cumple is False]
    comprobar(f"Todas las vigas del marco cumplen (las {len(disenos)}, con el techo): {fallan}", not fallan)
    comprobar("Pisos con #4 de 4 ramas y techo con #3 de 2 ramas, fyt de 40 ksi en los #3 y de 60 ksi en los #4 "
              "(decisión del usuario)",
              _estribos_del_marco(m, disenos))

    # La viga de respaldo/VIGAS.sm suelta (40 × 70, 5 #8 abajo, 6 #8 corridas arriba y 2 bastones en cada apoyo, de
    # ℓn/3, estribos #4 a 11 cm) en
    # un tramo simple de 3 m con 230 kN/m de muerta: φMn± y λΔ dependen solo de la sección (los de la hoja); con
    # Vs > 4√f'c·bw·d, la Tabla 9.7.6.2.2 pide ramas a no más de 12 in a lo ancho: 2 no cumplen y 3 sí
    def suelta(ramas):
        s = Modelo()
        mat = cc.crear_material(s, "", fc=4000 * PSI, gamma=2.4 * tf)
        sec = cc.crear_seccion_viga(s, mat, b=0.40, h=0.70, n=5, barra=8, n_sup=6, barra_sup=8, rec=1.5 * v.PULGADA,
                                    estribo=4, s_estribo=0.11, ramas=ramas, bastones_i=2, bastones_j=2)
        n1, n2 = s.agregar_nodo(0, 0, 0), s.agregar_nodo(3, 0, 0)
        s.restringir(n1, phiy=False, phiz=False)
        s.restringir(n2, phix=False, phiy=False, phiz=False)
        eid = s.agregar_elemento(n1, n2, mat, sec)
        s.agregar_carga_barra(eid, "uniforme", -230.0, "Z", caso=s.caso_inicial())
        return disenar_vigas(s, analizar(s))[eid]

    dos, tres = suelta(2), suelta(3)
    comprobar(f"Viga de la hoja: φMn+ = {dos.flexion_pos.phi_mn / tf:.4f} y φMn− = {dos.flexion_neg.phi_mn / tf:.4f} "
              f"tonf·m y λΔ = {dos.lambda_d:.4f} (hoja 55.8478, 82.2414 y 1.2523)",
              abs(dos.flexion_pos.phi_mn / tf - 55.8478) < 5e-4 and abs(dos.flexion_neg.phi_mn / tf - 82.2414) < 5e-4
              and abs(dos.lambda_d - 1.2523) < 5e-5)
    fallan = [x.nombre for x in dos.comprobaciones if x.cumple is False]
    comprobar(f"Con Vu = {dos.vu.valor:.1f} kN y 2 ramas no cumple la distancia entre ramas a lo ancho (31.11 > "
              f"30.48 cm) ni, en pórtico especial, el apoyo lateral de sus 5 y 6 barras (§18.6.4.2); con 3 cumple "
              f"la distancia y abajo, pero arriba sus 6 barras no caen sobre el gancho del centro: {fallan}",
              fallan == ["Distancia entre ramas a lo ancho ≤ máx", "Barras abajo con apoyo lateral",
                         "Barras arriba con apoyo lateral"]
              and [x.nombre for x in tres.comprobaciones if x.cumple is False] == ["Barras arriba con apoyo lateral"])

    # Viga simple a mano: 30 × 50, 6 m, articulada en los dos extremos, carga muerta uniforme
    s = Modelo()
    mat = cc.crear_material(s, "", fc=4000 * PSI, gamma=2.4 * tf)
    sec = cc.crear_seccion_viga(s, mat, b=0.30, h=0.50, n=3, barra=6, n_sup=2, barra_sup=5, rec=0.04, estribo=3,
                                s_estribo=0.20)
    n1, n2 = s.agregar_nodo(0, 0, 0), s.agregar_nodo(6, 0, 0)
    s.restringir(n1, phiy=False, phiz=False)
    s.restringir(n2, phix=False, phiy=False, phiz=False)
    eid = s.agregar_elemento(n1, n2, mat, sec)
    s.agregar_carga_barra(eid, "uniforme", -20.0, "Z", caso=s.caso_inicial())
    d = disenar_vigas(s, analizar(s))[eid]
    w = 20.0 + s.secciones[sec].a * s.materiales[mat].gamma
    cs = s.secciones[sec].concreto
    ig = 0.30 * 0.50 ** 3 / 12
    _fr, mcr = v.momento_agrietamiento(cs.fc, ig, 0.25)
    _kd, icr = v.inercia_agrietada(cc.area_inferior(cs), cc.peralte_positivo(cs), v.ES / s.materiales[mat].e, 0.30)
    ie = v.inercia_efectiva(w * 36 / 8, mcr, ig, icr)
    delta = 5 * w * 6 ** 4 / (384 * s.materiales[mat].e * ie)
    comprobar(f"Viga simple: Mu+ = {d.mu_pos.valor:.3f} = 1.4wL²/8 y Vu = {d.vu.valor:.3f} = 1.4wL/2 ({d.mu_pos.combinacion})",
              abs(d.mu_pos.valor - 1.4 * w * 36 / 8) < 1e-6 and abs(d.vu.valor - 1.4 * w * 3) < 1e-6
              and d.condicion == "simple" and d.xi == 0 and d.xj == 6)
    comprobar(f"Viga simple: ΔD = {d.delta_d * 1000:.4f} mm = 5wL⁴/384EcIe = {delta * 1000:.4f} mm con Ie = "
              f"{ie / ig:.4f}·Ig (Ma = wL²/8)", abs(d.delta_d / delta - 1) < 1e-3 and abs(d.ie - ie) < 1e-12)

    # Columnas: D/C P–M radial, coherente con dentro_del_diagrama
    rel = mi.relaciones_columnas(m, combinados)
    col = mi.seccion_columna(m, next(iter(rel)))
    _pn, _mn, fp, fm = mi.curva_en(col, 90)
    borde = max(abs(mi.relacion_pm(fp, fm, p, mm) - 1) for p, mm in zip(fp, fm) if abs(mm) > 1e-6)
    rng = np.random.default_rng(7)
    distintos = 0
    for grados in (0, 45, 90):
        _pn, _mn, fp, fm = mi.curva_en(col, grados)
        for p, mm in zip(rng.uniform(fp.min() * 1.3, fp.max() * 1.3, 300), rng.uniform(0, np.abs(fm).max() * 1.3, 300)):
            r = mi.relacion_pm(fp, fm, p, mm)
            distintos += abs(r - 1) > 1e-6 and (r <= 1) != mi.dentro_del_diagrama(fp, fm, p, mm)
    comprobar(f"relacion_pm: 1 en el borde (desvío {borde:.1e}) y coherente con dentro_del_diagrama en 900 puntos",
              borde < 1e-6 and distintos == 0)
    fuera = sum((r > 1 + 1e-6) != (not mi.dentro_del_diagrama(*mi.curva_en(col, mi.grados_de(col, p.my, p.mz))[2:],
                                                                 p.p, p.m))
                for x in rel.values() for p, r in x.puntos)
    n_barras = 2 * col.nx + 2 * (col.ny - 2)
    rho = n_barras * math.pi * mi.diametro_barra(col.barra) ** 2 / 4 / (col.b * col.h)
    iguales = all(mi.seccion_columna(m, e) == col for e in rel)
    comprobar(f"Columnas del marco ({col.b * 100:.0f} × {col.h * 100:.0f}, {n_barras} #{col.barra}, todas iguales): D/C "
              f"máx {max(x.dc for x in rel.values()):.3f} ≤ 1 con ρ = {rho * 100:.2f} % (1–6 %, ACI 318-19 §18.7.4.1) "
              "y ningún punto fuera del diagrama",
              iguales and fuera == 0 and max(x.dc for x in rel.values()) <= 1 and 0.01 <= rho <= 0.06)
    pintar = relaciones(disenos, rel, "flexion")
    comprobar("Para pintar: flexión, vigas y columnas; cortante, solo vigas",
              set(pintar) == set(disenos) | set(rel) and set(relaciones(disenos, rel, "cortante")) == set(disenos))

    # El D/C a lo largo de las barras (panel Diagrama) y las bandas de color (3D)
    from configuracion import colores
    from modelo.diseno_viga import dc_a_lo_largo
    todas = list(combinados.values())
    desvio = max(max(abs(np.max(dc_a_lo_largo(d, "My", todas)[1]) - d.dc_flexion),
                     abs(np.max(dc_a_lo_largo(d, "Vz", todas)[1]) - d.dc_cortante)) for d in disenos.values())
    comprobar(f"Viga: el máximo del D/C a lo largo de la barra con las 13 es el del diseño (desvío {desvio:.1e})",
              desvio < 1e-12)
    eid = next(iter(rel))
    extremos = []
    for clave, rc in combinados.items():
        x, dc = mi.dc_columna_en(m, rc, eid)
        puntos = {p.lugar: r for p, r in rel[eid].puntos if p.clave == clave}
        extremos += [abs(dc[0] - puntos["inferior"]), abs(dc[-1] - puntos["superior"])]
    comprobar(f"Columna: el D/C P–M a lo largo de la barra coincide en los extremos con el de los puntos Pu–Mu "
              f"(desvío {max(extremos):.1e})", max(extremos) < 1e-12)
    bandas = [colores.banda_dc(r) for r in (0.0, 0.4999, 0.5, 0.6999, 0.7, 0.8999, 0.9, 1.0, 1.0001, 3.0)]
    comprobar(f"Bandas de D/C como ETABS: < 0.5, 0.5–0.7, 0.7–0.9, 0.9–1.0 (1.0 cumple) y > 1.0: {bandas}",
              bandas == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4])

    # El degradado (barras en 3D, su escala y la curva del panel Diagrama) y el D/C a lo largo para pintarlas
    rgb = [tuple(int(c) for c in colores.rgb(k)) for k in colores.colores_dc()]
    g = [tuple(int(c) for c in fila) for fila in colores.degradado_dc([0.0, 0.25, 0.6, 0.8, 0.95, 1.0, 1.0001, 0.7])]
    mezcla = tuple(round((a + b) / 2) for a, b in zip(rgb[1], rgb[2]))
    comprobar(f"Degradado de D/C: puro hasta 0.25 y en 0.6, 0.8 y 0.95–1.0; más de 1.0, el rojo sin mezclar; en 0.7, la "
              f"mitad entre los de 0.6 y 0.8 {g[7]}",
              g[:6] == [rgb[0], rgb[0], rgb[1], rgb[2], rgb[3], rgb[3]] and g[6] == rgb[4]
              and all(abs(a - b) <= 1 for a, b in zip(g[7], mezcla)))
    from modelo.diseno_viga import curvas_dc
    curvas = curvas_dc(disenos, rel, "flexion", m, todas)
    desvio_v = max(abs(np.max(curvas[e][1]) - d.dc_flexion) for e, d in disenos.items())
    desvio_c = max(abs(np.max(curvas[e][1]) - r.dc) for e, r in rel.items())
    cortante = curvas_dc(disenos, rel, "cortante", m, todas)
    comprobar(f"curvas_dc (para el degradado): su máximo es el D/C de cada viga (desvío {desvio_v:.1e}) y de cada "
              f"columna (desvío {desvio_c:.1e}, 9 puntos: su momento es lineal); en cortante, solo las vigas",
              set(curvas) == set(disenos) | set(rel) and desvio_v < 1e-12 and desvio_c < 1e-9
              and set(cortante) == set(disenos))
    import pyvista as pv
    from interfaz.vista3d.dibujo import TRAMOS_DEGRADADO, dibujar_modelo
    pl = pv.Plotter(off_screen=True, window_size=(300, 200))
    viga_d, columna_c = next(iter(disenos)), next(iter(rel))
    dib = dibujar_modelo(pl, m, seccion_real=True, degradado={viga_d: curvas[viga_d], columna_c: curvas[columna_c]})
    lineal = dibujar_modelo(pl, m, seccion_real=False, degradado={viga_d: curvas[viga_d]})
    otra = next(e for e in m.elementos if e not in (viga_d, columna_c))
    tramos = lineal.indice_barra[viga_d]
    distintos = len({tuple(c) for c in lineal.base["barras"][tramos]})
    dib.pintar(seleccion=[("barra", viga_d), ("barra", otra)])
    elegida = dib.mallas["solidos"].cell_data["color"][slice(*dib.indice_solido[viga_d])]
    gris = dib.mallas["solidos"].cell_data["color"][slice(*dib.indice_solido[otra])]
    base = dib.base["solidos"][slice(*dib.indice_solido[viga_d])]
    pl.close()
    comprobar(f"Barras en degradado: la línea en {tramos.stop - tramos.start} tramos ({distintos} colores) y las demás de "
              f"un tramo; elegida, conserva sus colores (las demás elegidas, en gris oscuro)",
              tramos.stop - tramos.start == TRAMOS_DEGRADADO and distintos > 1
              and lineal.indice_barra[otra].stop - lineal.indice_barra[otra].start == 1
              and (elegida == base).all() and (gris == np.array(colores.rgb(colores.SELECCIONADO))).all())


def verificar_estribos_en_zonas():
    """Los estribos de una viga en zonas (modelo/concreto.zonas_viga y modelo/diseno_viga): s de los extremos
    en un largo desde cada cara (2h por defecto, ACI 318-19 §18.6.4.1(a), PDF p. 304) y s del centro. A mano,
    con una viga simple de 6 m (sin columnas: las caras son los nodos) y solo carga muerta: Vu(x) = 1.4w(3 − x),
    φVn de cada zona = 0.75(Vc + Av·fyt·d/s) y el largo necesario x donde 1.4w(3 − x) = φVn del centro."""
    import json
    import tempfile
    from pathlib import Path
    from calculo.concreto import PSI
    from calculo.diseno import viga as v
    from interfaz.vista3d.dibujo import _posiciones_estribos
    from modelo import archivo
    from modelo import concreto as cc
    from modelo.diseno_viga import FYT_MAXIMO_CORTANTE, dc_a_lo_largo, disenar_vigas
    print("\n===== ESTRIBOS EN ZONAS (extremos y centro) =====")
    tf = 9.80665
    s = Modelo()
    mat = cc.crear_material(s, "", fc=4000 * PSI, gamma=2.4 * tf)
    datos = dict(b=0.30, h=0.50, n=3, barra=6, n_sup=2, barra_sup=5, rec=0.04, estribo=4, s_estribo=0.10,
                 s_centro=0.20)
    sid = cc.crear_seccion_viga(s, mat, **datos)
    c = s.secciones[sid].concreto
    otra = cc.crear_seccion_viga(s, mat, **{**datos, "zona_extremo": 1.20})
    uniforme = cc.concreto_viga(c.fc, **{**datos, "s_centro": 0.10})
    en_2h = cc.concreto_viga(c.fc, **{**datos, "zona_extremo": 1.00})
    rechazos = 0
    for cambio in ({"s_centro": 0.05}, {"zona_extremo": -0.5}):
        try:
            cc.crear_seccion_viga(s, mat, **{**datos, **cambio})
        except ValueError:
            rechazos += 1
    comprobar(f"Nombres «{s.secciones[sid].nombre}» y «{s.secciones[otra].nombre}»; con s del centro = s de los "
              "extremos, uniforme; una zona de 2h se guarda como la de por defecto; se rechaza un centro más denso "
              "que los extremos y una zona negativa",
              s.secciones[sid].nombre == "Viga 30x50 3#6 sup 2#5 E#4@10/20"
              and s.secciones[otra].nombre == "Viga 30x50 3#6 sup 2#5 E#4@10/20 zona 120"
              and uniforme.s_centro == 0 and not cc.tiene_zonas(uniforme) and en_2h.zona_extremo == 0
              and cc.zona_extremo(c) == 1.00 and rechazos == 2)
    n1, n2 = s.agregar_nodo(0, 0, 0), s.agregar_nodo(6, 0, 0)
    s.restringir(n1, phiy=False, phiz=False)
    s.restringir(n2, phix=False, phiy=False, phiz=False)
    eid = s.agregar_elemento(n1, n2, mat, sid)
    s.agregar_carga_barra(eid, "uniforme", -95.0, "Z", caso=s.caso_inicial())
    resultados = analizar(s)
    d = disenar_vigas(s, resultados)[eid]
    w = 1.4 * (95.0 + s.secciones[sid].a * s.materiales[mat].gamma)            # 1.4D, kN/m
    dv = cc.peralte_negativo(c)
    fyt = min(c.fyt, FYT_MAXIMO_CORTANTE)
    av = 2 * v.area_barra(4)
    vc, _ec = v.vc(c.fc, c.b, dv, cc.area_superior(c), True)
    phi_e, phi_c = (0.75 * (vc + av * fyt * dv / sep) for sep in (0.10, 0.20))
    ext, cen = d.zonas
    comprobar(f"Zonas: extremos de 0 a 1.00 y de 5.00 a 6.00 m, centro de 1.00 a 5.00 m; φVn = {ext.phi_vn:.2f} y "
              f"{cen.phi_vn:.2f} kN (a mano {phi_e:.2f} y {phi_c:.2f})",
              ext.tramos == [(0.0, 1.0), (5.0, 6.0)] and cen.tramos == [(1.0, 5.0)]
              and abs(ext.phi_vn - phi_e) < 1e-9 and abs(cen.phi_vn - phi_c) < 1e-9)
    comprobar(f"Vu: en la cara {ext.vu.valor:.2f} = 1.4w·3 = {3 * w:.2f} kN y en el borde de la zona "
              f"{cen.vu.valor:.2f} = 1.4w·2 = {2 * w:.2f} kN ({cen.vu.lugar})",
              abs(ext.vu.valor - 3 * w) < 1e-6 and abs(cen.vu.valor - 2 * w) < 1e-6 and "1.00 m" in cen.vu.lugar)
    necesaria = 3 - phi_c / w
    fallan = [(x.grupo, x.nombre) for x in d.comprobaciones if x.cumple is False]
    comprobar(f"El centro no alcanza en el borde ({cen.phi_vn:.1f} < {cen.vu.valor:.1f} kN): la distancia de extremos "
              f"necesaria es {d.zona_necesaria:.4f} m (a mano 3 − φVn/1.4w = {necesaria:.4f}) > 1.00 m; fallan {fallan}",
              abs(d.zona_necesaria - necesaria) < 1e-6 and necesaria > 1.0
              and ("Cortante en el centro", "φ(Vc + Vs) ≥ Vu (en el borde de la zona)") in fallan
              and ("Cortante en los extremos", "Distancia de extremos ≥ la necesaria") in fallan)
    x, dc = dc_a_lo_largo(d, "Vz", [combinar(s, resultados, co) for co in comb.aplicables(s).values()])
    comprobar(f"D/C de cortante = el mayor de las zonas ({d.dc_cortante:.4f}, en el borde: {2 * w / phi_c:.4f}) = el "
              f"máximo a lo largo de la viga ({float(dc.max()):.4f})",
              abs(d.dc_cortante - 2 * w / phi_c) < 1e-9 and abs(float(dc.max()) - d.dc_cortante) < 1e-9)
    s.asignar_seccion(eid, otra)
    d2 = disenar_vigas(s, resultados)[eid]
    comprobar(f"Con zona de 1.20 m (> {necesaria:.3f}) cumple el cortante: Vu en el borde {d2.zonas[1].vu.valor:.2f} = "
              f"1.4w·1.8 ≤ φVn {d2.zonas[1].phi_vn:.2f} kN, y s = 20 cm ≤ d/2 (Tabla 9.7.6.2.2)",
              not [x for x in d2.comprobaciones if x.cumple is False and x.tipo != "informativa"
                   and x.grupo.startswith("Cortante")]
              and abs(d2.zonas[1].vu.valor - 1.8 * w) < 1e-6)
    xs = _posiciones_estribos(cc.zonas_viga(c, 0.0, 6.0), 0.0, 6.0)
    pasos = np.diff(xs)
    comprobar(f"3D: {len(xs)} estribos, el primero a 5 cm de la cara, a no más de 10 cm en los extremos y de 20 cm "
              f"en el centro, uno en cada borde de zona",
              abs(xs[0] - 0.05) < 1e-12 and abs(xs[-1] - 5.95) < 1e-12 and len(xs) == 41
              and pasos[:10].max() <= 0.10 + 1e-12 and pasos[10:30].max() <= 0.20 + 1e-12
              and min(abs(np.array(xs) - 1.0)) < 1e-12 and min(abs(np.array(xs) - 5.0)) < 1e-12)
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / "zonas.json"
        archivo.guardar(s, ruta)
        guardado = json.loads(ruta.read_text(encoding="utf-8"))
        abierto, _vista = archivo.abrir(ruta)
        for sec in guardado["secciones"].values():
            for clave in ("s_centro", "zona_extremo"):
                sec["concreto"].pop(clave, None)
        guardado["version_formato"] = 11
        ruta.write_text(json.dumps(guardado), encoding="utf-8")
        viejo, _vista = archivo.abrir(ruta)
        comprobar(f"Archivo versión {archivo.VERSION_FORMATO}: las zonas vuelven iguales; uno de la versión 11 abre con "
                  "estribos uniformes",
                  guardado["version_formato"] == 11 and archivo.VERSION_FORMATO >= 12
                  and abierto.secciones[sid].concreto == c and abierto.secciones[otra].concreto.zona_extremo == 1.20
                  and not cc.tiene_zonas(viejo.secciones[sid].concreto))


def verificar_acero_por_partes():
    """El acero por partes de las vigas (corridas y bastones, diciembre de 2026): ℓd (ACI 318-19 §25.4.2.4, Ec.
    25.4.2.4a, PDF p. 475) a mano; una viga simple con bastones abajo (el corte donde 1.4w·x(L − x)/2 = φMn de las
    corridas, + el mayor de d y 12db, §9.7.3.3) y una biempotrada con bastones arriba (donde 1.4w(L² − 6Lx + 6x²)/12
    = φMn); φMn en escalón (en la punta del bastón, solo las corridas) y el D/C a lo largo = el del diseño."""
    import math
    from calculo.concreto import PSI
    from calculo.diseno import viga as v
    from modelo import concreto as cc
    from modelo.diseno_viga import dc_a_lo_largo, disenar_vigas, flexion_con, longitud_desarrollo
    print("\n===== ACERO POR PARTES (corridas y bastones) =====")
    pul, fc, fy = v.PULGADA, 4000 * PSI, 60000 * PSI
    # ℓd = (3/40)(fy/λ√f'c)(ψt·ψe·ψs·ψg/((cb + Ktr)/db))·db, (cb + Ktr)/db ≤ 2.5, ≥ 12 in
    arriba = v.longitud_desarrollo(v.diametro_barra(8), fy, fc, 2.5 * pul, superior=True)
    abajo = v.longitud_desarrollo(v.diametro_barra(6), fy, fc, 2.0 * pul)
    corta = v.longitud_desarrollo(v.diametro_barra(3), fy, fc, 3.0 * pul)
    a_mano = 3 / 40 * 60000 / math.sqrt(4000)
    comprobar(f"ℓd: #8 arriba (ψt 1.3, cb 2.5 in) = {arriba / pul:.2f} in (a mano {a_mano * 1.3 / 2.5:.2f}); #6 abajo "
              f"(ψs 0.8, (cb + Ktr)/db = 2.67 → 2.5) = {abajo / pul:.2f} in ({a_mano * 0.8 / 2.5 * 0.75:.2f}); #3 "
              f"con todo a favor, el mínimo de 12 in",
              abs(arriba / pul - a_mano * 1.3 / 2.5) < 1e-9 and abs(abajo / pul - a_mano * 0.8 / 2.5 * 0.75) < 1e-9
              and abs(corta / pul - 12) < 1e-9)
    ktr = v.indice_transversal(2 * v.area_barra(4), 0.15, 4)
    comprobar(f"Ktr = 40·Atr/(s·n) = {ktr * 100:.4f} cm con 2 ramas #4 a 15 cm y 4 barras (Ec. 25.4.2.4b); "
              f"extensión = el mayor de d y 12db (§9.7.3.3)",
              abs(ktr - 40 * 2 * v.area_barra(4) / (0.15 * 4)) < 1e-15
              and v.extension_corte(0.45, v.diametro_barra(8)) == 0.45
              and v.extension_corte(0.20, v.diametro_barra(8)) == 12 * v.diametro_barra(8))

    def viga(empotrada, w, **datos):
        s = Modelo()
        s.poner_sismo(0.5, 1.0, portico_especial=False)
        mat = cc.crear_material(s, "", fc=fc, gamma=0.0)
        sid = cc.crear_seccion_viga(s, mat, b=0.30, h=0.50, rec=0.04, estribo=3, s_estribo=0.15, barra=6,
                                    barra_sup=6, **datos)
        n1, n2 = s.agregar_nodo(0, 0, 0), s.agregar_nodo(6, 0, 0)
        if empotrada:
            s.restringir(n1)
            s.restringir(n2)
        else:
            s.restringir(n1, phiy=False, phiz=False)
            s.restringir(n2, phix=False, phiy=False, phiz=False)
        eid = s.agregar_elemento(n1, n2, mat, sid)
        s.agregar_carga_barra(eid, "uniforme", -w, "Z", caso=s.caso_inicial())
        res = analizar(s)
        return disenar_vigas(s, res)[eid], [combinar(s, res, co) for co in comb.aplicables(s).values()]

    # Viga simple de 6 m, 2 #6 corridas abajo y 2 bastones de 4.00 m centrados, 25 kN/m de muerta (sin peso propio)
    d, todas = viga(False, 25.0, n=2, n_sup=2, bastones_inf=2, largo_inf=4.0)
    c, w = d.concreto, 1.4 * 25.0
    phi = flexion_con(c, 2, False).phi_mn
    x0 = (6 - math.sqrt(36 - 8 * phi / w)) / 2
    ext = max(cc.peraltes_viga(cc.en_tramo(c, 4, 2))[1], 12 * v.diametro_barra(6))
    medio = max(3 - x0 + ext, longitud_desarrollo(c, False, 4))
    nec = d.necesarios["inf"]
    comprobar(f"Simple: las corridas alcanzan hasta x = {x0:.4f} m (1.4w·x(L − x)/2 = φMn = {phi:.2f} kN·m); largo "
              f"necesario = 2·(3 − x + {ext:.3f}) = {2 * medio:.4f} m (programa {nec.largo:.4f}, interpolando entre "
              f"puntos); hacen falta {nec.cantidad} bastones",
              abs(nec.largo - 2 * medio) < 0.005 and nec.cantidad == 2 and not nec.cruza)
    fallan = {x.nombre for x in d.comprobaciones if x.cumple is False}
    # Hasta el 2026-12-10 esta prueba decía "con 4.00 m cumple todo" y pasaba porque cumple era un np.bool_ (y
    # `is False` no lo veía): 4.00 m no llega al largo necesario de arriba (4.81 m) y la flecha de una 30 × 50
    # simple de 6 m con 25 kN/m pasa de ℓn/480. La flexión en escalón sí cumple.
    esperadas = {"Bastones abajo: largo ≥ el necesario", "λΔ·ΔD ≤ ℓn/480"}
    comprobar(f"Simple: con 4.00 m la flexión en escalón cumple (Mu = {d.mu_pos.valor:.2f} ≤ φMn "
              f"{d.flexion_pos.phi_mn:.2f} kN·m en {d.mu_pos.lugar}) y fallan solo el largo de los bastones (4.00 < "
              f"{nec.largo:.2f} m) y la flecha: {sorted(fallan)}",
              fallan == esperadas and d.mu_pos.valor <= d.flexion_pos.phi_mn)
    # Biempotrada de 6 m, 2 #6 corridas arriba y 2 bastones de 1.00 m en cada apoyo, 30 kN/m
    d, todas = viga(True, 30.0, n=3, n_sup=2, bastones_i=2, bastones_j=2, largo_i=1.0, largo_j=1.0)
    c, w = d.concreto, 1.4 * 30.0
    phi = flexion_con(c, 2, True).phi_mn
    x1 = (36 - math.sqrt(36 ** 2 - 24 * (36 - 12 * phi / w))) / 12
    ext = max(cc.peraltes_viga(cc.en_tramo(c, 3, 4), True)[1], 12 * v.diametro_barra(6))
    largo = max(x1 + ext, longitud_desarrollo(c, True, 4))
    ni, nj = d.necesarios["i"], d.necesarios["j"]
    comprobar(f"Biempotrada: las corridas alcanzan desde x = {x1:.4f} m (1.4w(L² − 6Lx + 6x²)/12 = φMn = {phi:.2f}); "
              f"largo necesario = x + {ext:.3f} = {largo:.4f} m (programa {ni.largo:.4f} y {nj.largo:.4f})",
              abs(ni.largo - largo) < 0.005 and abs(nj.largo - largo) < 0.005 and ni.cantidad == nj.cantidad == 1)
    pos, neg = d.phi_mn_en(np.array([0.5, 0.999, 1.0, 3.0, 5.001, 5.5]))
    con4, con2 = flexion_con(c, 4, True).phi_mn, flexion_con(c, 2, True).phi_mn
    comprobar(f"φMn− en escalón: {con4:.2f} kN·m con los bastones (hasta antes de su punta) y {con2:.2f} con las "
              "corridas (en la punta y en el centro)",
              np.allclose(neg, [con4, con4, con2, con2, con4, con4]) and np.allclose(pos, pos[0]))
    traccion = [x for x in d.comprobaciones if x.nombre.startswith("Corte arriba")]
    comprobar(f"Biempotrada: los bastones terminan en tracción y se revisa Vu ≤ ⅔φVn (§9.7.3.5(a)) en los dos: "
              f"{[round(x.valor, 2) for x in traccion]} ≤ {[round(x.limite, 2) for x in traccion]} kN",
              len(traccion) == 2 and all(x.cumple for x in traccion) and abs(traccion[0].valor - w * 2) < 0.5)
    _x, dc = dc_a_lo_largo(d, "My", todas)
    desvio = abs(float(np.max(dc)) - d.dc_flexion)
    comprobar(f"D/C de flexión = el mayor a lo largo de la viga con la capacidad de cada punto ({d.dc_flexion:.4f}, "
              f"desvío {desvio:.1e})", desvio < 1e-12)
    # En 3D: las corridas de nodo a nodo y cada bastón de su nodo a su corte (sin columnas, la cara es el nodo)
    from interfaz.vista3d.dibujo import _tramos_bastones
    s = Modelo()
    mat = cc.crear_material(s, "", fc=fc, gamma=0.0)
    sid = cc.crear_seccion_viga(s, mat, b=0.30, h=0.50, rec=0.04, estribo=3, s_estribo=0.15, barra=6, barra_sup=6,
                                n=3, n_sup=2, bastones_i=3, bastones_j=2, largo_i=1.2, largo_j=0.8, bastones_inf=2,
                                largo_inf=3.0)
    eid = s.agregar_elemento(s.agregar_nodo(0, 0, 0), s.agregar_nodo(6, 0, 0), mat, sid)
    c = s.secciones[sid].concreto
    tramos = _tramos_bastones(s, eid, c, 6.0)
    tipos = [t for *_p, t in cc.barras_viga(c, con_tipo=True)]
    cuenta = {t: tipos.count(t) for t in set(tipos)}
    comprobar(f"En 3D: corridas de 0 a 6 m, los bastones de i hasta 1.2 m, los de j desde 5.2 m y los de abajo de "
              f"1.5 a 4.5 m; {cuenta}",
              tramos["corrida"] == [(0.0, 6.0)] and np.allclose(tramos["baston_i"], [(0.0, 1.2)])
              and np.allclose(tramos["baston_i+baston_j"], [(0.0, 1.2), (5.2, 6.0)])
              and np.allclose(tramos["baston_inf"], [(1.5, 4.5)])
              and cuenta == {"corrida": 5, "baston_i": 1, "baston_i+baston_j": 2, "baston_inf": 2})


def verificar_vigas_continuas():
    """Las vigas continuas (modelo/vigas_continuas.py, despiece continuo): qué se puede unir, el acero que
    unifica (las corridas del claro con más área, en cada apoyo compartido los bastones del lado que más tiene),
    dividir, unir y borrar barras, el archivo (versión 14) y la búsqueda del acero que resiste
    (modelo/armado_viga.py) en el marco del ejemplo: todo lo que revisa el programa cumple."""
    import tempfile
    from pathlib import Path
    from calculo.concreto import PSI
    from ejemplos import marco_viguetas as mv
    from modelo import archivo, edicion
    from modelo import armado_viga as av
    from modelo import concreto as cc
    from modelo import vigas_continuas as vc
    from modelo.diseno_viga import disenar_vigas
    print("\n===== VIGAS CONTINUAS Y BÚSQUEDA DEL ACERO =====")
    m = Modelo()
    mat = cc.crear_material(m, "", fc=4000 * PSI)
    base = dict(b=0.30, h=0.50, rec=0.04, estribo=3, s_estribo=0.15, n=2, barra=6, barra_sup=6)
    a = cc.crear_seccion_viga(m, mat, **base, n_sup=2, bastones_j=2, largo_j=1.2)
    b = cc.crear_seccion_viga(m, mat, **base, n_sup=3, bastones_i=1, largo_i=1.0)
    otra = cc.crear_seccion_viga(m, mat, **{**base, "b": 0.35}, n_sup=2)
    columna = cc.crear_seccion(m, mat, 0.40, 0.40, 0.06, 6, 3, 3)
    nodos = [m.agregar_nodo(x, 0, 3) for x in (0, 6, 12, 18)]
    e1 = m.agregar_elemento(nodos[0], nodos[1], mat, a)
    e2 = m.agregar_elemento(nodos[1], nodos[2], mat, b)
    e3 = m.agregar_elemento(nodos[2], nodos[3], mat, otra)
    pie = m.agregar_nodo(6, 0, 0)
    col = m.agregar_elemento(pie, nodos[1], mat, columna)
    rechazos = 0
    for barras in ([e1], [e1, e3], [e2, e3], [e1, col]):
        try:
            vc.cadena(m, barras)
        except ValueError:
            rechazos += 1
    comprobar("No se unen: una sola barra, barras que no se tocan, otro b × h ni una columna", rechazos == 4)
    gid, cambiadas = vc.unir(m, [e2, e1])
    c1, c2 = vc.seccion(m, e1), vc.seccion(m, e2)
    comprobar(f"Unir: en orden [{e1}, {e2}]; corridas de arriba = las del claro con más área (3 #6) en los dos; en el "
              f"apoyo compartido, los bastones del lado que más tiene (2) a los dos lados",
              m.vigas_continuas[gid] == [e1, e2] and sorted(cambiadas) == [e1, e2] and c1.n_sup == c2.n_sup == 3
              and c1.bastones_j == c2.bastones_i == 2 and c1.largo_j == 1.2 and c2.largo_i == 1.0
              and all(cumple for e in (e1, e2) for _t, cumple, _d in vc.diferencias(m, e)))
    partes = edicion.dividir(m, e2, [3.0])
    comprobar(f"Dividir el elemento {e2}: sus partes {partes} quedan en la viga continua, en orden",
              m.vigas_continuas[gid] == [e1] + partes)
    m.eliminar_elemento(partes[0])
    comprobar("Borrar la barra del medio deja una sola barra a cada lado: la viga continua desaparece",
              gid not in m.vigas_continuas)
    with tempfile.TemporaryDirectory() as tmp:
        marco = mv.crear_marco()
        ruta = Path(tmp) / "continuas.json"
        archivo.guardar(marco, ruta)
        abierto, _vista = archivo.abrir(ruta)
        comprobar(f"Archivo versión {archivo.VERSION_FORMATO}: las vigas continuas del marco vuelven iguales "
                  f"({marco.vigas_continuas})", abierto.vigas_continuas == marco.vigas_continuas
                  and len(marco.vigas_continuas) == 5)
    vc.separar(marco, marco.vigas_continuas[1])
    comprobar("Separar quita la viga continua (las barras quedan con su acero)", 1 not in marco.vigas_continuas)

    m = mv.crear_marco()
    res = analizar(m)
    disenos = disenar_vigas(m, res)
    armados = av.buscar_armado(m, disenos, list(disenos))
    errores = [x.error for x in armados if x.error]
    datos = {e: d for x in armados for e, d in x.datos.items()}
    vc.aplicar(m, datos)
    nuevos = disenar_vigas(m, res)
    fallan = [(e, x.nombre) for e, d in nuevos.items() for x in d.comprobaciones if x.cumple is False]
    iguales = all(len({(vc.seccion(m, e).nx, vc.seccion(m, e).barra, vc.seccion(m, e).n_sup, vc.seccion(m, e).barra_sup)
                       for e in barras}) == 1 for barras in m.vigas_continuas.values())
    comprobar(f"Búsqueda del acero en el marco ({len(armados)} vigas continuas): con lo que encuentra cumple todo lo "
              f"que revisa el programa, con las mismas corridas en cada viga continua; fallan {fallan}",
              not errores and len(armados) == 5 and not fallan and iguales)


def verificar_deriva():
    """La deriva de piso por sismo (modelo/deriva.py, ASCE 7-05 §12.8.6 y Tabla 12.12-1). A mano: una columna
    de concreto en voladizo de 3 m, 40 × 40, con 50 kN laterales en un caso E: δxe = P·L³/(3·E·0.70·Ig) (el
    análisis agrietado, §12.7.3(a)), Δ = Cd·δxe/Ie y Δa/ρ. El marco del ejemplo (Cd 5.5, Ie 1.25, 0.015·hsx,
    ρ 1.3): cumplen todos los pisos. Los datos en el archivo (versión 13) y sus validaciones."""
    import json
    import tempfile
    from pathlib import Path
    from calculo.concreto import PSI
    from modelo import archivo
    from modelo import concreto as cc
    from modelo.deriva import derivas
    from modelo.ejes import desde_nodos
    print("\n===== DERIVA DE PISO POR SISMO (ASCE 7-05 §12.8.6) =====")
    s = Modelo()
    mat = cc.crear_material(s, "", fc=4000 * PSI, gamma=0.0)
    sec = cc.crear_seccion(s, mat, 0.40, 0.40, 0.06, 6, 3, 3)
    n1, n2 = s.agregar_nodo(0, 0, 0), s.agregar_nodo(0, 0, 3)
    s.restringir(n1)
    s.agregar_elemento(n1, n2, mat, sec)
    e = s.agregar_caso("Sismo X", "E")
    s.cargar(n2, fx=50.0, caso=e)
    s.poner_sismo(0.6, 1.3, r=5, cd=5.5, importancia=1.25, coef_deriva=0.015)
    s.ejes = desde_nodos(s)
    filas = derivas(s, analizar(s))
    ig = 0.40 ** 4 / 12
    dxe = 50.0 * 3 ** 3 / (3 * s.materiales[mat].e * 0.70 * ig)
    d = filas[0] if len(filas) == 1 else None
    comprobar(f"Voladizo: δxe = PL³/(3E·0.70Ig) = {dxe * 1000:.3f} mm (programa {d.delta_xe * 1000 if d else 0:.3f}); "
              f"Δ = 5.5·δxe/1.25 = {5.5 * dxe / 1.25 * 1000:.3f} mm; Δa/ρ = 0.015·3000/1.3 = "
              f"{0.015 * 3 / 1.3 * 1000:.2f} mm; solo en X",
              d is not None and d.direccion == "X" and abs(d.delta_xe / dxe - 1) < 1e-9
              and abs(d.deriva - 5.5 * dxe / 1.25) < 1e-12 and abs(d.limite - 0.015 * 3 / 1.3) < 1e-12
              and d.cumple == (d.deriva <= d.limite))

    m, _vista = archivo.abrir(Path(__file__).resolve().parent.parent / "ejemplos" / "marco viguetas.json")
    res = analizar(m)
    filas = derivas(m, res)
    valores = [round(f.deriva * 1000, 1) for f in filas]
    comprobar(f"Marco (Cd {m.cd:g}, Ie {m.importancia:g}, R {m.r_sismo:g}, {m.coef_deriva:g}·hsx, ρ {m.rho:g}): Δ = "
              f"{valores} mm contra {filas[0].limite * 1000:.1f} mm: cumplen todos (con el techo a dos aguas, W con el "
              f"peso propio, una sola viga de 60 × 75 en los pisos y el suelo de Emilio; con la clase E, 29.1, 30.0, 22.7 y 17.5)",
              (m.cd, m.importancia, m.r_sismo, m.coef_deriva) == (5.5, 1.25, 5.0, 0.015)
              and valores == [27.9, 28.8, 21.8, 16.8] and all(f.cumple for f in filas)
              and all(f.direccion == "Y" for f in filas))
    e = next(c for c, caso in m.casos.items() if caso.tipo == "E")
    con_ig = max(abs(res[e].deformacion.U[6 * i + 1]) for i, nid in enumerate(m.nodos) if abs(m.nodos[nid].z - 3.5) < 1e-6)
    comprobar(f"Usa el análisis agrietado: δxe del piso 000 = {filas[0].delta_xe * 1000:.2f} mm (con Ig sería "
              f"{con_ig * 1000:.2f})", abs(filas[0].delta_xe - con_ig) > 1e-3)

    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / "deriva.json"
        archivo.guardar(m, ruta)
        abierto, _vista = archivo.abrir(ruta)
        guardado = json.loads(ruta.read_text(encoding="utf-8"))
        for clave in ("r", "cd", "importancia", "coef_deriva"):
            del guardado["sismo"][clave]
        guardado["version_formato"] = 12
        ruta.write_text(json.dumps(guardado), encoding="utf-8")
        viejo, _vista = archivo.abrir(ruta)
    comprobar("Archivo versión 13: R, Cd, Ie y Δa vuelven iguales; uno de la 12 abre con R 8, Cd 5.5, Ie 1 y 0.020",
              (abierto.r_sismo, abierto.cd, abierto.importancia, abierto.coef_deriva) == (5.0, 5.5, 1.25, 0.015)
              and (viejo.r_sismo, viejo.cd, viejo.importancia, viejo.coef_deriva) == (8.0, 5.5, 1.0, 0.020))
    rechazos = 0
    for datos in ({"cd": 0}, {"importancia": -1}, {"r": float("nan")}, {"coef_deriva": 0.012}):
        try:
            Modelo().poner_sismo(0.5, 1.3, **datos)
        except ValueError:
            rechazos += 1
    comprobar("poner_sismo rechaza Cd = 0, Ie < 0, R no numérico y un Δa/hsx que no está en la Tabla 12.12-1",
              rechazos == 4)


def verificar_marco_techo():
    """El marco del ejemplo con su techo a dos aguas (2026-12-08, el corte de la tarea): la cumbrera 1.12 m sobre
    el alero, a media luz (y = 5.35 m); los aleros de 1.10 m en horizontal con la misma pendiente; la columna del
    medio hasta la viga inclinada; los niveles sin las cotas del techo; Lr por proyección horizontal (× cos θ por
    metro de viga, ASCE 7-05 Ec. 4-2) y el peso sísmico W = cargas de área + peso propio de vigas y columnas
    (§12.7.2, PDF p. 157), con V = Cs·W en la meseta (Cs = SDS·Ie/R)."""
    import math
    from ejemplos import marco_viguetas as mv
    print("\n===== MARCO CON TECHO A DOS AGUAS (ejemplo) =====")
    m = mv.crear_marco()
    punta = 14.0 + 1.12 * (1 - 6.45 / 5.35)          # el alero sigue la pendiente 1.10 m más allá de la columna
    medio = 14.0 + 1.12 * (1 - 2.35 / 5.35)          # la columna del medio, a 2.35 m de la cumbrera
    esperado = [(-1.10, punta), (0.0, 14.0), (5.35, 15.12), (7.70, medio), (10.70, 14.0), (11.80, punta)]
    techo = sorted((n.y, n.z) for n in m.nodos.values() if n.z > 13.0)
    comprobar(f"Techo: aleros a {punta:.3f} m, cumbrera en (5.35, 15.12), columna del medio hasta {medio:.3f} m; "
              f"pendiente {1.12 / 5.35 * 100:.2f} % (θ = {math.degrees(math.atan(1.12 / 5.35)):.2f}°)",
              len(techo) == 6 and all(abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9
                                      for a, b in zip(techo, esperado)))
    niveles = [(n.nombre, n.cota) for n in m.ejes.niveles]
    comprobar(f"Niveles: {[n for n, _c in niveles]} en {[c for _n, c in niveles]} m (sin las cotas del techo "
              "inclinado)", niveles == list(zip(mv.NOMBRES_NIVELES, mv.COTAS)))
    lr = next(c for c, caso in m.casos.items() if caso.tipo == "Lr")
    inclinadas = [eid for eid, el in m.elementos.items() if not m.es_columna(eid)
                  and abs(m.nodos[el.ni].z - m.nodos[el.nj].z) > 1e-6]
    valores = {round(c.valor, 9) for c in m.cargas.values() if c.caso == lr}
    esperada = -mv.Q_LR * mv.ANCHO_TRIB / math.hypot(1.0, 1.12 / 5.35)
    comprobar(f"Lr en las {len(inclinadas)} vigas inclinadas: {esperada:.4f} kN/m por metro de viga (20 psf × 7.60 m × "
              "cos θ, Z global)", len(inclinadas) == 5 and valores == {round(esperada, 9)}
              and all(c.direccion == "Z" and c.barra in inclinadas for c in m.cargas.values() if c.caso == lr))
    propio = area = 0.0
    for eid, el in m.elementos.items():
        ni, nj = m.nodos[el.ni], m.nodos[el.nj]
        largo = math.dist(ni.coords, nj.coords)
        peso = m.secciones[el.seccion].a * m.materiales[el.material].gamma * largo
        if m.es_columna(eid):
            propio += peso / 2 if min(ni.z, nj.z) < 1e-9 else peso    # la mitad de abajo del sótano va a la base
        elif max(ni.z, nj.z) > 1e-9:                                    # sin la viga sísmica (en la base)
            propio += peso
            area += (mv.Q_D_TECHO if max(ni.z, nj.z) > 13.0 else mv.Q_D) * mv.ANCHO_TRIB * largo
    d = mv.datos_sismo(m)
    comprobar(f"W = {d['W']:.2f} kN = cargas de área {area:.2f} + peso propio de vigas y columnas {propio:.2f} "
              f"(sin la viga sísmica ni la mitad de abajo de las columnas del sótano)",
              abs(d["W"] - (area + propio)) < 1e-6 and len(d["pesos"]) == 4)
    # Ss 1.21, S1 0.41 y clase D (los de Emilio, 2026-12-08): Fa 1.016 y Fv 1.59 interpolados en las Tablas 11.4-1
    # y 11.4-2; Cs queda en el tope SD1/(T·R/Ie), en la rama que baja (con la clase E de antes, en la meseta)
    comprobar(f"Clase D: Fa = {d['Fa']:.4f} y Fv = {d['Fv']:.4f} (1.1 − 0.1·0.21/0.25 = 1.0160 y 1.6 − 0.1·0.1 = "
              f"1.5900); SDS = {d['SDS']:.4f} y SD1 = {d['SD1']:.4f}",
              abs(d["Fa"] - 1.016) < 1e-12 and abs(d["Fv"] - 1.59) < 1e-12
              and abs(d["SDS"] - 2 / 3 * 1.016 * 1.21) < 1e-12 and abs(d["SD1"] - 2 / 3 * 1.59 * 0.41) < 1e-12)
    comprobar(f"V = Cs·W = {d['Cs']:.4f} × {d['W']:.2f} = {d['V']:.2f} kN, con Cs = SD1/(T·R/Ie) (el tope, Ec. "
              f"12.8-3; SDS·Ie/R = {d['SDS'] * mv.IE / mv.R:.4f} y mínimo {d['Cs min']:.4f})",
              abs(d["Cs"] - d["SD1"] / (d["T"] * mv.R / mv.IE)) < 1e-12 and abs(d["V"] - d["Cs"] * d["W"]) < 1e-9
              and d["Cs min"] < d["Cs"] < d["SDS"] * mv.IE / mv.R)


def verificar_marco_empotrado():
    """El marco con la base empotrada (ejemplos/marco viguetas empotrado.json), con sus propias secciones: los
    apoyos, que todas sus vigas cumplen con las 13 combinaciones, el D/C P–M de las columnas y la deriva."""
    from pathlib import Path
    from modelo import archivo
    from modelo import interaccion as mi
    from modelo.deriva import derivas
    from modelo.diseno_viga import disenar_vigas
    print("\n===== MARCO CON LA BASE EMPOTRADA (sus secciones, revisadas con el programa) =====")
    m, _vista = archivo.abrir(Path(__file__).resolve().parent.parent / "ejemplos" / "marco viguetas empotrado.json")
    apoyos = [n for n in m.nodos.values() if any(n.apoyo)]
    comprobar(f"Empotrado: {len(apoyos)} apoyos con los 6 GDL restringidos",
              len(apoyos) == 3 and all(all(n.apoyo) for n in apoyos))
    res = analizar(m)
    combinados = {k: combinar(m, res, co) for k, co in comb.aplicables(m).items()}
    disenos = disenar_vigas(m, res, combinados)
    fallan = [eid for eid, d in disenos.items() if d.error or any(c.cumple is False for c in d.comprobaciones)]
    comprobar(f"Empotrado: las {len(disenos)} vigas cumplen todas sus comprobaciones", len(disenos) == 13 and not fallan)
    comprobar("Empotrado: pisos con #4 de 4 ramas y techo con #3 de 2 ramas, los #3 con fyt de 40 ksi y los #4 "
              "con 60 ksi",
              _estribos_del_marco(m, disenos))
    dc = max(r.dc for r in mi.relaciones_columnas(m, combinados).values())
    comprobar(f"Empotrado: D/C P–M máximo de las columnas = {dc:.3f} ≤ 1", dc <= 1.0)
    razon = max(f.deriva / f.limite for f in derivas(m, res))
    comprobar(f"Empotrado: deriva máxima = {razon:.3f} de Δa/ρ", razon <= 1.0)


def verificar_columna_fuerte(empotrado=False):
    """Columna fuerte–viga débil (ACI 318-19 §18.7.3.2, PDF p. 308) en el marco del ejemplo, revisada aquí: el
    programa todavía no la revisa (etapa 4). En cada nudo y en las dos direcciones del sismo, ΣMnc ≥ (6/5)·ΣMnb:
    - Mnb nominal en la cara, con las barras de la sección de viga y, en los pisos, la malla de la loseta
      (ρ = 0.0018, hf = 10 cm) dentro del ancho efectivo de la Tabla 6.3.2.1 cuando está en tracción (R18.7.3.2);
      qué extremo va con Mn+ y cuál con Mn− lo dice el signo de My del caso de sismo;
    - Mnc nominal, de la curva de interacción de la columna, con la Pu de cada combinación sísmica de esa
      dirección en el nudo; la que da el menor ΣMnc.
    Los nudos de la base (−100, los apoyos) no se revisan, articulada o empotrada, como en la hoja de Emilio
    (2026-12-08, pedido del usuario): ahí llega una sola columna y su rótula sobre la cimentación es parte del
    mecanismo que acepta la regla; lo que esta evita es la rótula en las dos puntas de las columnas de un piso.
    Con la base revisada, el articulado pedía 32 #8 (con 28 #8, el mínimo era 1.17). El techo queda exento por
    §18.7.3.1 (la columna no sigue arriba y Pu < Ag·f'c/10)."""
    from calculo.diseno import viga as v
    from ejemplos import marco_viguetas as mv
    from modelo import concreto as cc
    from modelo.diseno_viga import caras
    from modelo.interaccion import curva_en
    base_texto = "empotrado" if empotrado else "articulado"
    print(f"\n===== COLUMNA FUERTE–VIGA DÉBIL (marco del ejemplo {base_texto}, ACI 318-19 §18.7.3.2) =====")
    m = mv.crear_marco(empotrado=empotrado)
    res = analizar(m)
    e = next(k for k, caso in m.casos.items() if caso.tipo == "E")
    sismicas = {k: co for k, co in comb.aplicables(m).items() if co.factores.get("E")}
    rc = {k: combinar(m, res, co) for k, co in sismicas.items()}
    columnas = [k for k in m.elementos if m.es_columna(k)]
    col = m.secciones[m.elementos[columnas[0]].seccion].concreto
    pn, mn, _fp, _fm = curva_en(col, 90)
    orden = np.argsort(pn)
    pn, mn = np.asarray(pn)[orden], np.asarray(mn)[orden]

    def mn_viga(eid, positivo, losa, nid):
        # en la cara, también los bastones del otro apoyo que llegan a ella (el pasillo: de cara a cara)
        c = cc.en_cara(m.secciones[m.elementos[eid].seccion].concreto, "i" if m.elementos[eid].ni == nid else "j",
                       *caras(m, eid))
        if positivo:
            return v.flexion(cc.area_inferior(c), cc.peralte_positivo(c), c.fc, c.fy, c.b).mn
        area, d = cc.area_superior(c), cc.peralte_negativo(c)
        if losa:
            ala = min(8 * 0.10, (geometria(m, eid)[2] - col.b) / 8)       # Tabla 6.3.2.1, a cada lado
            a_losa = 0.0018 * 0.10 * 2 * ala
            d = (area * d + a_losa * (c.h - 0.05)) / (area + a_losa)
            area += a_losa
        return v.flexion(area, d, c.fc, c.fy, c.b).mn

    def pu(rcomb, eid, x):
        return -fuerzas_en_x(m, rcomb, eid, x)["N"]

    razones, exentos, pisos, base = [], [], 0, 0
    for nid, nodo in m.nodos.items():
        abajo = [k for k in columnas if m.elementos[k].nj == nid]
        arriba = [k for k in columnas if m.elementos[k].ni == nid]
        vigas = [k for k, el in m.elementos.items() if k not in columnas and nid in (el.ni, el.nj)]
        if not vigas or not (abajo or arriba):
            continue                                                     # sin columnas
        if any(nodo.apoyo[:3]):
            base += 1                                                    # la base: no se revisa
            continue
        extremos = [(k, geometria(m, k)[2]) for k in abajo] + [(k, 0.0) for k in arriba]
        if not arriba:
            exentos.append(max(pu(r, k, x) for r in rc.values() for k, x in extremos) < 0.1 * col.fc * col.b * col.h)
            continue
        pisos += 1
        for signo in (1, -1):
            suma_b = sum(mn_viga(k, signo * fuerzas_en_x(m, res[e], k, 0.0 if m.elementos[k].ni == nid
                                                         else geometria(m, k)[2])["My"] > 0, bool(abajo), nid)
                         for k in vigas)
            suma_c = min(sum(np.interp(pu(rc[clave], k, x), pn, mn, left=0.0, right=0.0) for k, x in extremos)
                         for clave, co in sismicas.items() if co.factores["E"] * signo > 0)
            razones.append(suma_c / suma_b)
    n_barras = 4 * (col.nx - 1)
    comprobar(f"Columnas {col.b * 100:.0f} × {col.h * 100:.0f} con {n_barras} #{col.barra} ({base_texto}): ΣMnc/ΣMnb ≥ "
              f"6/5 en los {pisos} nudos de los pisos, en las dos direcciones (mínimo {min(razones):.3f}); la base "
              f"({base} apoyos) no se revisa",
              pisos == 9 and base == 3 and n_barras == 16 and min(razones) >= 1.2)
    comprobar(f"Techo exento (§18.7.3.1): la columna no sigue y Pu < Ag·f'c/10 = {0.1 * col.fc * col.b * col.h:.0f} kN "
              f"en sus {len(exentos)} nudos", len(exentos) == 3 and all(exentos))


def verificar_estribos_columna():
    """Estribos de columnas (etapa 4, 2026-12-10): Vc con Nu (Tabla 22.5.5.1, §22.5.5.1.2), so, lo y Ash/s de
    la Tabla 18.7.5.4 a mano, Mpr con 1.25fy del diagrama nominal, Ve con el tope de las vigas del nudo
    (§18.7.6.1.1), Vc = 0 en lo (§18.7.6.2.1), el cortante biaxial (§22.5.1.11), las ramas y hx (§25.7.2.3 y
    §18.7.5.2), las validaciones, el archivo v15 y uno v14, y que todas las columnas de los dos marcos cumplen."""
    import json
    import math
    import tempfile
    from dataclasses import replace
    from pathlib import Path
    from calculo.concreto import PSI
    from calculo.diseno import columna as fcol
    from calculo.diseno import viga as v
    from ejemplos import marco_viguetas as mv
    from modelo import archivo
    from modelo import concreto as cc
    from modelo.diseno_columna import _cortante, disenar_columnas, mpr_columna, mpr_vigas
    from modelo.diseno_viga import mpr as mpr_viga
    from modelo.diseno_viga import caras, seccion_viga
    from modelo.interaccion import curva_en
    print("\n===== ESTRIBOS DE COLUMNAS (ACI 318-19 §18.7.5, §18.7.6, §25.7.2 y Tabla 22.5.5.1) =====")
    pul = v.PULGADA
    # ---- Vc con Nu: [2λ√f'c + Nu/(6Ag)]·bw·d, el término ≤ 0.05f'c, Vc ≥ 0 y ≤ 5√f'c·bw·d
    fc, bw, d, ag = 4000 * PSI, 0.70, 0.624, 0.49
    raiz = math.sqrt(4000) * PSI
    sin, _e = v.vc(fc, bw, d, 0.0, True)
    con, _e = v.vc(fc, bw, d, 0.0, True, nu=1000.0, ag=ag)
    traccion, _e = v.vc(fc, bw, d, 0.0, True, nu=-10000.0, ag=ag)
    comprobar(f"Vc con Nu = 1000 kN: (2√f'c + Nu/6Ag)·bw·d = {con:.2f} kN (a mano "
              f"{(2 * raiz + 1000 / (6 * ag)) * bw * d:.2f}); con Nu = 0, {sin:.2f} (2√f'c·bw·d); con tracción de "
              f"10 000 kN, {traccion:.1f} (Vc ≥ 0)",
              abs(con - (2 * raiz + 1000 / (6 * ag)) * bw * d) < 1e-9 and abs(sin - 2 * raiz * bw * d) < 1e-9
              and traccion == 0.0)
    fc1 = 1000 * PSI                     # con f'c = 1000 psi el tope de 0.05f'c (50 psi) queda por debajo de 5√f'c
    tope, _e = v.vc(fc1, bw, d, 0.0, True, nu=1e5, ag=ag)
    comprobar(f"Nu/(6Ag) ≤ 0.05f'c (§22.5.5.1.2): con f'c = 1000 psi y Nu enorme, Vc = (2√1000 + 50) psi·bw·d = "
              f"{tope:.2f} kN; con 4000 psi, el tope 5√f'c·bw·d",
              abs(tope - (2 * math.sqrt(1000) + 50) * PSI * bw * d) < 1e-9
              and abs(v.vc(fc, bw, d, 0.0, True, nu=1e5, ag=ag)[0] - 5 * raiz * bw * d) < 1e-9)
    # ---- so, lo y el detallado
    comprobar("so = 4 + (14 − hx)/3 in entre 4 y 6 in (Ec. 18.7.5.3): hx = 14, 11, 8 y 5 in dan 4, 5, 6 y 6",
              all(abs(fcol.so(hx * pul) - s * pul) < 1e-12 for hx, s in ((14, 4), (11, 5), (8, 6), (5, 6))))
    comprobar("lo = el mayor de h, ℓu/6 y 18 in (§18.7.5.1): 70 cm con ℓu 2.75 m; ℓu/6 = 60 cm con h 40 y ℓu 3.60; "
              "18 in con h 30 y ℓu 2.00",
              abs(fcol.lo_minima(0.70, 2.75) - 0.70) < 1e-12 and abs(fcol.lo_minima(0.40, 3.60) - 0.60) < 1e-12
              and abs(fcol.lo_minima(0.30, 2.00) - 18 * pul) < 1e-12)
    comprobar("Estribo mínimo (§25.7.2.2): #3 con barras #8 y #10, #4 con #11; s ≤ 16db, 48db y la menor dimensión",
              (fcol.estribo_minimo(8), fcol.estribo_minimo(10), fcol.estribo_minimo(11)) == (3, 3, 4)
              and abs(min(fcol.s_maxima_amarres(v.diametro_barra(8), v.diametro_barra(4), 0.70).values())
                      - 16 * v.diametro_barra(8)) < 1e-12)
    # ---- Ash/s de la Tabla 18.7.5.4, en la columna del marco: 70 × 70, rec libre 1.5 in, f'c 4 ksi, fyt 60 ksi
    fyt = 60000 * PSI
    rec = 1.5 * pul
    bc, ach = 0.70 - 2 * rec, (0.70 - 2 * rec) ** 2
    a = 0.3 * (ag / ach - 1) * fc / fyt * bc
    b = 0.09 * fc / fyt * bc
    req, partes = fcol.ash_por_s(fc, fyt, ag, ach, bc, 1000.0, 16)
    comprobar(f"Ash/s (Tabla 18.7.5.4), 70 × 70 con bc = {bc * 100:.2f} cm: (a) 0.3(Ag/Ach − 1)f'c/fyt·bc = "
              f"{a * 1e4:.2f} y (b) 0.09f'c/fyt·bc = {b * 1e4:.2f} cm²/m: manda (b), {req * 1e4:.2f}; sin (c) con "
              "Pu ≤ 0.3Ag·f'c", abs(req - b) < 1e-12 and abs(partes["a"] - a) < 1e-12 and "c" not in partes)
    pu = 0.35 * ag * fc
    c_mano = 0.2 * 1.0 * 16 / 14 * pu / (fyt * ach) * bc          # kf = 4000/25 000 + 0.6 = 0.76 → 1; kn = 16/14
    req_c, partes_c = fcol.ash_por_s(fc, fyt, ag, ach, bc, pu, 16)
    comprobar(f"Con Pu = 0.35Ag·f'c = {pu:.0f} kN, (c) 0.2·kf·kn·Pu/(fyt·Ach)·bc = {c_mano * 1e4:.2f} cm²/m (kf = 1, "
              f"kn = 16/14) y manda", abs(req_c - c_mano) < 1e-12 and abs(partes_c["c"] - c_mano) < 1e-12
              and fcol.kf(fc) == 1.0 and abs(fcol.kn(16) - 16 / 14) < 1e-12)
    comprobar("Cortante biaxial (§22.5.1.11): 0.6 + 0.6 = 1.2 cumple, 0.8 + 0.8 = 1.6 no, y con una ≤ 0.5 no se suma",
              fcol.interaccion_biaxial(0.6, 0.6) == (True, 1.2) and fcol.interaccion_biaxial(0.8, 0.8)[0] is False
              and fcol.interaccion_biaxial(0.4, 0.95)[0] is True)
    # ---- Las ramas, el apoyo lateral y hx, en la 70 × 70 con 5 barras por cara
    m = mv.crear_marco()
    col = next(s.concreto for s in m.secciones.values() if s.concreto and s.concreto.forma == "rectangular")
    dos, tres = cc.apoyo_columna(replace(col, ramas=2, ramas_b=2)), cc.apoyo_columna(replace(col, ramas=3, ramas_b=3))
    xs, _ys = cc.filas_columna(col)
    comprobar(f"Ramas (§25.7.2.3): con 2 × 2 hay dos barras seguidas sin apoyo y hx = {dos['hx'] * 100:.2f} cm (de "
              f"esquina a esquina); con 3 × 3, una de por medio, hx = {tres['hx'] * 100:.2f} cm y nl = {tres['nl']}",
              dos["seguidas"] and abs(dos["hx"] - (xs[-1] - xs[0])) < 1e-12 and not tres["seguidas"]
              and abs(tres["hx"] - (xs[2] - xs[0])) < 1e-12 and tres["nl"] == 8)
    nombre = m.secciones[m.elementos[next(k for k in m.elementos if m.es_columna(k))].seccion].nombre
    comprobar(f"El marco: la columna se llama «{nombre}»", nombre == "Concreto 70x70 Nx5 Ny5 #8 E#4@10/15 4x4 ramas")
    mat = next(k for k, x in m.materiales.items() if x.fc)
    rechazos = 0
    for malo in ({"estribo": 4, "s_estribo": 0.0}, {"estribo": 4, "s_estribo": 0.10, "ramas": 6},
                 {"estribo": 4, "s_estribo": 0.10, "s_centro": 0.05}):
        try:
            cc.crear_seccion(m, mat, 0.70, 0.70, col.d, 8, 5, 5, estribos=malo)
        except ValueError:
            rechazos += 1
    comprobar("Se rechazan: s = 0, más ramas que barras en la cara y afuera más junto que en lo", rechazos == 3)
    # ---- El diseño en el marco
    res = analizar(m)
    combinados = {k: combinar(m, res, co) for k, co in comb.aplicables(m).items()}
    disenos = disenar_columnas(m, res, combinados)
    d6 = disenos[6]
    dr = d6.direcciones["y"]
    pn, mn, _fp, _fm = curva_en(replace(col, fy=1.25 * col.fy), 0)
    orden = np.argsort(pn)
    p_medio = (d6.pu_min.valor + d6.pu_max.valor) / 2
    en_p = float(np.interp(p_medio, np.asarray(pn)[orden], np.abs(np.asarray(mn))[orden]))
    pn_fy, mn_fy, _f, _m = curva_en(col, 0)
    orden_fy = np.argsort(pn_fy)
    con_fy = float(np.interp(p_medio, np.asarray(pn_fy)[orden_fy], np.abs(np.asarray(mn_fy))[orden_fy]))
    comprobar(f"Mpr de la columna: en P = {p_medio:.0f} kN, el Mn de la curva con 1.25fy ({en_p:.1f} kN·m, {en_p / con_fy:.3f} "
              f"veces el de fy, {con_fy:.1f}) = el del programa con ese P; en el rango de Pu de las 13 "
              f"({d6.pu_min.valor:.0f} a {d6.pu_max.valor:.0f} kN), el mayor: {dr.mpr:.1f} kN·m",
              abs(mpr_columna(col, 0, p_medio, p_medio) - en_p) < 1e-9 and dr.mpr >= en_p and en_p > con_fy)
    el = m.elementos[6]
    vigas = [k for k, e in m.elementos.items() if not m.es_columna(k) and el.nj in (e.ni, e.nj)
             and seccion_viga(m, k) is not None]
    suma = sum(mpr_viga(seccion_viga(m, k), "i" if m.elementos[k].ni == el.nj else "j",
                        geometria(m, k)[0][0][1] * (1 if m.elementos[k].ni == el.nj else -1) > 0, *caras(m, k))
               for k in vigas)
    direccion = np.array(geometria(m, 6)[0][1], dtype=float)
    calculado, columnas = mpr_vigas(m, 6, el.nj, direccion)
    comprobar(f"Ve con el tope de las vigas (§18.7.6.1.1), columna 6: arriba ΣMpr de las vigas = {calculado:.1f} kN·m "
              f"(Mpr− de una + Mpr+ de la otra, {suma:.1f}) entre {columnas} columnas; Ve = (M abajo + M arriba)/ℓu = "
              f"({dr.extremos[0]:.1f} + {dr.extremos[1]:.1f})/{d6.lu:.2f} = {dr.ve:.1f} kN",
              columnas == 2 and abs(max(calculado, suma) - calculado) < 1e-6
              and abs(dr.extremos[1] - min(dr.mpr, calculado / 2)) < 1e-9
              and abs(dr.ve - sum(dr.extremos) / d6.lu) < 1e-9)
    fuera = d6.direcciones["z"]
    comprobar(f"Fuera del plano del marco no llega ninguna viga: sin Ve (queda el Vu del análisis, "
              f"{fuera.vu.valor:.1f} kN)", fuera.ve == 0.0 and not fuera.vc_cero)
    limite = col.b * col.h * col.fc / 20
    comprobar(f"Vc = 0 en lo (§18.7.6.2.1): la menor Pu con sismo, {d6.pu_min_sismo:.0f} kN, < Ag·f'c/20 = "
              f"{limite:.0f} kN y Ve es más de la mitad del cortante de diseño",
              dr.vc_cero and d6.pu_min_sismo < limite
              and next(z for z in dr.zonas if z.zona == "confinada").vc == 0.0
              and next(z for z in dr.zonas if z.zona == "fuera").vc > 0)
    d6.pu_min_sismo = limite + 1.0
    zonas = cc.zonas_columna(col, d6.xi, d6.xj, d6.lo)
    x = np.unique(np.concatenate([np.linspace(d6.xi, d6.xj, 11), [z[1] for z in zonas]]))
    _cortante(m, d6, col, dr, zonas, x)
    comprobar("Con la menor Pu con sismo por encima de Ag·f'c/20, Vc ya no se anula en lo",
              not dr.vc_cero and next(z for z in dr.zonas if z.zona == "confinada").vc > 0)
    # ---- Todas las columnas de los dos marcos cumplen
    for empotrado in (False, True):
        me = mv.crear_marco(empotrado=empotrado)
        re = analizar(me)
        ds = disenar_columnas(me, re, {k: combinar(me, re, co) for k, co in comb.aplicables(me).items()})
        fallan = {eid: [x.nombre for x in dd.comprobaciones if x.cumple is False] for eid, dd in ds.items()}
        fallan = {k: f for k, f in fallan.items() if f or ds[k].error}
        dc = max(dd.dc_cortante for dd in ds.values())
        comprobar(f"Marco {'empotrado' if empotrado else 'articulado'}: las {len(ds)} columnas cumplen sus estribos "
                  f"(#4 de 4 × 4 ramas a 10/15 cm; D/C de cortante máximo {dc:.2f}) {fallan or ''}",
                  len(ds) == 12 and not fallan and dc <= 1.0)
    # ---- Sin pórtico especial: ni Ve ni §18.7
    m.portico_especial = False
    normal = disenar_columnas(m, res, combinados)[6]
    comprobar("Sin pórtico especial no hay Ve ni comprobaciones de §18.7",
              normal.direcciones["y"].ve == 0.0 and not any("18.7" in x.grupo for x in normal.comprobaciones))
    m.portico_especial = True
    # ---- Archivo: v15 de ida y vuelta, y una v14 sin estribos de columna
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / "marco.json"
        archivo.guardar(m, ruta)
        abierto, _vista = archivo.abrir(ruta)
        sid = m.elementos[6].seccion
        comprobar(f"Archivo versión {archivo.VERSION_FORMATO}: los estribos de la columna vuelven iguales",
                  archivo.VERSION_FORMATO == 15 and abierto.secciones[sid].concreto == m.secciones[sid].concreto)
        guardado = json.loads(ruta.read_text(encoding="utf-8"))
        sec = guardado["secciones"][str(sid)]["concreto"]
        sec.pop("ramas_b")
        sec.update(estribo=0, s_estribo=0.0, s_centro=0.0, ramas=2)
        guardado["secciones"][str(sid)]["nombre"] = "Concreto 70x70 Nx5 Ny5 #8"
        guardado["version_formato"] = 14
        ruta.write_text(json.dumps(guardado), encoding="utf-8")
        viejo, _vista = archivo.abrir(ruta)
        c14 = viejo.secciones[sid].concreto
        pista = disenar_columnas(viejo, analizar(viejo))[6]
        comprobar("Un archivo de la versión 14 abre con la columna sin estribos y ramas_b = 2; su revisión pide "
                  "definirlos", c14.estribo == 0 and c14.ramas_b == 2 and pista.error and "Definir" in pista.pista)


def verificar_losa_viguetas():
    """La losa de viguetas de la planta de la tarea (ejemplos/losa_viguetas.py): franjas, casos de viva,
    carga a las vigas (equilibrio), momentos contra la ecuación de los tres momentos, deflexión de un
    claro simple con Ie contra 5wL⁴/384EIe y el archivo (versión 7)."""
    import tempfile
    from pathlib import Path
    from ejemplos.losa_viguetas import MUERTA, VIVA_PASILLO, VIVA_SALON, crear_losa_viguetas
    from calculo.diseno import viga as v
    from modelo import losas as ml
    from modelo.archivo import abrir, guardar
    from modelo.diseno_vigueta import disenar_losa
    print("\n===== LOSA DE VIGUETAS (planta de la tarea, en L) =====")
    m = crear_losa_viguetas()
    r = ml.resumen(m, 1)
    fr = r["franjas"]
    comprobar(f"Dos franjas: {fr[0].nombre} {fr[0].claros} y {fr[1].nombre} {fr[1].claros}",
              len(fr) == 2 and fr[0].claros == [7.60, 7.55, 7.43] and fr[1].claros == [7.55, 7.43])
    comprobar(f"s = 7.30/15 = {r['s'] * 100:.3f} cm y bf = s", np.isclose(r["s"], 7.30 / 15) and np.isclose(r["bf"], r["s"]))
    comprobar("Casos de viva automáticos (§6.4.2): 5 con 3 claros y 3 con 2",
              [c for _n, c in ml.patrones_automaticos(3)] == [(1, 2, 3), (1, 3), (2,), (1, 2), (2, 3)]
              and [c for _n, c in ml.patrones_automaticos(2)] == [(1, 2), (1,), (2,)])
    # Carga a las vigas, en una dirección (§9.8.1.1): la muerta adicional y la viva suman q × área en
    # cada caso (las viguetas a las de apoyo; la franja entre su eje y la primera vigueta, a las laterales)
    cargas = ml.cargas_a_vigas(m)
    area = {pid: (g.u1 - g.u0) * g.claro for pid, g in r["geos"].items()}
    viva = m.caso_viva()
    esperado = {1: MUERTA * sum(area.values()),
                viva: sum(a * (VIVA_SALON if pid <= 3 else VIVA_PASILLO) for pid, a in area.items())}
    for cid, total in esperado.items():
        llega = ml.total_de_cargas(m, cargas[cid])
        comprobar(f"{m.casos[cid].nombre}: a las vigas llegan {llega:.2f} kN = q·área {total:.2f}", np.isclose(llega, total))
    # Peso propio: la losa menos lo que queda sobre las vigas laterales (eso ya es peso de la viga)
    zonas = ml.zonas(m, m.losas[1])
    c = ml.concreto(m, m.losas[1])
    gamma = m.materiales[m.secciones[m.losas[1].seccion].material].gamma
    peso = 0.0
    for pid, g in r["geos"].items():
        z0, z1 = zonas[pid]
        fuera = sum(max(0.0, w - b / 2) for w, b in ((z0 - g.u0, g.ancho_0), (g.u1 - z1, g.ancho_1)))
        peso += ml.peso_por_area(m, m.losas[1]) * (z1 - z0) * g.claro + fuera * c.hf * gamma * g.claro
    llega = ml.total_de_cargas(m, cargas[2])
    comprobar(f"Peso propio de la losa: a las vigas llegan {llega:.2f} kN = losa sin lo de encima de las laterales "
              f"{peso:.2f}", np.isclose(llega, peso))
    # Las laterales: el salón (15 viguetas, s = 7.30/15) deja justo el medio ancho de la viga (0.20 m); el
    # pasillo (5 viguetas en la misma rejilla) deja más, porque su ancho libre no es múltiplo de s
    entre = 23                                      # viga en y = 7.70 entre C y D: salón de un lado, pasillo del otro
    w_pas = zonas[4][0] - r["geos"][4].u0
    w_entre = sum(p[2] for p in cargas[1][entre])
    comprobar(f"Viga lateral {entre} (entre salón y pasillo): muerta adicional {w_entre:.3f} kN/m = q·(0.20 + "
              f"{w_pas:.4f}) = {MUERTA * (0.20 + w_pas):.3f}", np.isclose(w_entre, MUERTA * (0.20 + w_pas)))
    borde = 19                                      # viga en y = 0 entre B y C: borde del salón
    comprobar(f"Viga lateral {borde} (borde del salón): viva {sum(p[2] for p in cargas[viva][borde]):.3f} kN/m = "
              f"q·0.20 = {VIVA_SALON * 0.20:.3f}", np.isclose(sum(p[2] for p in cargas[viva][borde]), VIVA_SALON * 0.20))
    res = analizar(m)
    rz = sum(x[2] for x in res[viva].res.reacciones.values())
    comprobar(f"Carga viva en el 3D: ΣRz = {rz:.2f} kN = {esperado[viva]:.2f}", np.isclose(rz, esperado[viva]))
    # La franja del pasillo con 1.2D + 1.6L: el M del apoyo del medio, con la ecuación de los tres momentos
    sv = ml.sistemas(m, 1)[1]
    sec = next(iter(sv.modelo.secciones.values()))
    mat = next(iter(sv.modelo.materiales.values()))
    wu = 1.2 * (sec.a * mat.gamma + MUERTA * sv.s) + 1.6 * VIVA_PASILLO * sv.s
    l1, l2 = sv.franja.claros
    rs = analizar(sv.modelo)
    rc = combinar(sv.modelo, rs, comb.todas(sv.modelo)["C2"], sv.casos_de((1, 2)))
    medio = fuerzas_en(sv.modelo, rc, 1)["My"][-1]
    comprobar(f"Pasillo, 1.2D + 1.6L: M del apoyo del medio = {medio:.2f} kN·m (a mano "
              f"{-wu * (l1 ** 3 + l2 ** 3) / (8 * (l1 + l2)):.2f})", np.isclose(medio, -wu * (l1 ** 3 + l2 ** 3) / (8 * (l1 + l2))))
    d = disenar_losa(m, 1)
    comprobar(f"Mu+ = {d.mu_pos.valor:.2f}, Mu− = {d.mu_neg.valor:.2f} kN·m y Vu = {d.vu.valor:.2f} kN: mandan en el "
              f"pasillo ({d.mu_pos.franja}, {d.mu_neg.franja})", d.mu_pos.franja.startswith("Franja B")
              and d.mu_neg.franja.startswith("Franja B") and not d.error)

    # Un solo claro (paño de salón B–C solo): Δ(D) con Ie contra 5wL⁴/384EIe
    m1 = crear_losa_viguetas()
    for pid in list(m1.losas[1].panos)[1:]:
        m1.eliminar_pano(pid)
    m1.losas[1].sostenida = 0.0
    d1 = disenar_losa(m1, 1)
    f1 = d1.franjas[0]
    sv1 = f1.sistema
    w = sec.a * mat.gamma + MUERTA * sv1.s
    largo = sv1.franja.claros[0]
    ma = w * largo ** 2 / 8
    ie = v.inercia_efectiva(ma, d1.mcr_pos, d1.ig, d1.icr_pos)
    mano = 5 * w * largo ** 4 / (384 * mat.e * ie)
    from modelo.diseno_vigueta import _deflexiones, niveles
    calc = float(_deflexiones(sv1, f1.ie, d1.ig, niveles(m1.losas[1]))["D"][("", ())][0].max())
    comprobar(f"Claro simple: Ma = wL²/8 = {f1.ma['D'][0]:.2f} kN·m (a mano {ma:.2f}); Δ(D) con Ie = {calc * 1000:.3f} mm "
              f"(5wL⁴/384EIe = {mano * 1000:.3f})", np.isclose(f1.ma["D"][0], ma) and np.isclose(calc, mano, rtol=1e-4))
    # En un claro simple todo es máximo al centro: Δ largo = λΔ·Δ(D) + ΔL, con λΔ = 2 (ξ = 2, ρ' = 0)
    comprobar(f"Con la viva sostenida en 0: Δ largo = 2·Δ(D) + ΔL = {f1.delta_largo[0].valor * 1000:.3f} mm",
              np.isclose(f1.delta_largo[0].valor, 2.0 * calc + f1.delta_l[0].valor, rtol=1e-3))
    # Archivo (versión 8): se guarda y se abre igual
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / "losa.json"
        guardar(m, ruta)
        m2, _ = abrir(ruta)
    comprobar("Archivo: la losa, sus paños y el caso Carga viva vuelven iguales",
              m2.losas == m.losas and m2.caso_viva() == m.caso_viva() and ml.resumen(m2, 1)["s"] == r["s"])
    # Borrar una viga de apoyo borra sus paños
    m3 = crear_losa_viguetas()
    apoyo = m3.losas[1].panos[4].apoyo_a[0]
    m3.eliminar_elemento(apoyo)
    comprobar(f"Borrar la viga {apoyo} borra los paños que se apoyan en ella (quedan {sorted(m3.losas[1].panos)})",
              all(apoyo not in p.apoyo_a + p.apoyo_b for p in m3.losas[1].panos.values()))


def verificar_reparto_parcial():
    """Una viga de apoyo que queda entre dos franjas distintas (sin nodo donde cambia la franja): cada
    franja carga su parte, como carga parcial. Antes había que partir la viga."""
    from modelo import concreto as cc
    from modelo import losas as ml
    print("\n===== LOSA: VIGA DE APOYO ENTRE DOS FRANJAS =====")
    m = Modelo()
    conc = cc.crear_material(m, "", fc=4000 * 6.894757293168361, gamma=23.536)
    vg = cc.crear_seccion(m, conc, 0.30, 0.50, 0.06, 6, 3, 2)
    vt = cc.crear_seccion_T(m, conc, 0.15, 0.45, 0.50, 0.10, 0.0, 6, 1, rec=0.02)
    nodo = {}
    for x, y in ((0, 0), (0, 6), (5, 0), (5, 3), (5, 6), (10, 0), (10, 3)):
        nodo[(x, y)] = m.agregar_nodo(x, y, 3.0)
        m.restringir(nodo[(x, y)])

    def viga(p, q):
        return m.agregar_elemento(nodo[p], nodo[q], conc, vg)

    a1 = viga((0, 0), (0, 6))          # apoyo en x = 0: una sola barra de y = 0 a 6, sin nodo en y = 3
    a2 = viga((5, 0), (5, 3))          # apoyo en x = 5: dos barras, partida en y = 3
    viga((5, 3), (5, 6))
    a3 = viga((10, 0), (10, 3))        # apoyo en x = 10: solo de y = 0 a 3
    for p, q in (((0, 0), (5, 0)), ((5, 0), (10, 0)), ((0, 6), (5, 6)), ((5, 3), (10, 3))):
        viga(p, q)                     # las laterales
    lid = m.agregar_losa("L", vt, 10)
    m.agregar_pano(lid, a1, a2, 2.0, 3.0)          # de y = 0 a 6 (el apoyo en x = 5 sigue en línea)
    m.agregar_pano(lid, a2, a3, 2.0, 3.0)          # de y = 0 a 3
    fr = ml.franjas(m, m.losas[lid])
    cargas = ml.cargas_a_vigas(m)
    partes = sorted(cargas[1][a1])
    comprobar(f"Dos franjas ({', '.join(f.nombre for f in fr)}) y la viga {a1} (de 0 a 6 m, sin nodo en 3 m) "
              f"recibe {len(partes)} cargas parciales: {[(round(a, 3), round(b, 3)) for a, b, _w in partes]}",
              len(fr) == 2 and len(partes) == 2 and all(b - a < 6 - 1e-6 for a, b, _w in partes))
    area = 5 * 6 + 5 * 3
    llega = ml.total_de_cargas(m, cargas[1])
    comprobar(f"Muerta adicional: {llega:.2f} kN = q·área = {2.0 * area:.2f}", np.isclose(llega, 2.0 * area))
    rz = sum(x[2] for x in analizar(m)[1].res.reacciones.values())
    comprobar(f"El 3D con las cargas parciales: ΣRz de la muerta adicional = {rz:.2f} kN = {llega:.2f}",
              np.isclose(rz, llega))


def verificar_carga_trapezoidal():
    """La carga trapezoidal (lineal de w1 en a a w2 en b) contra fórmulas de libro: la triangular en
    una barra biempotrada y en una viga simple, la uniforme parcial contra muchas puntuales (otra
    forma de integrar) y la equivalencia con la uniforme."""
    from calculo.rigidez.empotramiento import empotramiento, equivalentes_puntual
    print("\n===== CARGA TRAPEZOIDAL =====")
    L, w = 6.0, 10.0
    fef = empotramiento(L, [("trapezoidal", [[0, 0, 0], [0, 0, -w]], (0.0, L))])
    comprobar(f"Triangular biempotrada (0 → {w:g} kN/m, L = {L:g} m): Vi = {fef[2]:.3f}, Vj = {fef[8]:.3f} kN "
              f"(3wL/20 = {3 * w * L / 20:.3f}, 7wL/20 = {7 * w * L / 20:.3f}); |Mi| = {abs(fef[4]):.3f}, "
              f"|Mj| = {abs(fef[10]):.3f} kN·m (wL²/30 = {w * L ** 2 / 30:.3f}, wL²/20 = {w * L ** 2 / 20:.3f})",
              np.allclose([fef[2], fef[8], -fef[4], fef[10]], [3 * w * L / 20, 7 * w * L / 20, w * L ** 2 / 30,
                                                                w * L ** 2 / 20]))
    q = [1.5, -2.0, -7.0]
    comprobar("Trapezoidal con w1 = w2 en toda la barra = uniforme (las 12 FEF)",
              np.allclose(empotramiento(L, [("trapezoidal", [q, q], (0.0, L))]), empotramiento(L, [("uniforme", q, None)])))
    a, b, n = 1.3, 4.1, 20000
    q1, q2 = np.array([0.0, 2.0, -4.0]), np.array([1.0, -3.0, -12.0])
    xs = a + (np.arange(n) + 0.5) * (b - a) / n
    puntuales = -sum(equivalentes_puntual(L, x, (q1 + (q2 - q1) * (x - a) / (b - a)) * (b - a) / n, np.zeros(3))
                     for x in xs)
    gauss = empotramiento(L, [("trapezoidal", [q1, q2], (a, b))])
    comprobar(f"Trapezoidal parcial (de {a} a {b} m) = la suma de {n} puntuales (dif. {np.abs(gauss - puntuales).max():.1e})",
              np.allclose(gauss, puntuales, atol=1e-6))

    # Viga simple de 6 m con triangular hacia −Z: R = wL/6 y wL/3; Mmáx = wL²/(9√3) en x = L/√3
    m = Modelo()
    mat = m.agregar_material("C", e=25e6, g=10e6)
    sec = m.agregar_seccion("S", a=0.15, iy=3.125e-3, iz=1.125e-3, j=2.8e-3)
    m.agregar_nodo(0, 0, 0)
    m.agregar_nodo(L, 0, 0)
    m.agregar_elemento(1, 2, mat, sec)
    m.restringir(1, True, True, True, True, False, False)
    m.restringir(2, True, True, True, False, False, False)
    m.agregar_carga_barra(1, "trapezoidal", 0.0, "Z", a=0.0, valor2=-w)
    rc = analizar_caso(m, m.caso_inicial())
    r1, r2 = rc.res.reacciones[1][2], rc.res.reacciones[2][2]
    xm = L / np.sqrt(3)
    mmax = fuerzas_en_x(m, rc, 1, xm)["My"]
    comprobar(f"Viga simple con triangular: R = {r1:.3f} y {r2:.3f} kN (wL/6 = {w * L / 6:.3f}, wL/3 = {w * L / 3:.3f}); "
              f"Mmáx = {mmax:.3f} kN·m en x = L/√3 (wL²/(9√3) = {w * L ** 2 / (9 * np.sqrt(3)):.3f})",
              np.isclose(r1, w * L / 6) and np.isclose(r2, w * L / 3) and np.isclose(mmax, w * L ** 2 / (9 * np.sqrt(3))))
    # Parcial: el equilibrio vertical, ΣRz = la resultante (w1 + w2)/2·(b − a)
    m2 = copy.deepcopy(m)
    for cid in list(m2.cargas):
        m2.eliminar_carga(cid)
    m2.agregar_carga_barra(1, "trapezoidal", -4.0, "Z", a=1.0, valor2=-12.0, b=4.5)
    rc2 = analizar_caso(m2, m2.caso_inicial())
    rz = sum(r[2] for r in rc2.res.reacciones.values())
    comprobar(f"Trapezoidal parcial (4 → 12 kN/m de 1.0 a 4.5 m): ΣRz = {rz:.3f} kN ((4 + 12)/2·3.5 = 28.000)",
              np.isclose(rz, 28.0))
    # Una uniforme puesta como trapezoidal (w1 = w2, de 0 a L) da los mismos desplazamientos
    m3, m4 = copy.deepcopy(m2), copy.deepcopy(m2)
    for mm in (m3, m4):
        for cid in list(mm.cargas):
            mm.eliminar_carga(cid)
    m3.agregar_carga_barra(1, "trapezoidal", -7.0, "z")
    m4.agregar_carga_barra(1, "uniforme", -7.0, "z")
    comprobar("Trapezoidal de 0 a L con w1 = w2 = uniforme (desplazamientos y reacciones)",
              np.allclose(analizar_caso(m3, 1).res.U, analizar_caso(m4, 1).res.U)
              and np.allclose(analizar_caso(m3, 1).res.R, analizar_caso(m4, 1).res.R))


def verificar_casos_y_acero():
    """El caso fijo Carga viva, el acero de refuerzo como material y los archivos de la versión 7."""
    from modelo import concreto as cc
    from modelo.archivo import a_diccionario, desde_diccionario
    from modelo.diseno_vigueta import disenar_losa
    from ejemplos.losa_viguetas import crear_losa_viguetas
    print("\n===== CASOS FIJOS Y ACERO DE REFUERZO =====")
    m = Modelo()
    viva = m.caso_viva()
    fijos = [cid for cid in m.casos if m.es_fijo(cid)]
    comprobar(f"Un modelo nuevo trae 3 casos fijos: {', '.join(m.casos[c].nombre for c in fijos)}",
              len(fijos) == 3 and m.casos[viva].tipo == "L" and not m.es_automatico(viva))
    no_se_puede = []
    for accion in (lambda: m.eliminar_caso(viva), lambda: m.cambiar_caso(viva, "Otra", "L")):
        try:
            accion()
        except ValueError:
            no_se_puede.append(True)
    comprobar("La Carga viva no se borra ni se renombra", len(no_se_puede) == 2)
    m.agregar_nodo(0, 0, 0)
    m.agregar_nodo(4, 0, 0)
    mat = m.agregar_material("C", e=25e6, g=10e6)
    sec = m.agregar_seccion("S", a=0.15, iy=3.125e-3, iz=1.125e-3, j=2.8e-3)
    m.agregar_elemento(1, 2, mat, sec)
    m.agregar_carga_barra(1, "uniforme", -5.0, "Z", caso=viva)
    comprobar("La Carga viva acepta cargas a mano (no es automática)", len(m.uso_caso(viva)) == 1)

    # Acero: las secciones lo toman de un material; cambiarlo cambia sus secciones
    m = crear_losa_viguetas()
    aceros = [mid for mid, x in m.materiales.items() if cc.es_acero(x)]
    comprobar(f"El modelo trae {m.materiales[aceros[0]].nombre} (fy = 60 ksi, {m.materiales[aceros[0]].norma}) y "
              "todas sus secciones lo usan", len(aceros) == 1 and all(s.concreto.acero == aceros[0]
                                                                      for s in m.secciones.values()))
    viga = next(sid for sid, s in m.secciones.items() if s.concreto.forma == "rectangular")
    cc.cambiar_material(m, aceros[0], "", fy=40 * cc.KSI, norma="A615")
    comprobar(f"Cambiar el acero a 40 ksi cambia el fy de sus secciones y su nombre: {m.secciones[viga].nombre}",
              np.isclose(m.secciones[viga].concreto.fy, 40 * cc.KSI) and "fy 276 MPa" in m.secciones[viga].nombre
              and m.materiales[aceros[0]].nombre == "Acero Grado 40")
    try:
        m.eliminar_material(aceros[0])
        borrado = True
    except ValueError:
        borrado = False
    comprobar("Un acero en uso no se borra", not borrado)

    # Estribos de Grado 80: para cortante fyt se toma como 60 ksi (Tabla 20.2.2.4(a), PDF p. 378)
    def phi_vn(modelo):
        d = disenar_losa(modelo, 1)
        return next(x.valor for x in d.comprobaciones if x.nombre.startswith("φ(1.1·Vc + Vs)"))
    m60 = crear_losa_viguetas()
    m80 = crear_losa_viguetas()
    a80 = cc.crear_acero(m80, "", 80 * cc.KSI, "A706")
    t = m80.secciones[m80.losas[1].seccion].concreto
    t.acero_estribo, t.fyt = a80, 80 * cc.KSI
    v60, v80 = phi_vn(m60), phi_vn(m80)
    comprobar(f"Estribos de 80 ksi: φVn = {v80:.2f} kN, igual que con 60 ksi ({v60:.2f}): fyt ≤ 60 ksi en cortante",
              np.isclose(v60, v80))

    # Un archivo de la versión 7: sin Carga viva ni aceros (la viva de las losas en "Viva de losas")
    m = crear_losa_viguetas()
    datos = a_diccionario(m)
    datos["version_formato"] = 7
    viva = m.caso_viva()
    datos["casos"][str(viva)]["nombre"] = "Viva de losas"
    for mid, x in list(datos["materiales"].items()):
        if x.get("fy") is not None:
            del datos["materiales"][mid]
    for x in datos["materiales"].values():
        x.pop("fy", None)
        x.pop("norma", None)
    for x in datos["secciones"].values():
        for clave in ("acero", "acero_estribo", "fyt"):
            x["concreto"].pop(clave, None)
    v7, _ = desde_diccionario(datos)
    acero = cc.buscar_acero(v7, cc.FY_DEFECTO)
    comprobar("Archivo v7: 'Viva de losas' pasa a 'Carga viva' y las secciones usan un acero Grado 60 nuevo",
              v7.casos[v7.caso_viva()].nombre == "Carga viva" and acero is not None
              and all(s.concreto.acero == acero for s in v7.secciones.values()))
    datos["casos"] = {k: c for k, c in datos["casos"].items() if not c.get("viva_losas")}
    datos["losas"] = {}
    sin_viva, _ = desde_diccionario(datos)
    comprobar(f"Archivo v7 sin la viva de losas: se crea la Carga viva con un ID nuevo ({sin_viva.caso_viva()}; "
              f"el {viva} ya se había usado)", sin_viva.caso_viva() is not None and sin_viva.caso_viva() != viva)


def verificar_recientes():
    """La lista de proyectos recientes de la pantalla de inicio, en una carpeta temporal (nunca la del usuario)."""
    import tempfile
    import warnings
    from datetime import datetime, timedelta
    from pathlib import Path
    from configuracion import formato
    from configuracion import interfaz as ui
    from interfaz.inicio.recientes import Recientes
    print("\n===== PROYECTOS RECIENTES (pantalla de inicio) =====")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        archivos = []
        for i in range(4):
            p = tmp / f"proyecto {i}.json"
            p.write_text("{}", encoding="utf-8")
            archivos.append(p)
        lista = Recientes(tmp / "recientes.json")
        t0 = datetime(2026, 11, 18, 8, 0)
        for i, p in enumerate(archivos):
            lista.registrar(p, t0 + timedelta(hours=i))
        comprobar("El último abierto va primero",
                  [r.nombre for r in lista.lista] == ["proyecto 3", "proyecto 2", "proyecto 1", "proyecto 0"])
        lista.registrar(str(archivos[1]).upper(), t0 + timedelta(hours=9))
        comprobar("El mismo archivo escrito con otras mayúsculas no se repite: sube al primer lugar",
                  len(lista.lista) == 4 and lista.lista[0].nombre.lower() == "proyecto 1")

        lista.fijar(archivos[0])
        maximo, ui.RECIENTES_MAXIMO = ui.RECIENTES_MAXIMO, 2
        try:
            lista.registrar(archivos[2], t0 + timedelta(hours=10))
        finally:
            ui.RECIENTES_MAXIMO = maximo
        nombres = sorted(r.nombre.lower() for r in lista.lista)
        comprobar(f"Con un tope de 2 quedan los 2 más recientes y, aparte, el fijado ({', '.join(nombres)})",
                  nombres == ["proyecto 0", "proyecto 1", "proyecto 2"])

        otra = Recientes(tmp / "recientes.json").cargar()
        comprobar("Se guarda y se vuelve a leer igual (con el fijado)",
                  [(r.ruta, r.abierto, r.fijado) for r in otra.lista]
                  == [(r.ruta, r.abierto, r.fijado) for r in lista.lista])

        archivos[2].unlink()
        otra.leer_disco()
        comprobar("Un archivo borrado se detecta y 'Quitar los que no se encuentran' lo quita",
                  not otra.buscar(archivos[2]).existe and otra.quitar_inexistentes() == 1
                  and otra.buscar(archivos[2]) is None)
        mini = otra.miniatura(archivos[1])
        mini.parent.mkdir(exist_ok=True)
        mini.write_bytes(b"png")
        comprobar("Quitar un proyecto de la lista borra su miniatura, no el archivo",
                  otra.quitar(archivos[1]) and not mini.exists() and archivos[1].exists())
        comprobar("Vaciar la lista deja los fijados", otra.vaciar() == 0 and [r.nombre for r in otra.lista] == ["proyecto 0"])

        (tmp / "danado.json").write_text("{esto no es json", encoding="utf-8")
        with warnings.catch_warnings(record=True) as avisos:
            warnings.simplefilter("always")
            danada = Recientes(tmp / "danado.json").cargar()
        comprobar("Un archivo dañado da la lista vacía, con un aviso", danada.lista == [] and len(avisos) == 1)

    textos = [formato.fecha(datetime(2026, 11, 18, 9, 41)), formato.fecha(datetime(2026, 11, 13, 0, 5)),
              formato.fecha(datetime(2026, 11, 21, 21, 30))]
    comprobar(f"Fechas en español: {' · '.join(textos)}",
              textos == ["miércoles, 18 de noviembre de 2026, 9:41 a. m.", "viernes, 13 de noviembre de 2026, 12:05 a. m.",
                         "sábado, 21 de noviembre de 2026, 9:30 p. m."])


def verificar_previsualizacion():
    """La previsualización 3D limpia de las tarjetas de la pantalla de inicio, dibujada sin pantalla."""
    import tempfile
    from pathlib import Path
    from PIL import Image
    from interfaz.inicio.previsualizar import encuadrar, guardar, imagen
    print("\n===== PREVISUALIZACIÓN 3D DE LAS TARJETAS (pantalla de inicio) =====")
    hoja = np.full((200, 400, 3), 255, np.uint8)
    hoja[40:60, 50:150] = 0                       # un dibujo de 100 × 20 px, corrido hacia arriba a la izquierda
    e = encuadrar(hoja, (255, 255, 255))
    alto, ancho = e.shape[:2]
    centro = np.argwhere(e.max(axis=2) == 0).mean(axis=0)
    comprobar(f"Encuadre: {ancho} × {alto} px (4:3), recortado al dibujo y con el dibujo centrado",
              abs(ancho / alto - 4 / 3) < 0.01 and ancho < 150
              and abs(centro[0] - (alto - 1) / 2) < 1 and abs(centro[1] - (ancho - 1) / 2) < 1)
    import os
    from PIL import PngImagePlugin
    from configuracion import colores
    from interfaz.inicio.miniaturas import vencida
    from interfaz.inicio.previsualizar import CLAVE_FIRMA, firma
    fondo = np.array(colores.rgb(colores.FONDO_VISTA))
    with tempfile.TemporaryDirectory() as tmp:
        destino = Path(tmp) / "portico.png"
        guardar(imagen(crear_portico()), destino)
        png = np.asarray(Image.open(destino).convert("RGB")).astype(int)
        dibujo = np.abs(png - fondo).max(axis=2) > 10
        negros = int((png.max(axis=2) < 60).sum())  # los números se escriben en negro; el modelo va en gris
        comprobar(f"El pórtico de ejemplo: {png.shape[1]} × {png.shape[0]} px, con dibujo ({dibujo.mean():.0%} de la "
                  f"imagen, sobre el fondo {colores.FONDO_VISTA}) y sin números ({negros} píxeles casi negros)",
                  png.shape[:2] == (252, 336) and 0.05 < dibujo.mean() < 0.9 and negros < 0.01 * dibujo.sum())
        vacio = Path(tmp) / "vacio.png"
        guardar(imagen(Modelo()), vacio)
        comprobar("Un modelo vacío deja una imagen de 0 bytes (la tarjeta queda con el ícono y no se reintenta)",
                  vacio.stat().st_size == 0)
        # La firma del estilo va dentro del PNG: con otros colores la imagen queda vencida y se rehace
        fuente = Path(tmp) / "portico.json"
        fuente.write_text("{}", encoding="utf-8")
        antes = min(destino.stat().st_mtime, vacio.stat().st_mtime) - 60
        os.utime(fuente, (antes, antes))            # el modelo se guardó antes que sus imágenes
        al_dia = not vencida(fuente, destino) and not vencida(fuente, vacio)
        with Image.open(destino) as abierta:
            con_firma = abierta.text.get(CLAVE_FIRMA) == firma()
            copia = abierta.copy()
        info = PngImagePlugin.PngInfo()
        info.add_text(CLAVE_FIRMA, "0 #ffffff #9a9a9a #c8c8c8")      # dibujada con otros colores
        copia.save(destino, "PNG", pnginfo=info)
        otro_estilo = vencida(fuente, destino)
        despues = vacio.stat().st_mtime + 60
        os.utime(fuente, (despues, despues))        # el modelo se volvió a guardar
        comprobar(f"Firma del estilo dentro del PNG ({firma()}): al día no se rehace; dibujada con otros colores, sí; "
                  "la de 0 bytes (sin firma) solo cuando el modelo cambia",
                  al_dia and con_firma and otro_estilo and vencida(fuente, vacio))


def verificar_flechas():
    """El dibujo de las cargas con flechas (interfaz/vista3d/cargas.py): dónde van, sin pantalla."""
    import pyvista as pv
    from ejemplos.portico import KSI
    from interfaz.vista3d.cargas import (_cara, dibujar_cargas, flechas_area, flechas_lineal, posiciones,
                                         prisma_area)
    from modelo import concreto as cc
    from modelo.concreto import centroide
    print("\n===== FLECHAS DE LAS CARGAS (dibujo) =====")
    xs = posiciones(0.0, 6.0, 0.9)
    comprobar(f"Uniforme de 6 m con una flecha cada ~0.9 m: {len(xs)} flechas, la primera en 0 y la última en 6 m, "
              f"cada {xs[1] - xs[0]:.3f} m", len(xs) == 8 and xs[0] == 0 and xs[-1] == 6
              and np.allclose(np.diff(xs), 6 / 7))
    comprobar("Un tramo más corto que la separación: una flecha en cada extremo",
              list(posiciones(2.0, 2.3, 0.9)) == [2.0, 2.3])
    flechas, tramos = flechas_lineal(1.0, 5.0, 0.0, -12.0, 1.0)
    comprobar("Triangular de 0 a −12 entre 1 y 5 m: sin flecha en el cero, la última en b y cada largo ∝ w(x)",
              flechas[0][0] > 1.0 and abs(flechas[-1][0] - 5.0) < 1e-12 and len(tramos) == 1
              and all(abs(w + 12.0 * (x - 1.0) / 4.0) < 1e-9 for x, w in flechas))
    flechas, tramos = flechas_lineal(0.0, 4.0, -20.0, 10.0, 0.5)
    x0 = 4.0 * 20.0 / 30.0
    comprobar(f"Trapezoidal de −20 a 10 que cambia de signo: dos tramos partidos en x0 = {x0:.3f} m y, desde el cero, "
              f"las flechas del otro lado", len(tramos) == 2 and abs(tramos[0][1] - x0) < 1e-12
              and tramos[0][3] == 0.0 and tramos[1][2] == 0.0 and all((w < 0) == (x < x0) for x, w in flechas))
    esquinas = np.array([(0, 0, 3), (6, 0, 3), (6, 4, 3), (0, 4, 3)], dtype=float)
    puntas, direccion, _lejanos, n = flechas_area(esquinas, 5.0, 2.0, 1.0)
    comprobar(f"Carga de área de 6 × 4 m con una flecha cada ~2 m: {len(puntas)} flechas (3 × 2 tramos), con las 4 "
              "esquinas, hacia abajo y con la punta en la losa",
              len(puntas) == 12 and all(any(np.allclose(p, e) for p in puntas) for e in esquinas)
              and np.allclose(direccion, [0, 0, -1]) and np.allclose(n, [0, 0, 1]))
    puntas, direccion, _lejanos, _n = flechas_area([(0, 0, 0), (0, 5, 0), (0, 5, 3), (0, 0, 3)], -0.8, 1.0, 0.5,
                                                   normal=(1, 0, 0))
    comprobar("Succión en una pared (afuera = +X): las flechas salen de la cara hacia afuera",
              np.allclose(direccion, [1, 0, 0]) and np.allclose(puntas[:, 0], 0.5))
    # Dos vigas seguidas con la misma uniforme: en el nodo común va una sola flecha
    m = Modelo()
    concreto = cc.crear_material(m, "", fc=4 * KSI)
    viga = cc.crear_seccion(m, concreto, b=0.30, h=0.50, d=0.06, barra=6, nx=3, ny=2)
    for x in (0.0, 6.0, 12.0):
        m.agregar_nodo(x, 0.0, 3.0)
    for ni, nj in ((1, 2), (2, 3)):
        eid = m.agregar_elemento(ni, nj, concreto, viga)
        m.agregar_carga_barra(eid, "uniforme", -15.0, "Z", 0.0, m.caso_inicial())
    pl = pv.Plotter(off_screen=True)
    actores = dibujar_cargas(pl, m, m.caso_inicial(), 12.0)       # separación 0.5 × 0.96 m: 13 flechas por viga
    conos = actores["cargas"].GetMapper().GetInput().GetNumberOfPolys()      # flechas planas: un triángulo cada una
    pl.close()
    malla, afuera, n = prisma_area([(0, 0, 3), (6, 0, 3), (6, 4, 3), (0, 4, 3)], 0.8)
    comprobar("Carga de área como prisma: 6 caras, la de afuera 0.8 m arriba de la losa (decisión de diciembre "
              "de 2026)", malla.n_cells == 6 and np.allclose(n, [0, 0, 1]) and np.allclose([p[2] for p in afuera], 3.8))
    from vtkmodules.vtkRenderingCore import vtkRenderer
    col = Modelo()
    concreto2 = cc.crear_material(col, "", fc=4 * KSI)
    seccion2 = cc.crear_seccion(col, concreto2, b=0.40, h=0.40, d=0.06, barra=6, nx=3, ny=3)
    col.agregar_nodo(0.0, 0.0, 0.0)
    col.agregar_nodo(0.0, 0.0, 3.0)
    col.agregar_elemento(1, 2, concreto2, seccion2)
    pl2 = pv.Plotter(off_screen=True)
    capa = vtkRenderer()
    capa.SetLayer(1)
    pl2.ren_win.SetNumberOfLayers(2)
    pl2.ren_win.AddRenderer(capa)
    peso = next(c for c, k in col.casos.items() if k.peso_propio)
    actores2 = dibujar_cargas(pl2, col, peso, 3.0, seccion_real=True, capa=capa)
    centro = actores2["cargas_capa"].GetMapper().GetInput().GetCenter() if "cargas_capa" in actores2 else (9, 9, 9)
    en_capa = capa.GetActors().GetNumberOfItems() == 1
    pl2.close()
    comprobar(f"El peso propio de una columna va sobre su eje (centro en x = {centro[0]:.3f}, y = {centro[1]:.3f}) y en "
              "la capa de encima", en_capa and abs(centro[0]) < 1e-6 and abs(centro[1]) < 1e-6)
    comprobar(f"Dos vigas de 6 m con la misma uniforme: {conos} flechas (13 + 13 − 1: una sola en el nodo común)",
              conos == 25)
    # En una T las flechas llegan a la cara de arriba: el centroide no está a media altura
    t = cc.crear_seccion_T(m, concreto, bw=0.15, h=0.45, bf=0.50, hf=0.10, d=0.05, barra=6, n=1)
    m.asignar_seccion(1, t)
    c = m.secciones[t].concreto
    arriba, abajo = _cara(m, 1, np.array([0, 0, 1.0]), True), _cara(m, 1, np.array([0, 0, -1.0]), True)
    comprobar(f"Vigueta T de 45 cm: las flechas llegan a la cara de arriba, a {arriba * 100:.1f} cm del eje (h − yb), "
              f"y las de abajo a {abajo * 100:.1f} cm (yb)",
              abs(arriba - (c.h - centroide(c))) < 1e-12 and abs(abajo - centroide(c)) < 1e-12)


def verificar_ejes():
    """Los ejes y niveles del modelo (modelo/ejes.py) y su lugar en el archivo (versión 9)."""
    import json
    import tempfile
    from pathlib import Path
    from ejemplos.losa_viguetas import crear_losa_viguetas
    from modelo import archivo
    from modelo.ejes import Eje, Ejes, Nivel, desde_nodos, letra, uniformes
    print("\n===== EJES Y NIVELES =====")
    primeras = [letra(i) for i in range(24)]
    comprobar(f"Nombres de los ejes en X: {''.join(primeras[:10])}…, sin I ni O; después de la Z, "
              f"{letra(24)} y {letra(25)}", "I" not in primeras and "O" not in primeras and primeras[8] == "J"
              and primeras[-1] == "Z" and letra(24) == "AA" and letra(25) == "AB")
    e = uniformes(4, 6.0, 3, 5.0, 4, 3.0)
    comprobar("Ejes parejos: A–D cada 6 m, 1–3 cada 5 m y Base, Nivel 1–3 cada 3 m",
              [a.nombre for a in e.x] == ["A", "B", "C", "D"] and [a.coordenada for a in e.y] == [0, 5, 10]
              and [n.nombre for n in e.niveles] == ["Base", "Nivel 1", "Nivel 2", "Nivel 3"]
              and e.niveles[-1].cota == 9.0)
    portico = crear_portico()
    d = desde_nodos(portico)
    comprobar("Pórtico de ejemplo: los ejes pasan por sus columnas (A en x = 0, B en x = 5; 1 en y = 0) y los niveles "
              "por sus cotas (Base y Nivel 1 a 3 m)",
              [(a.nombre, a.coordenada) for a in d.x] == [("A", 0.0), ("B", 5.0)]
              and [(a.nombre, a.coordenada) for a in d.y] == [("1", 0.0)]
              and [(n.nombre, n.cota) for n in d.niveles] == [("Base", 0.0), ("Nivel 1", 3.0)])
    losa = desde_nodos(crear_losa_viguetas())
    claros = np.diff([a.coordenada for a in losa.x])
    comprobar(f"Losa de ejemplo: 4 ejes en X con claros {', '.join(f'{c:.2f}' for c in claros)} m (los de la planta)",
              len(losa.x) == 4 and np.allclose(claros, [7.60, 7.55, 7.43]))
    for texto, malos in (("nombres repetidos", Ejes([Eje("A", 0), Eje("A", 5)])),
                         ("dos ejes a menos de 1 mm", Ejes([Eje("A", 0), Eje("B", 0.0004)])),
                         ("un nivel sin nombre", Ejes(niveles=[Nivel(" ", 0)]))):
        try:
            malos.validar()
            rechazado = False
        except ValueError:
            rechazado = True
        comprobar(f"Se rechazan {texto}", rechazado)
    portico.ejes = uniformes(3, 4.0, 2, 3.0, 2, 3.5)
    portico.ejes.x[1].nombre = "B'"
    if len(portico.ejes.niveles) > 2:
        portico.ejes.niveles[2].similar_a = portico.ejes.niveles[1].nombre
    from modelo.ejes import Ejes, Nivel
    malos = Ejes([], [], [Nivel("Base", 0.0), Nivel("Nivel 1", 3.0, "Nivel 2"), Nivel("Nivel 2", 6.0, "Nivel 1")])
    try:
        malos.validar()
        rechazado = False
    except ValueError:
        rechazado = True
    comprobar("Un nivel similar a otro que no es maestro se rechaza", rechazado)
    grupo = Ejes([], [], [Nivel("Base", 0.0), Nivel("N1", 3.0), Nivel("N2", 6.0, "N1"), Nivel("N3", 9.0, "N1"),
                          Nivel("Techo", 12.0)])
    comprobar("Los similares de N2: N1 (su maestro) y N3", [n.nombre for n in grupo.similares(grupo.niveles[2])]
              == ["N1", "N3"])
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / "portico.json"
        archivo.guardar(portico, ruta)
        guardado = json.loads(ruta.read_text(encoding="utf-8"))
        abierto, _vista = archivo.abrir(ruta)
        comprobar("Archivo versión 10 (o posterior): los ejes y niveles (con un nombre cambiado y un nivel similar) "
                  "se guardan y vuelven iguales",
                  guardado["version_formato"] >= 10 and abierto.ejes.a_lista() == portico.ejes.a_lista())
        del guardado["ejes"]
        guardado["version_formato"] = 8
        ruta.write_text(json.dumps(guardado), encoding="utf-8")
        viejo, _vista = archivo.abrir(ruta)
        comprobar("Un archivo de la versión 8 (sin ejes) abre con los ejes deducidos de sus nodos",
                  viejo.ejes.a_lista() == desde_nodos(viejo).a_lista() and len(viejo.ejes.x) == 2)


def verificar_planos():
    """Las vistas en planta y en elevación (interfaz/vista3d/planos.py): qué se ve en cada plano y dónde cae un
    clic, sin pantalla."""
    import pyvista as pv
    from ejemplos.losa_viguetas import crear_losa_viguetas
    from interfaz.vista3d.planos import direccion_camara, elevaciones, filtro, plantas, punto_en_plano
    from interfaz.vista3d.rejilla import interpretar, geometria_rejilla
    from modelo.ejes import desde_nodos
    print("\n===== VISTAS EN PLANTA Y EN ELEVACIÓN =====")
    m = crear_losa_viguetas()
    m.ejes = desde_nodos(m)
    columnas = {e for e in m.elementos if m.es_columna(e)}
    planta = plantas(m)[1]
    f = filtro(m, planta)
    comprobar(f"Planta del {planta.nombre} (z = {planta.valor:g} m): sus {len(f.barras)} vigas, las {len(f.contexto)} "
              f"columnas que llegan desde abajo como contexto (se ven, no se eligen) y sus {len(f.panos)} paños",
              all(m.nodos[n].z == 3.0 for n in f.nodos) and f.contexto == columnas and not f.barras & columnas
              and f.panos == {p for losa in m.losas.values() for p in losa.panos})
    base = filtro(m, plantas(m)[0])
    comprobar("Planta de la Base: sus nodos (con sus apoyos), sin vigas ni columnas de contexto",
              base.nodos and not base.barras and not base.contexto)
    eje = next(p for p in elevaciones(m) if p.nombre == "B")
    f = filtro(m, eje)
    en_b = all(abs(m.nodos[n].x - eje.valor) < 1e-9 for e in f.barras for n in (m.elementos[e].ni, m.elementos[e].nj))
    comprobar(f"Elevación del Eje B (x = {eje.valor:g} m): {len(f.barras)} barras, todas en su plano y con columnas y "
              f"vigas; sin paños", f.barras and en_b and f.barras & columnas and f.barras - columnas and not f.panos)
    comprobar("Direcciones: la planta desde arriba (+Y arriba); un eje en X desde +X; uno en Y desde −Y",
              np.allclose(direccion_camara(planta)[0], [0, 0, 1]) and np.allclose(direccion_camara(planta)[1], [0, 1, 0])
              and np.allclose(direccion_camara(eje)[0], [1, 0, 0])
              and np.allclose(direccion_camara(next(p for p in elevaciones(m) if p.eje == 1))[0], [0, -1, 0]))
    from interfaz.vista3d.planos import vecino
    todos = elevaciones(m)
    ultimo_x = max((p for p in todos if p.eje == 0), key=lambda p: p.valor)
    siguiente = vecino(todos, ultimo_x, 1)
    comprobar(f"▲ ▼ en elevación: del último eje en X (Eje {ultimo_x.nombre}) al primero en Y (Eje "
              f"{siguiente.nombre if siguiente else '—'}); del primero no hay anterior",
              siguiente is not None and siguiente.eje == 1 and vecino(todos, todos[0], -1) is None
              and eje.titulo == "Eje B")
    rejilla = geometria_rejilla(m)
    from interfaz.vista3d.dibujo import dibujar_rejilla
    pl = pv.Plotter(off_screen=True, window_size=(300, 200))
    tres_d = dibujar_rejilla(pl, rejilla)
    en_planta = dibujar_rejilla(pl, rejilla, plano=planta)
    en_eje = dibujar_rejilla(pl, rejilla, plano=eje)
    cotas = np.unique(np.round(pv.wrap(tres_d["ejes"].GetMapper().GetInput()).points[:, 2], 6))
    limites = tres_d["ejes_burbujas"].GetBounds()        # (x0, x1, y0, y1, z0, z1)
    pl.close()
    comprobar(f"Ejes en 3D: una sola planta, en la base (z = {cotas}), con burbujas planas y sin niveles; en planta, "
              f"igual en su nivel; en elevación, los ejes con burbujas y los niveles con su nombre",
              len(cotas) == 1 and abs(cotas[0] - rejilla.zs.min()) < 0.002 * rejilla.escala
              and limites[5] - limites[4] < 0.05 and limites[1] > limites[0]
              and set(tres_d) == {"ejes", "ejes_burbujas"} and set(en_planta) == {"ejes", "ejes_burbujas"}
              and set(en_eje) == {"ejes", "ejes_burbujas", "niveles", "niveles_nombres"})
    comprobar("Los cruces del snap en la planta: los de los ejes, en su nivel (4 × 3)",
              len(rejilla.puntos(planta)) == 12 and np.allclose(rejilla.puntos(planta)[:, 2], 3.0))
    comprobar("Coordenadas escritas: «2, 4» en planta va al nivel; «4, 3» en el Eje B es y = 4, z = 3",
              np.allclose(interpretar("2, 4", rejilla, None, planta), [2, 4, 3])
              and np.allclose(interpretar("4, 3", rejilla, None, eje), [eje.valor, 4, 3])
              and np.allclose(interpretar("@1, 0", rejilla, [7.6, 0, 0], eje), [7.6, 1, 0]))
    pl = pv.Plotter(off_screen=True, window_size=(400, 300))
    pl.add_mesh(pv.Box(bounds=(0, 22.58, 0, 10.7, 0, 3)))
    pl.enable_parallel_projection()
    pl.view_xy()
    pl.render()
    clic = punto_en_plano(pl.renderer, 200, 150, planta, detras=True)
    pl.close()
    comprobar(f"Un clic en el centro de la planta (cámara paralela) cae en el nivel: z = {clic[2]:g} m",
              clic is not None and abs(clic[2] - 3.0) < 1e-9)
    from interfaz.vista3d.planos import TRES_D, Visibilidad
    comprobar("Ver → Mostrar: en 3D sin nada oculto no hay filtro", filtro(m, TRES_D, Visibilidad()) is None)
    f = filtro(m, TRES_D, Visibilidad(ocultos={"columnas", "losas"}))
    comprobar("Sin columnas ni losas: todas las vigas, ninguna columna ni paño",
              f.barras == set(m.elementos) - columnas and not f.panos and f.nodos == set(m.nodos))
    viga = min(set(m.elementos) - columnas)
    f = filtro(m, TRES_D, Visibilidad(solo={("barra", viga)}))
    comprobar("Solo una viga: ella y sus dos nodos", f.barras == {viga} and len(f.nodos) == 2)
    f = filtro(m, planta, Visibilidad(items={("barra", viga)}))
    comprobar("Una viga oculta a mano tampoco está en la planta", viga not in f.barras)
    from interfaz.vista3d.dibujo import dibujar_modelo
    pl = pv.Plotter(off_screen=True, window_size=(300, 200))
    sin_nodos = dibujar_modelo(pl, m, filtro=filtro(m, TRES_D, Visibilidad(ocultos={"nodos"})))
    sin_nada = dibujar_modelo(pl, m, filtro=filtro(m, TRES_D, Visibilidad(ocultos={"nodos", "apoyos"})))
    pl.close()
    con_apoyo = sum(1 for n in m.nodos.values() if any(n.apoyo))
    comprobar(f"Sin los nodos siguen los apoyos ({len(sin_nodos.indice_apoyo)} de {con_apoyo}); se van solo con «Apoyos»",
              "nodos" not in sin_nodos.actores and len(sin_nodos.indice_apoyo) == con_apoyo
              and "apoyos" not in sin_nada.actores)


def verificar_edicion():
    """Editar (modelo/edicion.py): dividir una viga no cambia sus reacciones ni sus momentos; unirla la devuelve;
    mover deja las barras unidas; replicar y extruir; los paños siguen a sus vigas."""
    from modelo import edicion as ed
    print("\n===== EDICIÓN: MOVER, REPLICAR, EXTRUIR, DIVIDIR Y UNIR =====")
    L = 8.0
    m = Modelo()
    mat = m.agregar_material("C", e=25e6, g=10e6)
    sec = m.agregar_seccion("S", a=0.15, iy=3.125e-3, iz=1.125e-3, j=2.8e-3)
    m.agregar_nodo(0, 0, 0)
    m.agregar_nodo(L, 0, 0)
    m.agregar_elemento(1, 2, mat, sec)
    m.restringir(1)
    m.restringir(2, True, True, True, False, False, False)
    m.agregar_carga_barra(1, "uniforme", -5.0, "Z")
    m.agregar_carga_barra(1, "puntual", -20.0, "Z", a=3.0)
    m.agregar_carga_barra(1, "trapezoidal", -4.0, "z", a=1.0, valor2=-10.0, b=6.5)
    m.agregar_carga_barra(1, "momento", 7.0, "Y", a=5.2)
    entera = analizar_caso(m, m.caso_inicial())
    d = copy.deepcopy(m)
    partes = ed.dividir(d, 1, [2.0, 3.0, 5.5])
    partida = analizar_caso(d, d.caso_inicial())
    comprobar(f"Viga de {L:g} m partida en {len(partes)} (en 2.0, 3.0 y 5.5 m): las mismas reacciones",
              np.allclose([entera.res.reacciones[n] for n in (1, 2)], [partida.res.reacciones[n] for n in (1, 2)]))
    xs, ok = [0.7, 2.5, 4.0, 6.0, 7.9], True
    inicios = [0.0, 2.0, 3.0, 5.5]
    for x in xs:
        k = max(i for i, x0 in enumerate(inicios) if x0 <= x)
        ok &= np.isclose(fuerzas_en_x(m, entera, 1, x)["My"], fuerzas_en_x(d, partida, partes[k], x - inicios[k])["My"])
    comprobar("Y los mismos momentos My a lo largo (en 5 puntos)", ok)
    total = lambda mm: sum((c.valor + c.valor2) / 2 * (c.b - c.a) if c.tipo == "trapezoidal" else c.valor
                           * (ed._largo(mm, c.barra) if c.tipo == "uniforme" else 1.0)
                           for c in mm.cargas.values() if c.tipo != "momento")
    comprobar(f"Las cargas repartidas suman lo mismo ({total(m):.3f} kN)", np.isclose(total(m), total(d)))
    u = copy.deepcopy(d)
    restante = ed.unir_en_linea(u, partes)
    unida = analizar_caso(u, u.caso_inicial())
    comprobar(f"Unir las partes devuelve una sola barra ({restante}) con las mismas reacciones y la uniforme otra vez "
              "uniforme", len(restante) == 1 and len(u.nodos) == 2 and np.allclose(
                  [entera.res.reacciones[n] for n in (1, 2)], [unida.res.reacciones[n] for n in (1, 2)])
              and any(c.tipo == "uniforme" for c in u.cargas.values()))
    try:
        ed.unir(d, partes[0], partes[2])
        rechazado = False
    except ValueError:
        rechazado = True
    comprobar("Dos barras que no se tocan no se unen", rechazado)
    # Mover: un pórtico, mover el nodo de arriba deja sus barras unidas al de abajo
    p = crear_portico()
    arriba = max(p.nodos, key=lambda n: p.nodos[n].z)
    barras = p.elementos_conectados(arriba)
    ed.mover(p, [arriba], (0.5, 0.0, 0.25))
    comprobar(f"Mover el nodo {arriba}: sus {len(barras)} barras siguen unidas a él y a sus otros nodos",
              all(arriba in (p.elementos[e].ni, p.elementos[e].nj) for e in barras))
    try:
        otro = next(n for n in p.nodos if n != arriba)
        delta = np.array(p.nodos[otro].coords) - np.array(p.nodos[arriba].coords)
        ed.mover(p, [arriba], delta)
        rechazado = False
    except ValueError:
        rechazado = True
    comprobar("Mover un nodo sobre otro se rechaza", rechazado)
    # Replicar y extruir
    r = copy.deepcopy(m)
    nn, nb = ed.replicar(r, [], [1], [(0, 3, 0), (0, 6, 0)], con_apoyos=True, con_cargas=True)
    comprobar(f"Replicar la viga 2 veces a 3 m: {len(nb)} barras y {len(nn)} nodos nuevos, con apoyos y cargas",
              len(nb) == 2 and len(nn) == 4 and len(r.cargas) == 3 * len(m.cargas)
              and all(any(r.nodos[n].apoyo) for n in nn))
    e = copy.deepcopy(m)
    nuevas = ed.extruir(e, [1, 2], (0, 0, -3.0), n=2, material=mat, seccion=sec)
    comprobar(f"Extruir los 2 nodos 3 m hacia abajo en 2 tramos: {len(nuevas)} columnas",
              len(nuevas) == 4 and all(e.es_columna(b) for b in nuevas))
    # Dividir en los ejes y los paños de la losa siguen a sus vigas
    from ejemplos.losa_viguetas import crear_losa_viguetas
    from modelo import losas as ml
    from modelo.ejes import desde_nodos
    lv = crear_losa_viguetas()
    lv.ejes = desde_nodos(lv)
    losa = next(iter(lv.losas.values()))
    pid, pano = next(iter(losa.panos.items()))
    viga = pano.apoyo_a[0]
    rz_antes = sum(r[2] for r in analizar_caso(lv, lv.caso_viva()).res.reacciones.values())
    partes = ed.dividir_en_partes(lv, viga, 2)
    comprobar(f"Dividir una viga de apoyo de un paño: el paño se apoya en sus {len(partes)} partes",
              all(p in losa.panos[pid].apoyo_a + losa.panos[pid].apoyo_b for p in partes))
    ed.revisar_losas(lv)
    rz = sum(r[2] for r in analizar_caso(lv, lv.caso_viva()).res.reacciones.values())
    comprobar(f"Y la Carga viva de la losa llega igual al suelo: ΣRz = {rz:.3f} kN (antes {rz_antes:.3f})",
              np.isclose(rz, rz_antes))
    comprobar("La losa sigue armándose (sus franjas)", bool(ml.franjas(lv, losa)))
    lv2 = crear_losa_viguetas()
    lv2.ejes = desde_nodos(lv2)
    losa2 = next(iter(lv2.losas.values()))
    t, n = ml.ejes_losa(lv2, losa2)
    pid2 = next(p for p, pa in losa2.panos.items() if len(pa.apoyo_a) == len(pa.apoyo_b) == 1
                and np.allclose(ml._intervalo(lv2, pa.apoyo_a[0], t, n)[:2], ml._intervalo(lv2, pa.apoyo_b[0], t, n)[:2]))
    pa = losa2.panos[pid2]
    rz0 = sum(r[2] for r in analizar_caso(lv2, lv2.caso_viva()).res.reacciones.values())
    for viga2 in (pa.apoyo_a[0], pa.apoyo_b[0]):
        ed.dividir_en_partes(lv2, viga2, 2)
    nuevos = ed.dividir_pano(lv2, pid2)
    rz1 = sum(r[2] for r in analizar_caso(lv2, lv2.caso_viva()).res.reacciones.values())
    comprobar(f"Dividir el paño {pid2} (sus vigas partidas a la mitad): {len(nuevos)} paños, ΣRz igual "
              f"({rz1:.3f} kN)", len(nuevos) == 2 and np.isclose(rz0, rz1))
    junto = ed.unir_panos(lv2, *nuevos)
    rz2 = sum(r[2] for r in analizar_caso(lv2, lv2.caso_viva()).res.reacciones.values())
    comprobar(f"Unirlos otra vez: un paño ({junto}) con sus vigas partidas y la misma ΣRz",
              junto in losa2.panos and len(losa2.panos[junto].apoyo_a) == 2 and np.isclose(rz0, rz2))
    nodos_eje = len(lv.nodos)
    columna = next(e for e in lv.elementos if lv.es_columna(e))
    comprobar("Dividir una columna en los niveles: no hay niveles en medio, queda igual",
              ed.dividir_en_ejes(lv, columna) == [columna] and len(lv.nodos) == nodos_eje)


def verificar_liberaciones():
    """Liberaciones (articulaciones en los extremos de barra, condensación estática) contra casos de libro."""
    from modelo.estructura import validar_liberaciones
    from modelo.analisis import desplazamientos_locales
    print("\n===== LIBERACIONES =====")
    L, w, E, I = 6.0, 10.0, 25e6, 3.125e-3

    def viga(lib=None):
        m = Modelo()
        mat = m.agregar_material("C", e=E, g=10e6)
        sec = m.agregar_seccion("S", a=0.15, iy=I, iz=1.125e-3, j=2.8e-3)
        m.agregar_nodo(0, 0, 0)
        m.agregar_nodo(L, 0, 0)
        m.agregar_elemento(1, 2, mat, sec)
        m.restringir(1)
        m.restringir(2)
        if lib:
            m.liberar(1, lib)
        m.agregar_carga_barra(1, "uniforme", -w, "Z")
        return m, analizar_caso(m, m.caso_inicial())
    lib_j = [False] * 12
    lib_j[10] = lib_j[11] = True                  # My y Mz liberados en j: empotrada en i, articulada en j
    m, rc = viga(lib_j)
    f = rc.res.fuerzas[1]
    mi, mj = fuerzas_en_x(m, rc, 1, 0.0)["My"], fuerzas_en_x(m, rc, 1, L)["My"]
    rj = rc.res.reacciones[2][2]
    comprobar(f"Empotrada-articulada (My liberado en j): Mi = {mi:.3f} kN·m (−wL²/8 = {-w * L ** 2 / 8:.3f}), "
              f"Mj = {mj:.3f}, Rj = {rj:.3f} kN (3wL/8 = {3 * w * L / 8:.3f})",
              np.isclose(mi, -w * L ** 2 / 8) and abs(mj) < 1e-9 and np.isclose(rj, 3 * w * L / 8)
              and abs(f[10]) < 1e-9)
    dz = min(desplazamientos_locales(m, rc, 1, x=np.linspace(0, L, 401))["w"])
    comprobar(f"Su flecha máxima: {dz * 1000:.3f} mm (wL⁴/(185EI) = {-w * L ** 4 / (185 * E * I) * 1000:.3f})",
              np.isclose(dz, -w * L ** 4 / (185 * E * I), rtol=2e-3))
    lib = [False] * 12
    lib[4] = lib[10] = True                      # My en los dos extremos: simplemente apoyada en el plano x-z
    m, rc = viga(lib)
    medio = fuerzas_en_x(m, rc, 1, L / 2)["My"]
    comprobar(f"My liberado en los dos extremos: viga simple, Mcentro = {medio:.3f} (wL²/8 = {w * L ** 2 / 8:.3f}), "
              "M = 0 en los extremos",
              np.isclose(medio, w * L ** 2 / 8) and abs(fuerzas_en_x(m, rc, 1, 0.0)["My"]) < 1e-9)
    # Pórtico con la viga articulada en sus dos extremos: cada columna, un voladizo con H/2 (la viga es una biela)
    H, h = 20.0, 3.0
    p = Modelo()
    mat = p.agregar_material("C", e=E, g=10e6)
    col = p.agregar_seccion("Col", a=0.16, iy=2.133e-3, iz=2.133e-3, j=3.6e-3)
    vig = p.agregar_seccion("Vig", a=1e3, iy=3.125e-3, iz=1.125e-3, j=2.8e-3)
    for x, y, z in ((0, 0, 0), (0, 0, h), (L, 0, h), (L, 0, 0)):
        p.agregar_nodo(x, y, z)
    p.agregar_elemento(1, 2, mat, col)
    viga_id = p.agregar_elemento(2, 3, mat, vig)
    p.agregar_elemento(4, 3, mat, col)
    p.restringir(1)
    p.restringir(4)
    articulada = [False] * 12
    articulada[4] = articulada[5] = articulada[10] = articulada[11] = True
    p.liberar(viga_id, articulada)
    p.cargar(2, fx=H)
    rp = analizar_caso(p, p.caso_inicial())
    m_base = [abs(rp.res.reacciones[n][4]) for n in (1, 4)]
    comprobar(f"Pórtico con la viga articulada y H = {H:g} kN: momentos en las bases {m_base[0]:.3f} y {m_base[1]:.3f} "
              f"kN·m (H/2·h = {H / 2 * h:.3f}, la viga es una biela)", np.allclose(m_base, H / 2 * h, rtol=1e-6))
    for mala, texto in (([True] + [False] * 5 + [True] + [False] * 5, "N en los dos extremos"),
                        ([False] * 4 + [True, False] + [False, False, True, False, True, False], "My en los dos y Vz")):
        try:
            validar_liberaciones(mala)
            rechazada = False
        except ValueError:
            rechazada = True
        comprobar(f"Liberación inestable rechazada: {texto}", rechazada)
    # Archivo: se guarda solo si hay alguna, y vuelve igual
    import json
    import tempfile
    from pathlib import Path
    from modelo import archivo
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / "portico.json"
        archivo.guardar(p, ruta)
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        abierto, _v = archivo.abrir(ruta)
    comprobar("El archivo guarda las liberaciones (solo en la barra que las tiene) y vuelven iguales",
              "liberaciones" in datos["elementos"][str(viga_id)] and "liberaciones" not in datos["elementos"]["1"]
              and abierto.elementos[viga_id].liberaciones == articulada)


def verificar_seleccion_ventana():
    """La selección con ventana (interfaz/vista3d/seleccion.en_rectangulo), sin pantalla: de izquierda a
    derecha solo lo que queda entero adentro; de derecha a izquierda, también lo que toca."""
    import pyvista as pv
    from interfaz.vista3d.planos import filtro, plantas
    from interfaz.vista3d.seleccion import a_pantalla, en_rectangulo
    from ejemplos.losa_viguetas import crear_losa_viguetas
    from modelo.ejes import desde_nodos
    print("\n===== SELECCIÓN CON VENTANA =====")
    m = crear_losa_viguetas()
    m.ejes = desde_nodos(m)
    planta = plantas(m)[1]
    f = filtro(m, planta)
    pl = pv.Plotter(off_screen=True, window_size=(800, 500))
    pl.add_mesh(pv.Box(bounds=(-1, 23.6, -1, 11.7, 0, 3)))
    pl.enable_parallel_projection()
    pl.view_xy()
    pl.reset_camera()
    pl.render()
    r = pl.renderer
    xy = np.array([a_pantalla(r, m.nodos[n].coords) for n in f.nodos])
    (x0, y0), (x1, y1) = xy.min(axis=0) - 5, xy.max(axis=0) + 5
    todo = en_rectangulo(r, m, x0, y0, x1, y1, filtro=f)
    comprobar(f"Ventana sobre toda la planta del {planta.nombre}: sus {len(f.nodos)} nodos y {len(f.barras)} vigas, "
              "sin las columnas de abajo", {i for t, i in todo if t == "nodo"} == f.nodos
              and {i for t, i in todo if t == "barra"} == f.barras)
    viga = min(f.barras)
    el = m.elementos[viga]
    medio = a_pantalla(r, (np.array(m.nodos[el.ni].coords) + np.array(m.nodos[el.nj].coords)) / 2)
    chica = (medio[0] - 4, medio[1] - 4, medio[0] + 4, medio[1] + 4)
    comprobar(f"Una ventana chica a la mitad de la viga {viga} no la elige (sus extremos quedan fuera)",
              ("barra", viga) not in en_rectangulo(r, m, *chica, filtro=f))
    comprobar("El cruce en el mismo lugar sí la elige (la toca)",
              ("barra", viga) in en_rectangulo(r, m, *chica, cruce=True, filtro=f))
    pl.close()


def verificar_configuracion():
    """Exportar e importar la configuración (configuracion/preferencias.py), en una carpeta temporal: no toca
    las preferencias guardadas del usuario."""
    import json
    import tempfile
    from pathlib import Path
    from configuracion import colores, preferencias
    from configuracion import interfaz as ui
    from modelo import archivo
    print("\n===== EXPORTAR E IMPORTAR LA CONFIGURACIÓN =====")
    antes = {p.clave: p.valor() for p in preferencias.PARAMETROS}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "configuracion.json"
            ui.TAMANO_ICONO, colores.CARGA = 30, "#123456"
            cuantos = preferencias.exportar(ruta)
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            comprobar(f"Exportar escribe todos los valores ({cuantos}), no solo los cambiados",
                      cuantos == len(preferencias.PARAMETROS) and datos["tipo"] == "configuracion"
                      and set(datos["valores"]) == {p.clave for p in preferencias.PARAMETROS})
            preferencias.restablecer()
            aplicadas, ignoradas = preferencias.importar(ruta)
            comprobar("Importar la devuelve igual (los íconos de 30 px y el color de las cargas)",
                      ui.TAMANO_ICONO == 30 and colores.CARGA == "#123456" and not ignoradas
                      and aplicadas == cuantos)
            suelto = Path(tmp) / "preferencias.json"
            suelto.write_text(json.dumps({"interfaz.TAMANO_ICONO": 28, "interfaz.YA_NO_EXISTE": 1}), encoding="utf-8")
            aplicadas, ignoradas = preferencias.importar(suelto)
            comprobar("Un preferencias.json suelto también se importa: lo demás vuelve a la base y lo que ya no "
                      "existe se ignora", ui.TAMANO_ICONO == 28 and colores.CARGA == preferencias.base(
                          next(p for p in preferencias.PARAMETROS if p.clave == "colores.CARGA"))
                      and aplicadas == 1 and ignoradas == ["interfaz.YA_NO_EXISTE"])
            modelo = Path(tmp) / "portico.json"
            archivo.guardar(crear_portico(), modelo)
            ui.TAMANO_ICONO = 26
            try:
                preferencias.importar(modelo)
                rechazado = False
            except ValueError:
                rechazado = ui.TAMANO_ICONO == 26
            comprobar("Un modelo no es una configuración: se rechaza y no cambia nada", rechazado)
            # Cómo quedó la vista (grupo "Estado"): se guarda, vuelve al abrir y no sale en el diálogo
            from interfaz.ventanas.dialogo_configuracion import GRUPOS
            preferencias.restablecer()
            ui.ETIQUETAS_VISIBLES, ui.TRANSPARENCIA, ui.NIVELES_VISIBLES = False, 40, False
            guardado = Path(tmp) / "estado.json"
            cambios = preferencias.guardar(guardado)
            preferencias.restablecer()
            preferencias.cargar(guardado)
            estado = [p for p in preferencias.PARAMETROS if p.grupo == "Estado"]
            comprobar(f"El estado de la vista se guarda y vuelve ({len(estado)} casillas: sin números de nodo, 40 % de "
                      f"transparencia y sin niveles) y no sale en el diálogo",
                      ui.ETIQUETAS_VISIBLES is False and ui.TRANSPARENCIA == 40 and ui.NIVELES_VISIBLES is False
                      and set(cambios) == {"interfaz.ETIQUETAS_VISIBLES", "interfaz.TRANSPARENCIA",
                                           "interfaz.NIVELES_VISIBLES"}
                      and "Estado" not in GRUPOS and len(estado) >= 20)
    finally:
        for p in preferencias.PARAMETROS:
            p.poner(antes[p.clave])


def verificar_logo():
    """El logo, el ícono y el acceso directo (scripts/logo.py y scripts/acceso_directo.py): los archivos guardados
    son los que da el generador hoy, el dibujo sigue fiel al PNG original y el acceso directo apunta a donde debe.
    No crea ningún acceso directo."""
    from pathlib import Path
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QImage
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import QApplication
    from configuracion import interfaz as ui
    from interfaz.tema import icono_programa
    from interfaz.tema import logo as logo_inicio
    from scripts import logo
    from scripts.acceso_directo import datos_acceso
    print("\n===== LOGO, ÍCONO Y ACCESO DIRECTO =====")
    app = QApplication.instance() or QApplication([])  # noqa: F841 (QPainter y QSvgRenderer la piden)
    textos = logo.textos()
    guardados = {"frameS.svg": logo.CARPETA, "frameS-icono.svg": logo.CARPETA, "frameS-claro.svg": logo.DOCS}
    comprobar("Los SVG guardados son los que da scripts/logo.py hoy (si no, falta python -m scripts.logo)",
              all((carpeta / nombre).read_text(encoding="utf-8").replace("\r\n", "\n") == textos[nombre]
                  for nombre, carpeta in guardados.items()))
    comprobar("El generador es determinista (dos veces, el mismo SVG) y los tres SVG son válidos para Qt",
              logo.textos() == textos and all(QSvgRenderer(QByteArray(t.encode())).isValid() for t in textos.values()))
    imagenes = logo.leer_ico((logo.CARPETA / "frameS.ico").read_bytes())
    leidas = [QImage.fromData(datos, "PNG") for _, datos in imagenes]
    comprobar(f"El ICO trae sus {len(imagenes)} tamaños ({', '.join(str(n) for n, _ in imagenes)} px), cada uno un "
              "PNG de su tamaño", [n for n, _ in imagenes] == list(logo.TAMANOS_ICO)
              and all(i.width() == i.height() == n for i, (n, _) in zip(leidas, imagenes)))
    resultado, _, _ = logo.coincidencias()
    letras = {k: v for k, v in resultado.items() if not k.startswith("f")}      # la f cambió a propósito
    comprobar("Fiel al PNG original: " + ", ".join(f"{k} {v:.1%}" for k, v in letras.items())
              + f" (la f sin el travesaño, {resultado['f sin el travesaño']:.1%}: el travesaño subió a propósito)",
              min(letras.values()) >= 0.95 and resultado["f sin el travesaño"] >= 0.90)
    imagen = logo_inicio(ui.ALTO_LOGO_INICIO_PX, 2.0)
    comprobar(f"El logo de la pantalla de inicio: {ui.ALTO_LOGO_INICIO_PX} px de alto, nítido con escala 2 "
              f"({imagen.width()} × {imagen.height()} px reales) y el ícono del programa carga",
              imagen.height() == 2 * ui.ALTO_LOGO_INICIO_PX and imagen.devicePixelRatio() == 2.0
              and abs(imagen.width() / imagen.height() - logo.ANCHO_LOGO / logo.ALTO_LOGO) < 0.02
              and not icono_programa().isNull())
    raiz = Path("C:/frameS")
    datos = datos_acceso(raiz, Path("C:/Python/python.exe"))
    comprobar("El acceso directo corre pythonw.exe con main.py, desde la raíz, con el ícono y el ID de frameS",
              datos["destino"] == Path("C:/Python/pythonw.exe") and datos["argumentos"] == f'"{raiz / "main.py"}"'
              and datos["carpeta"] == raiz and datos["icono"] == raiz / "interfaz" / "logo" / "frameS.ico"
              and datos["id"] == ui.ID_APLICACION)


if __name__ == "__main__":
    from pruebas.integridad import revisar
    configurar()
    verificar_portico()
    verificar_voladizo()
    verificar_inestable()
    verificar_peso_propio()
    verificar_desplazamientos_globales()
    verificar_fuerzas_globales()
    verificar_inercia_agrietada()
    verificar_interaccion()
    verificar_combinaciones()
    verificar_demandas()
    verificar_seccion_T()
    verificar_vigueta_continua()
    verificar_diseno_vigueta()
    verificar_viga_rectangular()
    verificar_diseno_viga()
    verificar_ve()
    verificar_estribos_en_zonas()
    verificar_acero_por_partes()
    verificar_vigas_continuas()
    verificar_deriva()
    verificar_marco_techo()
    verificar_columna_fuerte()
    verificar_marco_empotrado()
    verificar_columna_fuerte(empotrado=True)
    verificar_estribos_columna()
    verificar_losa_viguetas()
    verificar_reparto_parcial()
    verificar_carga_trapezoidal()
    verificar_casos_y_acero()
    verificar_recientes()
    verificar_previsualizacion()
    verificar_flechas()
    verificar_ejes()
    verificar_planos()
    verificar_seleccion_ventana()
    verificar_liberaciones()
    verificar_edicion()
    verificar_configuracion()
    verificar_logo()
    print("\n===== INTEGRIDAD DEL CÁLCULO (calculo/) =====")
    revisar()
