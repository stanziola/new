"""Herramientas: lo que hace un clic (o un punto escrito en la barra de comandos) sobre la vista.

Cada herramienta es una clase con los mismos métodos: clic, punto_escrito, previsualizar,
cancelar, indicacion... La ventana no necesita saber cuál está activa: le pasa los eventos a la
herramienta actual y cada una responde a su manera. Eso es polimorfismo. Para agregar una
herramienta nueva (apoyos, cargas...) basta otra clase con estos métodos.

Los puntos llegan siempre en unidades internas (m). En una planta o una elevación, los clics solo
encuentran lo que se ve en ese plano (ventana.filtro) y los puntos caen en él.
"""
import copy

import numpy as np

from configuracion import interfaz as ui
from configuracion import unidades
from calculo.tolerancias import TOL_LONGITUD
from interfaz import textos
from interfaz.paneles.propiedades import SIN_SECCION
from interfaz.vista3d.planos import COORDENADAS
from modelo.apoyos import NOMBRES, TIPOS
from interfaz.vista3d.seleccion import barra_cercana, elemento_en


AVISO_AUTOMATICO = "El peso propio es automático: elige otro caso (Carga muerta adicional…) para poner cargas"


def _plantilla(ventana, que=""):
    """La guía de la barra de comandos según la vista: "x, y, z", y en planta o en elevación también las dos
    coordenadas del plano ("x, y en Nivel 1")."""
    u = unidades.simbolo("longitud")
    plano = ventana.plano
    if plano.es_3d:
        return f"x, y, z{que}  ({u})"
    a, b = COORDENADAS[plano.eje]
    return f"{a}, {b} en {plano.nombre}, o x, y, z{que}  ({u})"


class Herramienta:
    """Base: no hace nada. Las herramientas concretas redefinen lo que necesitan."""
    usa_previsualizacion = False
    muestra_cargas = False             # True: al activarla se prenden las cargas (botón Cargas)

    def __init__(self, ventana):
        self.ventana = ventana

    def _nodos(self):
        """Los nodos que se pueden elegir: los del plano a la vista (None en 3D: todos)."""
        filtro = self.ventana.filtro
        return filtro.nodos if filtro is not None else None

    def _barras(self):
        """Las barras que se pueden elegir: las del plano a la vista (None en 3D: todas)."""
        filtro = self.ventana.filtro
        return filtro.barras if filtro is not None else None

    def indicacion(self):
        """Plantilla gris dentro de la barra de comandos: qué valor se espera (vacía si no la usa)."""
        return ""

    def mostrar_panel(self):
        """Si la herramienta usa el panel de Propiedades, lo muestra y devuelve True."""
        return False

    def clic(self, x, y, cand):
        """Clic en (x, y) de la pantalla; cand es el punto candidato (con snap si está activo)."""

    def punto_escrito(self, punto):
        self.ventana.mensaje("Elige Nodo o Elemento para colocar en una posición exacta")

    def previsualizar(self, cand):
        self.ventana.previsualizacion.ocultar()

    def inicio(self):
        """Punto de referencia para mostrar la longitud L, o None."""
        return None

    def ultimo_punto(self):
        """Punto desde el que se mide @dx, dy, dz, o None."""
        return None

    def cancelar(self):
        """Cancela lo que esté a medias. Devuelve True si había algo que cancelar."""
        return False

    def reiniciar(self):
        """Olvida todo lo que la herramienta recuerda (por ejemplo, al abrir otro modelo)."""
        self.cancelar()


class Seleccionar(Herramienta):
    """Clic sobre un nodo, un apoyo (su cono o su placa), una barra o un paño: lo agrega a la selección (o lo
    quita, si ya estaba). La ventana de selección (arrastrar) la atiende la ventana. Esc deselecciona."""

    def clic(self, x, y, cand):
        v = self.ventana
        item = elemento_en(v.vista.renderer, v.modelo, x, y, ui.TOL_SELECCION_PX, v.dibujado.cajas_apoyo,
                           v.dibujado.cajas_nudo, v.dibujado.esquinas_pano, v.filtro)
        if item is not None:
            v.alternar(item)                     # aditiva, como ETABS: agrega o, si ya estaba, lo quita


class Mano(Herramienta):
    """Mano: el botón izquierdo gira la vista (en planta y en elevación, la desplaza), como el botón del medio
    con Shift. No elige ni cambia nada (la ventana le pasa el botón a VTK)."""


class AgregarNodo(Herramienta):
    usa_previsualizacion = True

    def __init__(self, ventana):
        super().__init__(ventana)
        self._ultimo = None

    def indicacion(self):
        return _plantilla(self.ventana)

    def previsualizar(self, cand):
        self.ventana.previsualizacion.mostrar(cand.punto)

    def ultimo_punto(self):
        return self._ultimo

    def reiniciar(self):
        self._ultimo = None

    def clic(self, x, y, cand):
        if cand.punto is None:
            self.ventana.mensaje("Acércate a un punto de la rejilla o a un nodo, o escribe x, y, z")
            return
        self.colocar(cand.punto)

    def punto_escrito(self, punto):
        self.colocar(punto)

    def colocar(self, punto):
        modelo = self.ventana.modelo
        x, y, z = (float(c) for c in punto)
        self._ultimo = np.array([x, y, z])
        otros = [(x, y, c) for c in self.ventana.otras_cotas() if modelo.nodo_en(x, y, c) is None]
        existente = modelo.nodo_en(x, y, z)
        if existente is not None and not otros:
            self.ventana.mensaje(f"Ya hay un nodo ahí (nodo {existente})")
            return
        self.ventana.antes_de_cambiar()
        nuevos = [modelo.agregar_nodo(*p) for p in ([(x, y, z)] if existente is None else []) + otros]
        self.ventana.modelo_cambiado(f"Nodo {nuevos[0]} agregado" if len(nuevos) == 1
                                     else f"{len(nuevos)} nodos agregados (en {len(nuevos)} niveles)")


class AgregarElemento(Herramienta):
    """Una barra por cada dos puntos (inicial y final). No encadena. La barra nace con la sección elegida en
    Propiedades y su material (decisión del usuario, noviembre de 2026: así se dibuja rápido en planta y en
    elevación); con "Sin sección", sin material ni sección (en un gris más claro), como antes."""
    usa_previsualizacion = True

    def __init__(self, ventana):
        super().__init__(ventana)
        self._inicio = None              # punto inicial ya elegido, o None
        self._ultimo = None              # último punto final, para @ en la barra siguiente
        self.seccion = None              # ID de la sección de las barras nuevas (SIN_SECCION: sin sección)

    def indicacion(self):
        if self._inicio is None:
            return _plantilla(self.ventana, " del punto inicial")
        return _plantilla(self.ventana, " o @dx, dy, dz del punto final")

    def mostrar_panel(self):
        """El panel de la sección de las barras nuevas (la primera rectangular, si no se eligió otra)."""
        v = self.ventana
        if self.seccion != SIN_SECCION and self.seccion not in v.modelo.secciones:
            rectangulares = [s for s, sec in v.modelo.secciones.items()
                             if sec.concreto is not None and sec.concreto.forma == "rectangular"]
            self.seccion = (rectangulares or list(v.modelo.secciones) or [SIN_SECCION])[0]
        v.propiedades.mostrar_panel_elemento(v.modelo, self.seccion)
        return True

    def inicio(self):
        return self._inicio

    def ultimo_punto(self):
        return self._inicio if self._inicio is not None else self._ultimo

    def previsualizar(self, cand):
        self.ventana.previsualizacion.mostrar(cand.punto, desde=self._inicio)

    def cancelar(self):
        habia = self._inicio is not None
        self._inicio = None
        return habia

    def reiniciar(self):
        self._inicio = self._ultimo = None
        self.seccion = None

    def clic(self, x, y, cand):
        if cand.punto is None:
            self.ventana.mensaje("Acércate a un punto de la rejilla o a un nodo, o escribe x, y, z")
            return
        self.poner(cand.punto)

    def punto_escrito(self, punto):
        self.poner(punto)

    def poner(self, punto):
        punto = np.asarray(punto, dtype=float)
        if self._inicio is None:                    # primer punto: solo se recuerda
            self._inicio = punto
            return
        inicio, self._inicio = self._inicio, None   # segundo punto: se crea la barra
        self._ultimo = punto
        if np.linalg.norm(punto - inicio) < TOL_LONGITUD:
            self.ventana.mensaje("La barra tendría longitud cero")
            return
        poner_barras(self.ventana, inicio, punto, self.seccion, self.ventana.otras_cotas())


def poner_barras(ventana, inicio, punto, seccion, otras_cotas=()):
    """Una barra de inicio a punto (y, en planta con Todos o Similares, la misma en los otros niveles: se
    cambia la z de los dos puntos por la cota de cada uno; una columna baja lo mismo). Crea o reutiliza los
    nodos (los que falten se crean ahora, no en el primer clic: si se cancela, no quedan sueltos). Todo en un
    paso de Deshacer. Lo usan Elemento y Columna."""
    modelo = ventana.modelo
    inicio, punto = np.asarray(inicio, dtype=float), np.asarray(punto, dtype=float)
    pares = [(inicio, punto)]
    for cota in otras_cotas:
        dz = cota - punto[2] if abs(inicio[2] - punto[2]) > TOL_LONGITUD else cota - inicio[2]
        pares.append((inicio + [0, 0, dz], punto + [0, 0, dz]))
    faltan = []
    for a, b in pares:
        ni, nj = modelo.nodo_en(*a), modelo.nodo_en(*b)
        if ni is None or nj is None or modelo.elemento_entre(ni, nj) is None:
            faltan.append((a, b))
    if not faltan:
        ni, nj = modelo.nodo_en(*inicio), modelo.nodo_en(*punto)
        ventana.mensaje(f"Ya existe la barra {modelo.elemento_entre(ni, nj)} entre los nodos {ni} y {nj}")
        return []
    sec = modelo.secciones.get(seccion)
    ventana.antes_de_cambiar()
    nuevas = []
    for a, b in faltan:
        ni, nj = modelo.nodo_en(*a), modelo.nodo_en(*b)
        if ni is None:
            ni = modelo.agregar_nodo(*(float(c) for c in a))
        if nj is None:
            nj = modelo.agregar_nodo(*(float(c) for c in b))
        nuevas.append(modelo.agregar_elemento(ni, nj, sec.material if sec is not None else None,
                                              seccion if sec is not None else None))
    eid = nuevas[0]
    el = modelo.elementos[eid]
    if len(nuevas) > 1:
        texto = f"{len(nuevas)} barras agregadas (en {len(nuevas)} niveles)"
    elif sec is not None:
        texto = f"Elemento {eid} agregado (nodos {el.ni} y {el.nj}): {textos.nombre(sec, modelo)}"
    else:
        texto = (f"Elemento {eid} agregado (nodos {el.ni} y {el.nj}), sin sección: asígnala con Asignar → Barras → "
                 "Sección")
    ventana.modelo_cambiado(texto + ("" if sec is not None or len(nuevas) == 1 else ", sin sección"))
    return nuevas


class AgregarColumna(Herramienta):
    """Columna (en planta, como en ETABS): un clic en un cruce de ejes (o un nodo) pone una columna desde ese
    nivel hasta el de abajo, con la sección elegida en Propiedades. Con Todos o Similares (barra de abajo),
    también en esos niveles."""
    usa_previsualizacion = True

    def __init__(self, ventana):
        super().__init__(ventana)
        self.seccion = None

    def indicacion(self):
        return "Columna: clic en un cruce de ejes de la planta (va de este nivel al de abajo)"

    def mostrar_panel(self):
        v = self.ventana
        if self.seccion != SIN_SECCION and self.seccion not in v.modelo.secciones:
            columnas = [v.modelo.elementos[e].seccion for e in v.modelo.elementos if v.modelo.es_columna(e)]
            rectangulares = [s for s, sec in v.modelo.secciones.items()
                             if sec.concreto is not None and sec.concreto.forma == "rectangular"]
            self.seccion = next((s for s in columnas if s in v.modelo.secciones), None) or \
                (rectangulares or list(v.modelo.secciones) or [SIN_SECCION])[0]
        v.propiedades.mostrar_panel_elemento(v.modelo, self.seccion, "Agregar columna",
                                             "Las columnas nuevas llevan esta sección (y su material). En planta, "
                                             "clic en un cruce de ejes: la columna baja hasta el nivel de abajo:")
        return True

    def _abajo(self, punto):
        """El punto en el nivel de abajo, o None."""
        v = self.ventana
        cotas = sorted(n.cota for n in v.modelo.ejes.niveles if n.cota < punto[2] - TOL_LONGITUD)
        return None if not cotas else np.array([punto[0], punto[1], cotas[-1]])

    def previsualizar(self, cand):
        v = self.ventana
        if v.plano.tipo != "planta" or cand.punto is None or self._abajo(cand.punto) is None:
            v.previsualizacion.ocultar()
            return
        v.previsualizacion.mostrar(cand.punto, desde=self._abajo(cand.punto))

    def clic(self, x, y, cand):
        v = self.ventana
        if v.plano.tipo != "planta":
            v.mensaje("Columna: se pone en planta (botón Planta, arriba)")
            return
        if cand.punto is None:
            v.mensaje("Acércate a un cruce de ejes o a un nodo")
            return
        abajo = self._abajo(cand.punto)
        if abajo is None:
            v.mensaje("No hay un nivel debajo de este")
            return
        otras = [c for c in v.otras_cotas() if self._abajo(np.array([0.0, 0.0, c])) is not None]
        poner_barras(v, abajo, cand.punto, self.seccion, otras)


class Asignar(Seleccionar):
    """Base de las opciones del menú Asignar (decisión del usuario, noviembre de 2026: como ETABS, se asigna a
    lo elegido). El clic y la ventana siguen eligiendo (es un Seleccionar) y Propiedades muestra el formulario
    con el botón "Aplicar a N barras" (o nodos, o paños); cada Aplicar es un paso de Deshacer. Esc vuelve a
    Seleccionar sin perder lo elegido."""
    objeto = "barra"                   # a qué se aplica: "barra", "nodo" o "pano"
    plural = "barras"

    def objetivos(self):
        """Los IDs elegidos de su tipo (un apoyo elegido cuenta como su nodo; una losa, como sus paños)."""
        v = self.ventana
        ids = []
        for tipo, ident in v.elegidos:
            if self.objeto == "nodo" and tipo == "apoyo":
                tipo = "nodo"
            if self.objeto == "pano" and tipo == "losa" and ident in getattr(v.modelo, "losas", {}):
                ids.extend(p for p in v.modelo.losas[ident].panos if p not in ids)
                continue
            if tipo == self.objeto and ident not in ids:
                ids.append(ident)
        return ids

    def formulario(self):
        """Muestra el formulario de Propiedades (lo redefine cada opción)."""

    def mostrar_panel(self):
        self.formulario()
        self.ventana.propiedades.panel.poner_aplicar(len(self.objetivos()), self.plural)
        return True

    def aplicar(self):
        """Aplica el formulario a lo elegido (lo redefine cada opción)."""


class AsignarSeccion(Asignar):
    """Asignar → Barras → Sección: la sección elegida en Propiedades (y, con ella, su material) a las barras
    elegidas. Crear, editar y eliminar secciones es de Definir → Secciones."""

    def __init__(self, ventana):
        super().__init__(ventana)
        self.seccion = None                # ID de la sección que se asigna

    def formulario(self):
        v = self.ventana
        if self.seccion not in v.modelo.secciones:
            self.seccion = min(v.modelo.secciones) if v.modelo.secciones else None
        v.propiedades.mostrar_panel_asignar(v.modelo, self.seccion)

    def reiniciar(self):
        self.seccion = None

    def aplicar(self):
        v = self.ventana
        if self.seccion not in v.modelo.secciones:
            v.mensaje("Primero define una sección (Definir → Secciones…)")
            return
        barras = [e for e in self.objetivos() if v.modelo.elementos[e].seccion != self.seccion]
        sec = v.modelo.secciones[self.seccion]
        if not barras:
            v.mensaje(f"Las barras elegidas ya tienen {textos.nombre(sec, v.modelo)}")
            return
        v.antes_de_cambiar()
        for eid in barras:
            v.modelo.asignar_seccion(eid, self.seccion)
        v.modelo_cambiado(f"{textos.nombre(sec, v.modelo)} en {len(barras)} barra{'s' if len(barras) != 1 else ''}")


class AsignarGiro(Asignar):
    """Asignar → Barras → Giro α: el giro de la sección (grados) de las barras elegidas."""

    def formulario(self):
        v = self.ventana
        barras = self.objetivos()
        alfas = {v.modelo.elementos[e].alfa for e in barras}
        if len(alfas) == 1 and not v.propiedades.panel.panel_giro.isVisible():   # al abrirlo: el de todas
            v.propiedades.panel.panel_giro.alfa.poner(float(next(iter(alfas))))
        v.propiedades.mostrar_panel_giro()

    def aplicar(self):
        v = self.ventana
        alfa = float(v.propiedades.panel.panel_giro.alfa.valor())
        barras = [e for e in self.objetivos() if abs(v.modelo.elementos[e].alfa - alfa) > 1e-12]
        if not barras:
            v.mensaje(f"Las barras elegidas ya tienen α = {alfa:g}°")
            return
        v.antes_de_cambiar()
        for eid in barras:
            v.modelo.elementos[eid].alfa = alfa
        v.modelo_cambiado(f"α = {alfa:g}° en {len(barras)} barra{'s' if len(barras) != 1 else ''}")


class AsignarLiberaciones(Asignar):
    """Asignar → Barras → Liberaciones: las del panel (12 casillas, N a Mz en i y en j) a las barras elegidas.
    Se rechaza lo que deja una barra inestable (modelo.estructura.validar_liberaciones)."""

    def formulario(self):
        v = self.ventana
        panel = v.propiedades.panel.panel_liberaciones
        barras = self.objetivos()
        if barras and not panel.isVisible():       # al abrirlo: las de la primera barra
            panel.poner(v.modelo.elementos[barras[0]].liberaciones)
        v.propiedades.mostrar_panel_liberaciones()

    def aplicar(self):
        from modelo.estructura import validar_liberaciones
        v = self.ventana
        lib = v.propiedades.panel.panel_liberaciones.valores()
        try:
            validar_liberaciones(lib)
        except ValueError as e:
            v.mensaje(str(e))
            return
        barras = self.objetivos()
        v.antes_de_cambiar()
        for eid in barras:
            v.modelo.liberar(eid, lib)
        texto = "sin liberaciones" if not any(lib) else "con liberaciones"
        v.modelo_cambiado(f"{len(barras)} barra{'s' if len(barras) != 1 else ''} {texto}")


class AsignarApoyo(Asignar):
    """Asignar → Nodos → Apoyo: el tipo de apoyo elegido en Propiedades a los nodos elegidos."""
    objeto, plural = "nodo", "nodos"

    def __init__(self, ventana):
        super().__init__(ventana)
        self.tipo = "empotrado"

    def formulario(self):
        self.ventana.propiedades.mostrar_panel_apoyo(self.tipo)

    def aplicar(self):
        v = self.ventana
        nodos = [n for n in self.objetivos() if v.modelo.nodos[n].apoyo != TIPOS[self.tipo]]
        if not nodos:
            v.mensaje(f"Los nodos elegidos ya son {NOMBRES[self.tipo].lower()}")
            return
        v.antes_de_cambiar()
        for nid in nodos:
            v.modelo.restringir(nid, *TIPOS[self.tipo])
        texto = "sin apoyo" if self.tipo == "libre" else NOMBRES[self.tipo].lower()
        v.modelo_cambiado(f"{len(nodos)} nodo{'s' if len(nodos) != 1 else ''}: {texto}")


class AsignarCargaNodo(Asignar):
    """Asignar → Cargas → En nodos: la carga del panel (ejes globales) en los nodos elegidos, en el caso
    activo. Reemplaza las que tenían en ese caso o se suma a ellas."""
    objeto, plural = "nodo", "nodos"
    muestra_cargas = True

    def formulario(self):
        v = self.ventana
        v.propiedades.mostrar_panel_carga("nodo", v.modelo.casos[v.caso_activo()].nombre)

    def aplicar(self):
        v = self.ventana
        panel = v.propiedades.panel.panel_carga_nodo
        valores = panel.valores()
        if not any(valores):
            v.mensaje("Escribe algún valor de fuerza o momento")
            return
        caso = v.caso_activo()
        if v.modelo.es_automatico(caso):
            v.mensaje(AVISO_AUTOMATICO)
            return
        nodos = self.objetivos()
        v.antes_de_cambiar()
        for nid in nodos:
            if panel.reemplazar.isChecked():
                for cid in v.modelo.cargas_en("nodo", nid, caso):
                    v.modelo.eliminar_carga(cid)
            v.modelo.agregar_carga_nodal(nid, valores, caso)
        v.modelo_cambiado(f"Carga en {len(nodos)} nodo{'s' if len(nodos) != 1 else ''}")


class AsignarCargaBarra(Asignar):
    """Asignar → Cargas → En barras: la carga del panel (uniforme, trapezoidal, puntual o momento) en las
    barras elegidas, en el caso activo. Se suma a las que tenían o las reemplaza. Si a (o b) no cabe en alguna
    barra, no se pone en ninguna y se avisa cuál."""
    muestra_cargas = True

    def formulario(self):
        v = self.ventana
        v.propiedades.mostrar_panel_carga("barra", v.modelo.casos[v.caso_activo()].nombre)

    def aplicar(self):
        v = self.ventana
        panel = v.propiedades.panel.panel_carga_barra
        tipo, valor, direccion, a, valor2, b = panel.valores()
        trapezoidal = tipo == "trapezoidal"
        if valor == 0 and (not trapezoidal or valor2 == 0):
            v.mensaje("Escribe el valor de la carga")
            return
        caso = v.caso_activo()
        if v.modelo.es_automatico(caso):
            v.mensaje(AVISO_AUTOMATICO)
            return
        barras = self.objetivos()
        for eid in barras:
            el = v.modelo.elementos[eid]
            largo = v.modelo.nodos[el.ni].distancia(v.modelo.nodos[el.nj])
            if tipo != "uniforme" and a > largo + TOL_LONGITUD:
                v.mensaje(f"a es mayor que el largo de la barra {eid} ({largo:.3f} m)")
                return
            if trapezoidal and (b if b is not None else largo) <= a + TOL_LONGITUD:
                v.mensaje(f"La carga debe terminar (b) después de empezar (a); la barra {eid} mide {largo:.3f} m")
                return
        v.antes_de_cambiar()
        for eid in barras:
            if panel.reemplazar.isChecked():
                for cid in v.modelo.cargas_en("barra", eid, caso):
                    v.modelo.eliminar_carga(cid)
            if trapezoidal:
                v.modelo.agregar_carga_barra(eid, tipo, valor, direccion, a, caso, valor2=valor2, b=b)
            else:
                v.modelo.agregar_carga_barra(eid, tipo, valor, direccion, a, caso)
        v.modelo_cambiado(f"Carga en {len(barras)} barra{'s' if len(barras) != 1 else ''}")


class AsignarCargasArea(Asignar):
    """Asignar → Paños → Cargas de área: la muerta adicional y la viva de los paños elegidos (una losa elegida
    cuenta con todos sus paños). Se prueba como cualquier cambio de losas (ventana._cambiar_losas)."""
    objeto, plural = "pano", "paños"

    def formulario(self):
        v = self.ventana
        panos = self.objetivos()
        panel = v.propiedades.panel.panel_area
        if panos and not panel.isVisible():        # al abrirlo: los valores del primero, para partir de ahí
            pano = v.modelo.losas[v.modelo.losa_de_pano(panos[0])].panos[panos[0]]
            panel.muerta.poner(pano.muerta)
            panel.viva.poner(pano.viva)
        v.propiedades.mostrar_panel_area()

    def aplicar(self):
        v = self.ventana
        panel = v.propiedades.panel.panel_area
        muerta, viva = panel.muerta.valor(), panel.viva.valor()
        panos = self.objetivos()

        def cambiar(m):
            for pid in panos:
                pano = m.losas[m.losa_de_pano(pid)].panos[pid]
                pano.muerta, pano.viva = muerta, viva
        v._cambiar_losas(cambiar, f"Cargas de área en {len(panos)} paño{'s' if len(panos) != 1 else ''}")


class AgregarLosa(Herramienta):
    """Agregar losa de viguetas: un paño entre dos vigas. Clic en la primera viga de apoyo y en la de
    enfrente (paralela, al mismo nivel); las viguetas van perpendiculares a ellas. El paño va a la losa
    elegida en el panel (o a una nueva, con su vigueta T y las viguetas del paño de referencia), con
    sus cargas de área. Las vigas laterales se buscan solas. Se prueba en una copia del modelo: si el
    paño no sirve (vigas no paralelas, que no llegan de nodo a nodo…), se avisa y no cambia nada."""

    def __init__(self, ventana):
        super().__init__(ventana)
        self._primera = None             # ID de la primera viga ya elegida
        self.losa = None                 # losa a la que van los paños (None = una nueva)

    def mostrar_panel(self):
        v = self.ventana
        if self.losa not in v.modelo.losas:
            self.losa = None
        v.propiedades.mostrar_panel_losa(v.modelo, self.losa, self._primera)
        return True

    def cancelar(self):
        habia = self._primera is not None
        self._primera = None
        if habia:
            self.ventana.marcados = []
            self.ventana.pintar()
            self.mostrar_panel()
        return habia

    def reiniciar(self):
        self.cancelar()
        self.losa = None

    def clic(self, x, y, cand):
        v = self.ventana
        eid = barra_cercana(v.vista.renderer, v.modelo, x, y, ui.TOL_SELECCION_PX, self._barras())
        if eid is None or v.modelo.es_columna(eid):
            v.mensaje("Haz clic sobre una viga (una barra horizontal)")
            return
        if self._primera is None or self._primera == eid:
            self._primera = eid
            v.marcados = [("barra", eid)]
            v.pintar()
            v.mensaje(f"Viga {eid}: ahora la viga de enfrente, paralela (Esc cancela)")
            self.mostrar_panel()
            return
        a, self._primera = self._primera, None
        v.marcados = []
        datos = v.propiedades.panel_losa.valores()
        lid = datos["losa"] if datos["losa"] in v.modelo.losas else None
        if lid is None and datos["vigueta"] is None:
            v.mensaje("Primero define la vigueta: una sección T (Definir → Secciones → Nueva T…)")
            self.mostrar_panel()
            return

        def poner(modelo):
            nueva = lid if lid is not None else modelo.agregar_losa("", datos["vigueta"], datos["n"])
            return nueva, modelo.agregar_pano(nueva, a, eid, datos["muerta"], datos["viva"])

        try:
            poner(copy.deepcopy(v.modelo))                # primero en una copia: si no sirve, no cambia nada
        except (ValueError, KeyError) as e:
            v.mensaje(f"No se pudo poner el paño: {e}")
            v.pintar()
            self.mostrar_panel()
            return
        v.antes_de_cambiar()
        nueva, pid = poner(v.modelo)
        self.losa = nueva
        v.modelo_cambiado(f"Paño {pid} agregado a {v.modelo.losas[nueva].nombre} (vigas {a} y {eid})")
