"""Ventana principal.

Organización (como ETABS y Civil 3D):
- Arriba: menús con palabras (Archivo, Editar, Ver, Definir, Configuración) y una barra con íconos:
  Deshacer y Rehacer; Sistema; Caso (o Combinación) y Σ; Analizar (▶); y los resultados. A la derecha,
  cómo se mira: las vistas 3D, Planta y Elevación (con la lista del nivel o del eje y ▲ ▼) y Medir.
- Izquierda: las herramientas que cambian lo que hace el clic (Seleccionar, Nodo, Elemento, Asignar
  sección, Apoyo y cargas) y el Explorador del modelo (pestañas Modelo y Tablas).
- Derecha: Propiedades de lo seleccionado (y, con una columna, la pestaña Interacción).
- Abajo del dibujo: el panel Diagrama (abierto al iniciar; se cierra y se abre desde Ver), que
  muestra para la barra elegida lo mismo que está prendido en la barra de arriba.
- Abajo de todo: la barra de comandos (activa solo con Nodo o Elemento) y la barra de estado, con el
  anillo de carga (solo mientras algo tarda) y la posición del puntero a la izquierda, y Ejes, Snap,
  Etiquetas, Sección real con el deslizador de transparencia, Cargas, Reacciones y Encuadre a la derecha.
Los paneles se pueden agrandar, mover de lado, cerrar y volver a abrir desde el menú Ver (no se
desacoplan como ventanas sueltas).

Vistas (vista3d/planos.py): en 3D se ve todo; en la planta de un nivel o la elevación de un eje, solo lo de
ese plano (self.filtro), con la cámara paralela y sin girar, y los clics caen en el plano.

Tres estados (los aplica _actualizar_modo; lo que no se usa en cada uno queda en gris):
1. Editar: se cambia el modelo con las herramientas de la izquierda y se ven las cargas del caso
   elegido. Los resultados y Σ, en gris; se ve la lista de casos.
2. Resultados de un caso: se ve la deformada o un diagrama del caso elegido. Las herramientas de la
   izquierda (todas, también Seleccionar), en gris. No se dibujan cargas. El clic sobre un nodo, un
   apoyo o una barra sigue seleccionando (para ver sus datos en Propiedades y en Diagrama).
3. Resultados de una combinación (Σ marcado): igual, y en el lugar de la lista de casos, la de
   combinaciones (una sola lista: la que no se usa se esconde).
De Editar a los resultados se pasa con ▶ (Analizar), que queda marcado; de vuelta, con otro clic en
▶. Cualquier cambio del modelo vuelve a Editar y borra el análisis.
Al entrar a los resultados la Sección real se apaga sola (los diagramas y la deformada se leen mejor
sobre las barras como líneas); se puede prender a mano y, al volver a Editar, queda como estaba.
Los desplazamientos (Deformada ▾: total, Δx, Δy o Δz) van en ejes globales; las fuerzas internas (N,
V, M y T), en los ejes locales de cada barra, que se dibujan sobre la barra seleccionada (menos con la
deformada a la vista, para que no se confundan con los globales).
La lógica de cada herramienta está en herramientas.py; la de la rejilla 3D y el snap, en vista3d/rejilla.py.
"""
import copy
from contextlib import contextmanager
from functools import wraps
from pathlib import Path

import numpy as np

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (QApplication, QDockWidget, QFileDialog, QLabel, QLineEdit, QMainWindow, QMenu,
                               QMessageBox, QSizePolicy, QSlider, QSplitter, QToolBar, QToolButton, QVBoxLayout,
                               QWidget)

from configuracion import colores, formato
from configuracion import interfaz as ui
from interfaz import ocupado, textos
from interfaz.ocupado import Indicador
from interfaz.vista3d.camara import leer_camara, poner_camara
from interfaz.ventanas.casos import DialogoCasos, DialogoCombinaciones
from interfaz.ventanas.definir import Destino, DialogoDefinir, menu_definir
from interfaz.ventanas.ejes import DialogoEjes
from interfaz.ventanas.interaccion import VentanaDiagrama
from interfaz.ventanas.dialogo_configuracion import DialogoConfiguracion
from interfaz.vista3d.cargas import dibujar_cargas
from interfaz.vista3d.dibujo import dibujar_ejes_locales, dibujar_modelo, dibujar_rejilla
from interfaz.vista3d.resultados import (DEFORMADAS, NOMBRE_DEFORMADA, dibujar_deformada, dibujar_diagrama,
                                         dibujar_envolvente, dibujar_escala_dc, dibujar_reacciones)
from interfaz.paneles.diagrama import PanelDiagrama
from interfaz.paneles.explorador import Explorador
from interfaz.historial import Historial
from interfaz.herramientas import (AgregarColumna, AgregarElemento, AgregarLosa, AgregarNodo, Asignar, AsignarApoyo,
                                   AsignarLiberaciones,
                                   AsignarCargaBarra, AsignarCargaNodo, AsignarCargasArea, AsignarGiro, AsignarSeccion,
                                   Seleccionar)
from interfaz.vista3d.losas import cargas_de_area, cortes_superiores, resumenes as resumenes_losas
from interfaz.vista3d.vista_modelo import VistaModelo
from interfaz.vista3d.planos import (TIPOS_VISIBLES, TRES_D, Visibilidad, direccion_camara, filtro as filtro_de,
                                     planos_de, plantas, tipo_de_barra, vecino)
from interfaz.iconos import icono
from interfaz.paneles.comunes import BotonMenu, Lista, ListaDosColumnas, MenuPersistente, poner_titulo, sin_tooltip
from interfaz.vista3d.rejilla import (Candidato, candidato, ejes_por_defecto, geometria_rejilla, interpretar,
                                      texto_coordenadas)
from interfaz.paneles.propiedades import Propiedades
from interfaz.vista3d.seleccion import elemento_en, en_rectangulo
from interfaz.ventanas.derivas import VentanaDerivas
from interfaz.ventanas.matriz import VentanaMatriz
from interfaz.tema import aplicar_tema
from modelo import Modelo, archivo
from modelo import combinaciones as comb
from modelo import concreto as cc
from modelo import losas as ml
from modelo import vigas_continuas as vc
from modelo.analisis import (FUERZAS_GLOBALES, analizar, cargas_de_losas, combinar, demandas_columna, envolvente,
                             geometria, preparar_deformadas)
from modelo.apoyos import TIPOS
from modelo.diseno_vigueta import disenar_losa
from modelo.diseno_columna import disenar_columnas
from modelo.diseno_viga import curvas_dc, disenar_vigas, relaciones
from modelo.interaccion import relaciones_columnas, seccion_columna
from modelo.ejes import desde_nodos

# Vistas en mosaico (Configuración → Interfaz): cuántas vistas y en qué ranuras del mosaico (0 y 1 arriba, 2 y 3 abajo)
DISTRIBUCIONES = {"Una": (0,), "Dos lado a lado": (0, 1), "Dos arriba y abajo": (0, 2), "Cuatro": (0, 1, 2, 3)}
# Menú Etiquetas: (clave, texto); y el parámetro de ui donde se guarda cómo quedó cada casilla (preferencias, "Estado")
ETIQUETAS = (("etiquetas", "Números de nodo"), ("numeros_barras", "Números de barra"),
             ("valores_cargas", "Valores de las cargas"), ("valores_resultados", "Valores de los resultados"),
             ("valores_reacciones", "Valores de las reacciones"),
             ("ejes_locales", "Ejes locales de la barra seleccionada"))
ETIQUETAS_GUARDADAS = {"etiquetas": "ETIQUETAS_VISIBLES", "numeros_barras": "NUMEROS_BARRAS_VISIBLES",
                       "valores_cargas": "VALORES_CARGAS_VISIBLES", "valores_resultados": "VALORES_RESULTADOS_VISIBLES",
                       "valores_reacciones": "VALORES_REACCIONES_VISIBLES", "ejes_locales": "EJES_LOCALES_VISIBLES"}
CARGAS_GUARDADAS = {"barras": "CARGAS_BARRAS_VISIBLES", "areas": "CARGAS_AREAS_VISIBLES",
                    "losas": "CARGAS_LOSAS_VISIBLES"}
PANELES_GUARDADOS = {"explorador": "EXPLORADOR_VISIBLE", "propiedades": "PROPIEDADES_VISIBLE",
                     "diagrama": "DIAGRAMA_VISIBLE"}
ENVOLVENTE = "ENV"            # clave de la envolvente de diseño en la lista Combinación (y en la caché _combinados)
DISENO_VIGAS = ("diseño", "vigas")          # en la caché _combinados: {ID de barra: DisenoViga}
DC_COLUMNAS = ("diseño", "columnas")        # en la caché _combinados: {ID de barra: RelacionColumna}
DISENO_COLUMNAS = ("diseño", "estribos")   # en la caché _combinados: {ID de barra: DisenoColumna}
ENVOLVENTE_SERVICIO = "ENVS"  # la de servicio (las 4 combinaciones sin mayorar: de ahí sale Ma)
ENVOLVENTES = (ENVOLVENTE, ENVOLVENTE_SERVICIO)
DISENO, SERVICIO = 0, 1       # columnas de la lista Combinación
TECLAS_A_COMANDOS = set("0123456789.-@")   # escritas sobre la vista, van a la barra de comandos
HERRAMIENTAS_DE_CARGA = ("carga_nodo", "carga_barra")
BLOQUEADO = textos.BLOQUEADO


def _plural(n, palabra):
    return f"{n} {palabra}{'s' if n != 1 else ''}"


def _completar_ejes(modelo):
    """Un modelo sin ejes (un ejemplo armado en código, o el vacío del arranque) los toma de sus nodos o, si
    no tiene nodos, los de un modelo nuevo (Configuración → Ejes). No cuenta como un cambio del modelo."""
    if modelo.ejes.vacio():
        modelo.ejes = desde_nodos(modelo) if modelo.nodos else ejes_por_defecto()


def _por_vista(metodo):
    """Lo que se dibuja se dibuja en cada vista: si no se está dibujando una en particular (ventana._actual),
    el método se repite en todas, con self.vista, self.plano, self.dibujado... de cada una."""
    @wraps(metodo)
    def envoltura(self, *args, **kwargs):
        if self._actual is not None:
            return metodo(self, *args, **kwargs)
        resultado = None
        for vista in self.vistas:
            with self._en(vista):
                resultado = metodo(self, *args, **kwargs)
        return resultado
    return envoltura


def _factor_texto(factor):
    """×236, ×12.5 o ×0.75: el factor de la deformada, sin decimales de más."""
    decimales = 0 if factor >= 100 else 1 if factor >= 10 else 2
    texto = f"{factor:.{decimales}f}"
    return texto.rstrip("0").rstrip(".") if "." in texto else texto


class Ventana(QMainWindow):
    modelo_actualizado = Signal()               # el modelo o las unidades cambiaron (Definir lo escucha)
    archivo_usado = Signal(str, bool)           # (ruta, abierto): se abrió o se guardó con otro nombre (True), o se guardó (False)
    al_inicio = Signal()                        # Archivo → Cerrar: volver a la pantalla de inicio

    def __init__(self, modelo=None, ruta=None):
        super().__init__()
        # Pantalla de inicio (interfaz/aplicacion.py la conecta con conectar_inicio)
        self.recientes = None                      # la lista de recientes (Archivo → Abrir reciente)
        self.resize(*ui.TAMANO_VENTANA)

        self.modelo = modelo if modelo is not None else Modelo()
        _completar_ejes(self.modelo)
        self.ruta = Path(ruta) if ruta else None   # archivo del modelo (None = todavía sin guardar)
        self.modificado = False
        self.elegidos = []                         # lo seleccionado, en orden: ("nodo", id), ("barra", id)...
        self.seleccion = None                      # el principal: el último elegido (o None)
        self.resaltado = None                      # lo que está bajo el mouse con Seleccionar
        self.marcados = []                         # barras de la sección o el material elegidos en el Explorador
        self._en_propiedades = None                # lo que muestra el panel Propiedades
        self.candidato = Candidato()               # dónde caería un clic ahora
        self._cerrando = False
        self.diagramas = []                        # ventanas de diagramas de interacción abiertas
        self.historial = Historial()               # Deshacer (Ctrl+Z) y Rehacer (Ctrl+Y)
        self.resultados = None                     # {caso: ResultadoCaso} del último análisis vigente
        self.modo_resultados = False               # True: se ven resultados y no se edita (▶ marcado)
        self.ver_combinaciones = False             # en resultados: se ve una combinación (Σ), no un caso
        self.resultado_visible = None              # None, "deformada", "Dx", "Dy", "Dz", "N", "T", "V_YZ"… o "M_YZ"…
        self._ultimo_resultado = "deformada"       # lo último que se vio: es lo que muestra ▶ al entrar
        self.factor_deformada = None               # cuánto se amplificó la deformada dibujada
        self._escala_diagrama = 0.0                # la del diagrama dibujado (para el corte del panel Diagrama)
        self._diagrama_de = None                   # las barras cuyo diagrama se dibujó (None: todas)
        self._corte = None                         # (ID de barra, x) del corte del panel Diagrama, o None
        self._combinados = {}                      # {clave de combinación: ResultadoCaso} (caché)
        self.opacidad_concreto = 1.0               # de las cajas de la sección real (deslizador de abajo)
        self._ancho_normal = None                  # ancho de Propiedades antes de ensancharlo (pestaña Interacción)
        self._seccion_real_antes = None            # cómo estaba Sección real antes de analizar (None: editando)
        self._cambiando_seccion_real = False       # la está cambiando el programa: no redibujar dos veces
        # Sistemas de vigueta (lista Sistema): con uno a la vista, self.modelo es el modelo generado de su
        # franja (no se edita) y el modelo 3D espera en _principal, con sus resultados
        self.sistema = None                        # (ID de losa, letra de la franja) que se ve, o None
        self._sv = None                            # su SistemaVigueta (con un caso por cada caso de viva)
        self._principal = None
        self._resultados_principal = None
        self._cache = {}                           # cálculos de las losas: "resumenes", "cargas", ("diseno", ID)
        # Vistas del modelo (vista3d/vista_modelo.py): cada una con su cámara, su plano (3D, la planta de un
        # nivel o la elevación de un eje), lo dibujado, el cubo y Medir. La activa es la del último clic.
        # self.vista, self.plano, self.filtro, self.dibujado... son los de la vista "actual" (_vista_actual):
        # la que se está dibujando, la del evento del mouse que se atiende, o si no, la activa
        self._actual = None                        # la vista que se dibuja ahora (redibujar recorre todas)
        self._evento = None                        # la vista de donde viene el evento del mouse que se atiende
        # El mosaico (Configuración → Interfaz): dos filas de dos ranuras en QSplitter; cada vista nace en su ranura y no
        # se mueve de ahí (cambiar de padre un widget de VTK puede romper su ventana nativa): se muestra o se esconde
        self._filas = QSplitter(Qt.Vertical)
        self._filas.setChildrenCollapsible(False)
        self._columnas = [QSplitter(Qt.Horizontal), QSplitter(Qt.Horizontal)]
        for fila in self._columnas:
            fila.setChildrenCollapsible(False)
            self._filas.addWidget(fila)
        self._ranuras = [VistaModelo(self), None, None, None]
        self._columnas[0].addWidget(self._ranuras[0])
        self._columnas[1].hide()
        self.vistas = [self._ranuras[0]]
        self.vista_activa = self.vistas[0]
        self.distribucion = "Una"
        centro = QWidget()
        capa = QVBoxLayout(centro)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self._filas)
        self.setCentralWidget(centro)
        self.ventana_matriz = VentanaMatriz(self)
        self.ventana_derivas = VentanaDerivas(self)
        # Las casillas de la vista se guardan en las preferencias al cambiarlas (_recordar): un momento después,
        # para escribir una sola vez si cambian varias seguidas
        self._reloj_preferencias = QTimer(self)
        self._reloj_preferencias.setSingleShot(True)
        self._reloj_preferencias.setInterval(500)
        self._reloj_preferencias.timeout.connect(self._guardar_preferencias)

        self._crear_paneles()
        self._crear_menus()
        self._crear_barra_definir()
        self._crear_herramientas()
        self._crear_barra_comandos()
        self._crear_barra_inferior()

        self._actualizar_modo()
        self.redibujar(reiniciar_camara=True)
        for vista in self.vistas:
            vista.crear_cubo()                     # cubo de vistas, arriba a la derecha
        if ui.DISTRIBUCION_VISTAS in DISTRIBUCIONES and ui.DISTRIBUCION_VISTAS != "Una":
            self.poner_distribucion(ui.DISTRIBUCION_VISTAS, guardar=False)
        self.explorador.actualizar(self.modelo, self.caso_activo())
        self._mostrar_propiedades(None)
        self._actualizar_titulo()
        self._actualizar_deshacer()
        self.actualizar_indicacion()
        self._actualizar_puntero()
        esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        esc.activated.connect(self.cancelar)
        # El pulso de lo seleccionado: lo elegido late suavemente en grises (Configuración → Vista)
        self._pulso = QTimer(self)
        self._pulso.setInterval(ui.INTERVALO_PULSO_MS)
        self._pulso.timeout.connect(self._latir)
        self._fase_pulso = 0.0

    # ---------- Selección: varios elegidos, con un principal ----------
    @property
    def seleccion(self):
        """El principal de la selección: el último elegido (el que muestran Propiedades, Diagrama, los ejes
        locales y la pestaña Interacción), o None."""
        return self.elegidos[-1] if self.elegidos else None

    @seleccion.setter
    def seleccion(self, item):
        self.elegidos = [item] if item is not None else []

    # ---------- Las vistas: la actual, la activa y los eventos de cada una ----------
    def _vista_actual(self):
        """La vista sobre la que se trabaja ahora: la que se está dibujando, la del evento que se atiende o
        la activa."""
        return self._actual or self._evento or self.vista_activa

    @contextmanager
    def _en(self, vista):
        """Dentro del with, self.vista, self.plano, self.dibujado... son los de esa vista."""
        antes, self._actual = self._actual, vista
        try:
            yield
        finally:
            self._actual = antes

    def _en_evento(self, vista, funcion):
        """Atiende un evento del mouse de esa vista: lo que mire el mouse (el plano, la cámara, lo dibujado)
        es de ella. Presionar el botón la vuelve la activa."""
        antes, self._evento = self._evento, vista
        try:
            funcion()
        finally:
            self._evento = antes

    def activar_vista(self, vista):
        """La vista pasa a ser la activa (la del último clic): los botones de la vista la siguen."""
        if vista is self.vista_activa or vista not in self.vistas:
            return
        self.vista_activa = vista
        self._marcar_activa()
        self._llenar_planos()
        self.actualizar_indicacion()

    def _marcar_activa(self):
        mosaico = len(self.vistas) > 1
        for v in self.vistas:
            v.poner_mosaico(mosaico, v is self.vista_activa)

    def _titular(self, vista):
        """El título de una vista en el mosaico: "3D", "Planta · Nivel 1" o "Elevación · Eje B"."""
        p = vista.plano
        vista.poner_titulo("3D" if p.es_3d else f"{'Planta' if p.tipo == 'planta' else 'Elevación'} · {p.titulo}")

    def poner_distribucion(self, nombre, guardar=True):
        """Configuración → Interfaz → Vistas del modelo: una vista, dos (lado a lado o arriba y abajo) o cuatro, en mosaico (como ETABS). Las
        vistas nuevas abren en la planta del primer nivel, en la elevación del primer eje o en 3D; cada una
        tiene su cámara, su plano y su Mostrar. Una sola selección se ve en todas."""
        if nombre not in DISTRIBUCIONES:
            return
        ranuras = DISTRIBUCIONES[nombre]
        nuevas = []
        for i in ranuras:
            if self._ranuras[i] is None:
                vista = VistaModelo(self)
                self._ranuras[i] = vista
                fila = self._columnas[i // 2]
                fila.insertWidget(0 if i % 2 == 0 else fila.count(), vista)
                nuevas.append(vista)
        for i, vista in enumerate(self._ranuras):
            if vista is not None:
                vista.setVisible(i in ranuras)
        self._columnas[1].setVisible(any(i >= 2 for i in ranuras))
        self.vistas = [self._ranuras[i] for i in ranuras]
        if self.vista_activa not in self.vistas:
            self.vista_activa = self.vistas[0]
        self.distribucion = nombre
        for vista in self.vistas:                  # las que vuelven a verse, al día con el modelo
            if vista in nuevas:
                continue
            with self._en(vista):
                self._actualizar_plano()
                self.redibujar()
        for vista in nuevas:
            self._preparar_vista(vista, self._ranuras.index(vista))
        self._marcar_activa()
        for vista in self.vistas:
            self._titular(vista)
        for fila in self._columnas:                # partes iguales
            visibles = [fila.widget(k) for k in range(fila.count()) if fila.widget(k).isVisible()]
            if visibles:
                fila.setSizes([1000] * fila.count())
        self._filas.setSizes([1000, 1000])
        self._llenar_planos()
        if guardar:
            from configuracion import preferencias
            ui.DISTRIBUCION_VISTAS = nombre
            try:
                preferencias.guardar()
            except OSError:
                pass
        QTimer.singleShot(0, self._ajustar_y_dibujar)

    def _preparar_vista(self, vista, ranura):
        """Una vista nueva del mosaico: dibujada, con su cubo y en su plano (la ranura 1, la planta del primer
        nivel sobre la base; la 2, la elevación del primer eje en X; la 3, la del primer eje en Y; si no hay, 3D)."""
        with self._en(vista):
            self.redibujar(reiniciar_camara=True)
        vista.crear_cubo()
        tipo = {1: "planta", 2: "elevacion", 3: "elevacion"}.get(ranura)
        planos = self._planos(tipo) if tipo else []
        if ranura == 3:                            # un eje en Y, si hay (la 2 ya mira uno en X)
            planos = [p for p in planos if p.eje == 1] or planos
        if planos:
            plano = planos[1] if tipo == "planta" and len(planos) > 1 else planos[0]
            with self._en(vista):
                antes = self.vista_activa
                self.vista_activa = vista          # _poner_plano llena la lista de la activa: un momento esta
                try:
                    self._poner_plano(plano)
                finally:
                    self.vista_activa = antes

    vista = property(lambda self: self._vista_actual().plotter)
    cubo = property(lambda self: self._vista_actual().cubo)
    animador = property(lambda self: self._vista_actual().animador)
    previsualizacion = property(lambda self: self._vista_actual().previsualizacion)
    medicion = property(lambda self: self._vista_actual().medicion)
    plano = property(lambda self: self._vista_actual().plano,
                     lambda self, valor: setattr(self._vista_actual(), "plano", valor))
    filtro = property(lambda self: self._vista_actual().filtro,
                      lambda self, valor: setattr(self._vista_actual(), "filtro", valor))
    dibujado = property(lambda self: self._vista_actual().dibujado,
                        lambda self, valor: setattr(self._vista_actual(), "dibujado", valor))
    rejilla = property(lambda self: self._vista_actual().rejilla,
                       lambda self, valor: setattr(self._vista_actual(), "rejilla", valor))
    _camara_3d = property(lambda self: self._vista_actual().camara_3d,
                          lambda self, valor: setattr(self._vista_actual(), "camara_3d", valor))
    _ultimo_plano = property(lambda self: self._vista_actual().ultimo_plano,
                             lambda self, valor: setattr(self._vista_actual(), "ultimo_plano", valor))
    _pos_presion = property(lambda self: self._vista_actual().pos_presion,
                            lambda self, valor: setattr(self._vista_actual(), "pos_presion", valor))
    _mouse = property(lambda self: self._vista_actual().mouse,
                      lambda self, valor: setattr(self._vista_actual(), "mouse", valor))

    def _accion(self, nombre_icono, texto, ayuda, activable=False, activa=False, atajo=None):
        """Botón (QAction) con ícono, tooltip y, si se pide, atajo de teclado."""
        accion = QAction(icono(nombre_icono), texto, self)
        accion.setToolTip(ayuda)
        accion.setCheckable(activable)
        accion.setChecked(activa)
        if atajo:
            accion.setShortcut(QKeySequence(atajo))
        return accion

    # ---------- Paneles (izquierda, derecha y abajo) ----------
    def _crear_paneles(self):
        self.explorador = Explorador(self)
        self.propiedades = Propiedades(self)
        self.diagrama = PanelDiagrama(self)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.explorador)
        self.addDockWidget(Qt.RightDockWidgetArea, self.propiedades)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.diagrama)
        # Las esquinas de abajo son de los paneles de los lados: el Diagrama queda solo bajo el dibujo
        self.setCorner(Qt.BottomLeftCorner, Qt.LeftDockWidgetArea)
        self.setCorner(Qt.BottomRightCorner, Qt.RightDockWidgetArea)
        for panel in (self.explorador, self.propiedades, self.diagrama):   # sin el botón de desacoplar
            panel.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable)
            poner_titulo(panel)                                            # la x sola, sin recuadro
        self.resizeDocks([self.explorador, self.propiedades], [260, 300], Qt.Horizontal)
        # Abiertos o cerrados como quedaron la última vez (Ver; preferencias, "Estado"). Lo que cambia el usuario
        # con Ver o con la x se guarda
        for clave, nombre in PANELES_GUARDADOS.items():
            panel = getattr(self, clave)
            panel.setVisible(bool(getattr(ui, nombre)))
            # toggled: con Ver y con la x (Qt lo cambia solo cuando el panel se esconde de verdad, no al minimizar)
            panel.toggleViewAction().toggled.connect(lambda marcada, n=nombre: self._recordar(n, bool(marcada)))
        self.diagrama.visibilityChanged.connect(lambda visible: visible and self._refrescar_diagrama())
        self.diagrama.corte.connect(self._dibujar_corte)          # el punto verde sobre la barra
        self.explorador.elegido.connect(self._elegido_en_explorador)
        self.explorador.vaciado.connect(lambda: self.seleccionar(None))
        self.propiedades.ver_diagrama.connect(self.ver_diagrama)
        self.propiedades.asignar_seccion.connect(self._asignar_seccion)
        self.propiedades.editar_seccion.connect(self._editar_seccion)
        self.propiedades.interaccion_a_la_vista.connect(self._ancho_propiedades)
        self.propiedades.vigas_editadas.connect(self._editar_vigas)
        self.propiedades.unir_continua.connect(self._unir_continua)
        self.propiedades.separar_continua.connect(self._separar_continua)
        self.propiedades.buscar_armado.connect(self._buscar_armado)
        self.propiedades.viga_elegida.connect(lambda eid: self.seleccionar(("barra", eid)))
        self.propiedades.fragiles_cambiado.connect(self._cambiar_fragiles)
        self.propiedades.losa_editada.connect(self._editar_losa)
        self.propiedades.pano_editado.connect(self._editar_pano)
        self.propiedades.vigueta_editada.connect(self._editar_vigueta)
        self.explorador.menu_losa.connect(self._menu_losa)
        self.explorador.franja_abierta.connect(self.abrir_sistema)
        # Materiales y secciones desde el Explorador: se muestran y se editan en Propiedades
        self.destino = Destino(self, self.propiedades.panel, self._ver_en_propiedades)
        self.propiedades.cancelar_definicion.connect(lambda: self._mostrar_propiedades(self._en_propiedades))
        self.explorador.doble_clic.connect(lambda info: self.destino.editar(*info))
        self.explorador.menu_pedido.connect(self._menu_definir)
        self._dialogos_definir = {}               # "material" y "seccion": una ventana para cada uno

    def _ancho_propiedades(self, interaccion):
        """Con la pestaña Interacción a la vista, el panel Propiedades se ensancha para que el
        diagrama se aprecie (ui.ANCHO_PANEL_INTERACCION, sin pasar del 60 % de la ventana); al volver
        a la pestaña Datos, o al dejar de tener una columna elegida, recupera el ancho que tenía."""
        if interaccion:
            self._ancho_normal = self.propiedades.width()
            ancho = max(self._ancho_normal, min(ui.ANCHO_PANEL_INTERACCION, int(0.6 * self.width())))
        elif self._ancho_normal is not None:
            ancho, self._ancho_normal = self._ancho_normal, None
        else:
            return
        self.resizeDocks([self.propiedades], [ancho], Qt.Horizontal)

    def _mostrar_propiedades(self, item):
        """Propiedades muestra lo seleccionado, salvo que la herramienta use el panel (Apoyo...).
        También pone al día el panel Diagrama, que sigue a la barra seleccionada."""
        self._en_propiedades = item
        if self.herramienta.mostrar_panel():
            self._refrescar_diagrama()
            return
        # Las pestañas (Interacción, Comprobaciones) son de item: lo elegido o, con varios, el principal
        pestanas = dict(editable=not self.bloqueado and self.sistema is None,
                        puntos=self._puntos_columna if self.modo_resultados and self.resultados else None,
                        activa=self._combinacion_a_la_vista(), losa=self._losa_de(item), diseno=self._diseno,
                        viga=(self._diseno_de_viga, self.sistema is None and not self.bloqueado),
                        columna=self._diseno_de_columna)
        if item is not None and item == self.seleccion and len(self.elegidos) > 1:
            self.propiedades.mostrar_varios(self.modelo, self.elegidos, item, **pestanas)
        else:
            caso = None if self.modo_combinaciones else self.caso_activo()
            self.propiedades.mostrar(self.modelo, item, caso=caso, rc=self._rc(), **pestanas)
        self._refrescar_diagrama()

    # ---------- Losas: lo calculado se guarda hasta que cambie el modelo ----------
    def _modelo_real(self):
        """El modelo 3D, aunque se esté viendo un sistema de vigueta."""
        return self._principal if self._principal is not None else self.modelo

    def _calculado(self, clave, funcion):
        if clave not in self._cache:
            self._cache[clave] = funcion()
        return self._cache[clave]

    def _resumenes(self):
        """{ID de losa: resumen} de las losas del modelo 3D (modelo/losas.resumen)."""
        return self._calculado("resumenes", lambda: resumenes_losas(self._modelo_real()))

    def _cargas_losas(self):
        """{ID de caso: {ID de barra: w}}: la carga de las losas sobre sus vigas (vacío si no se puede armar)."""
        def calcular():
            try:
                return ml.cargas_a_vigas(self._modelo_real())
            except ValueError:
                return {}
        return self._calculado("cargas", calcular)

    def _diseno(self, lid):
        """El DisenoLosa de la losa (Comprobaciones), calculado una vez por cambio del modelo (con el anillo de
        carga si tarda)."""
        return self._calculado(("diseno", lid), lambda: ocupado.ejecutar(
            disenar_losa, self._modelo_real(), lid, mensaje="Revisando la vigueta (Comprobaciones)…"))

    def _losa_de(self, item):
        """(modelo 3D, ID de losa) que se revisa en Comprobaciones: la del sistema a la vista, o la de la
        losa o el paño elegidos; None si no hay."""
        if self.sistema is not None:
            return self._principal, self.sistema[0]
        modelo = self.modelo
        if not item or not getattr(modelo, "losas", None):
            return None
        if item[0] == "losa" and item[1] in modelo.losas:
            return modelo, item[1]
        if item[0] == "pano":
            lid = modelo.losa_de_pano(item[1])
            return (modelo, lid) if lid is not None else None
        return None

    def _combinacion_a_la_vista(self):
        """Clave de la combinación que se ve (Σ y la lista Combinación), o None con un caso o la envolvente."""
        if not self.modo_combinaciones or self.viendo_envolvente():
            return None
        return self.combinacion_activa()

    def _puntos_columna(self, eid):
        """Puntos Pu–Mu de la columna eid para el diagrama de interacción: los dos extremos, en cada
        combinación de la norma que aplica al modelo (comb.aplicables) y en la que está a la vista, si
        no es una de esas (una propia, o una de la norma sin su carga principal), para que siempre se
        pueda ver en rojo. Las combinaciones se suman una vez y se guardan con las demás (hasta que
        cambie el análisis, SDS o ρ)."""
        combinados = self._combinados_norma()
        activa = self._combinacion_a_la_vista()
        if activa is not None and activa not in combinados:
            if activa not in self._combinados:
                self._combinados[activa] = combinar(self.modelo, self.resultados, comb.todas(self.modelo)[activa])
            combinados[activa] = self._combinados[activa]
        return demandas_columna(self.modelo, combinados, eid)

    def _combinados_norma(self):
        """{clave: ResultadoCaso} de las 13 combinaciones de resistencia (comb.aplicables): se suman una vez
        y se guardan con las demás, hasta que cambie el análisis (o SDS y ρ)."""
        combinados = {}
        for clave, co in comb.aplicables(self.modelo).items():
            if clave not in self._combinados:
                self._combinados[clave] = combinar(self.modelo, self.resultados, co)
            combinados[clave] = self._combinados[clave]
        return combinados

    def _disenos_vigas(self):
        """{ID de barra: DisenoViga} de las vigas del modelo 3D (modelo/diseno_viga.py), o {} sin análisis
        vigente: se calcula una vez (con el anillo de carga si tarda) y se guarda con las combinaciones,
        hasta que cambie el análisis o el acero de una viga (Diseño → Aplicar)."""
        if not self.resultados or self.sistema is not None:
            return {}
        if DISENO_VIGAS not in self._combinados:
            combinados = self._combinados_norma()
            self._combinados[DISENO_VIGAS] = ocupado.ejecutar(
                disenar_vigas, self.modelo, self.resultados, combinados, mensaje="Diseñando las vigas…")
        return self._combinados[DISENO_VIGAS]

    def _disenos_columnas(self):
        """{ID de barra: DisenoColumna}: los estribos de las columnas rectangulares (modelo/diseno_columna.py), o {}
        sin análisis vigente; se calcula una vez, como _disenos_vigas."""
        if not self.resultados or self.sistema is not None:
            return {}
        if DISENO_COLUMNAS not in self._combinados:
            combinados = self._combinados_norma()
            self._combinados[DISENO_COLUMNAS] = ocupado.ejecutar(
                disenar_columnas, self.modelo, self.resultados, combinados, mensaje="Revisando los estribos de las columnas…")
        return self._combinados[DISENO_COLUMNAS]

    def _diseno_de_columna(self, eid):
        """(DisenoColumna de la barra o None, qué decir si no hay): para la pestaña Diseño de una columna."""
        if self.sistema is not None:
            return None, "Los sistemas de vigueta no tienen columnas"
        if not self.resultados:
            return None, "Analiza (▶) para revisar los estribos con las 13 combinaciones de resistencia"
        try:
            d = self._disenos_columnas().get(eid)
        except (ValueError, KeyError) as e:
            return None, f"No se pudo revisar: {e}"
        if d is None:
            return None, "Solo se revisan las columnas con sección rectangular de concreto"
        return d, ""

    def _relaciones_columnas(self):
        """{ID de barra: RelacionColumna}: el D/C P–M de las columnas con diagrama de interacción, o {} sin
        análisis vigente; se calcula una vez, como _disenos_vigas."""
        if not self.resultados or self.sistema is not None:
            return {}
        if DC_COLUMNAS not in self._combinados:
            combinados = self._combinados_norma()
            self._combinados[DC_COLUMNAS] = ocupado.ejecutar(
                relaciones_columnas, self.modelo, combinados, mensaje="Revisando las columnas (P–M)…")
        return self._combinados[DC_COLUMNAS]

    def _que_dc(self):
        """"flexion" con Momento o "cortante" con Cortante a la vista, si se pintan las barras por D/C (con
        resultados del modelo 3D y la casilla prendida); si no, None."""
        if (not ui.COLOREAR_DC or not self.modo_resultados or not self.resultados or self.sistema is not None
                or self.resultado_visible not in FUERZAS_GLOBALES):
            return None
        return "flexion" if self.resultado_visible.startswith("M") else "cortante"

    def _relaciones_dc(self):
        """{ID de barra: D/C} para pintar las barras (_que_dc), o None: con Momento, las vigas por flexión y
        las columnas por P–M; con Cortante, las vigas por cortante. De la combinación de resistencia a la
        vista (una de las 13); con un caso, una de servicio, una propia, la carga muerta o una envolvente,
        el de diseño (el mayor de las 13). Se guarda con las combinaciones."""
        que = self._que_dc()
        if que is None:
            return None
        clave = self._combinacion_a_la_vista()
        if clave not in comb.aplicables(self.modelo):
            clave = None
        guardada = ("D/C", que, clave)
        if guardada not in self._combinados:
            try:
                vigas = self._disenos_vigas()
                columnas = self._relaciones_columnas() if que == "flexion" else {}
            except (ValueError, KeyError) as e:
                self.mensaje(f"No se pudo calcular el D/C: {e}")
                return None
            self._combinados[guardada] = (relaciones(vigas, columnas, que, clave, self.modelo, self._rc())
                                          if clave is not None else relaciones(vigas, columnas, que))
        return self._combinados[guardada]

    def _curvas_dc(self):
        """{ID de barra: (x, D/C)} a lo largo de cada barra, para pintarlas en degradado (diseno_viga.curvas_dc),
        o None si no se pintan (_que_dc): de la combinación de resistencia a la vista o, si no, el mayor de las
        13 en cada punto. Se calcula en otro hilo y se guarda con las combinaciones."""
        que = self._que_dc()
        if que is None:
            return None
        clave = self._combinacion_a_la_vista()
        if clave not in comb.aplicables(self.modelo):
            clave = None
        guardada = ("curvas D/C", que, clave)
        if guardada not in self._combinados:
            try:
                vigas = self._disenos_vigas()
                columnas = self._relaciones_columnas() if que == "flexion" else {}
                resultados = [self._rc()] if clave is not None else list(self._combinados_norma().values())
                self._combinados[guardada] = ocupado.ejecutar(curvas_dc, vigas, columnas, que, self.modelo, resultados,
                                                              mensaje="Calculando el D/C a lo largo de las barras…")
            except (ValueError, KeyError) as e:
                self.mensaje(f"No se pudo calcular el D/C: {e}")
                return None
        return self._combinados[guardada]

    def _titulo_dc(self):
        """Qué D/C se pinta y de dónde sale (va en el mensaje de abajo: la escala no lleva título)."""
        clave = self._combinacion_a_la_vista()
        fuente = (comb.todas(self.modelo)[clave].nombre if clave in comb.aplicables(self.modelo)
                  else "diseño: el mayor de las 13 combinaciones")
        que = "flexión: vigas y columnas (P–M)" if self._que_dc() == "flexion" else "cortante: vigas"
        return f"D/C de {que} · {fuente}"

    def _diseno_de_viga(self, eid):
        """(DisenoViga de la barra o None, qué decir si no hay): para la pestaña Diseño."""
        if not self.resultados:
            return None, "Analiza (▶) para diseñar la viga con las 13 combinaciones de resistencia"
        try:
            return self._disenos_vigas().get(eid), ""
        except (ValueError, KeyError) as e:
            return None, f"No se pudo diseñar: {e}"

    def _refrescar_diagrama(self):
        """El panel Diagrama: la barra seleccionada (o la de la carga elegida), con el caso o la
        combinación activos y el resultado prendido arriba. Si el panel está cerrado no se calcula."""
        if not hasattr(self, "diagrama") or not self.diagrama.isVisible():
            return
        elegido = self._en_3d(self.seleccion)
        eid = elegido[1] if elegido and elegido[0] == "barra" else None
        env = self._env()
        # La resistencia y el D/C: del modelo 3D con análisis, salvo en la envolvente de servicio
        revision = (self._revision_de if self.resultados and self.sistema is None
                    and not (env is not None and self.combinacion_activa() == ENVOLVENTE_SERVICIO) else None)
        if env is not None:
            self.diagrama.mostrar_envolvente(self.modelo, env, eid, self.resultado_visible, revision)
        else:
            self.diagrama.mostrar(self.modelo, self._rc(), eid, self.resultado_visible, revision)

    def _revision_de(self, eid):
        """Para el panel Diagrama: ("viga", DisenoViga, combinados) de una viga diseñada o ("columna",
        combinados) de una columna con diagrama de interacción, con combinados la función que da las 13
        combinaciones (para la envolvente); si no, None."""
        d = self._disenos_vigas().get(eid)
        if d is not None:
            return None if d.error else ("viga", d, self._combinados_norma)
        if seccion_columna(self.modelo, eid) is not None:
            return "columna", self._combinados_norma
        return None

    def _tipo_apoyo(self, tipo):
        self.herramienta_apoyo.tipo = tipo

    def _seccion_a_asignar(self, sid):
        self.herramienta_asignar.seccion = sid

    def _ver_en_propiedades(self, item):
        """Después de guardar o eliminar en Propiedades: lo que debe quedar a la vista."""
        self.seleccion = None
        self._en_propiedades = item

    def _menu_definir(self, info, posicion):
        menu = menu_definir(self, info, self.modelo, self.destino, editable=not self.bloqueado and self.sistema is None)
        if menu is not None:
            menu.exec(posicion)

    def abrir_definir(self, tipo="material"):
        """La ventana de Materiales o la de Secciones (una de cada una)."""
        dialogo = self._dialogos_definir.get(tipo)
        if dialogo is None:
            dialogo = self._dialogos_definir[tipo] = DialogoDefinir(self, tipo)
        dialogo.actualizar()
        dialogo.show()
        dialogo.raise_()
        dialogo.activateWindow()
        return dialogo

    def abrir_casos(self):
        """Definir → Casos de carga (con Aceptar, un paso de Deshacer)."""
        DialogoCasos(self).exec()

    def abrir_combinaciones(self):
        """Definir → Combinaciones de carga (con Aceptar, un paso de Deshacer)."""
        DialogoCombinaciones(self).exec()

    def abrir_ejes(self):
        """Definir → Ejes y niveles (con Aceptar, un paso de Deshacer; no borra el análisis)."""
        DialogoEjes(self).exec()

    def _elegido_en_explorador(self, item):
        tipo, ident = item
        if tipo in ("nodo", "apoyo", "barra", "carga", "losa", "pano"):
            if QApplication.keyboardModifiers() & Qt.ControlModifier:
                self.alternar(item)                # Ctrl + clic: agrega (o quita) sin perder lo elegido
            else:
                self.seleccionar(item)
        elif tipo == "matriz":
            self.seleccionar(("barra", ident))
            self.ventana_matriz.mostrar(self.modelo, ident)
        elif tipo == "derivas":
            self.ventana_derivas.mostrar(self.modelo, self.resultados)
        elif tipo in ("seccion", "material"):
            self.seleccionar(None)
            self._marcar_uso(item)
            self._mostrar_propiedades(item)

    def _marcar_uso(self, item):
        """Las barras que usan la sección o el material elegidos se pintan en gris oscuro, como lo
        seleccionado. Se quitan al seleccionar otra cosa o al cambiar el modelo."""
        tipo, ident = item
        if tipo == "seccion" and ident in self.modelo.secciones:
            barras = cc.uso_seccion(self.modelo, ident)
        elif tipo == "material" and ident in self.modelo.materiales:
            barras = cc.uso_material(self.modelo, ident)[0]
        else:
            barras = []
        self.marcados = [("barra", eid) for eid in barras]
        self.pintar()

    def ver_diagrama(self, sid, modo):
        """Abre la ventana del diagrama de interacción (2D o 3D) de la sección sid."""
        sec = self.modelo.secciones.get(sid)
        if sec is None or sec.concreto is None:
            return None
        try:
            ventana = VentanaDiagrama(sec, modo, self)
        except ValueError as e:
            QMessageBox.warning(self, "Diagrama de interacción", f"No se pudo calcular:\n\n{e}")
            return None
        ventana.setAttribute(Qt.WA_DeleteOnClose)
        self.diagramas.append(ventana)
        ventana.destroyed.connect(lambda *_, v=ventana: self.diagramas.remove(v) if v in self.diagramas else None)
        ventana.show()
        return ventana

    # ---------- Menús y barra de arriba ----------
    def _crear_menus(self):
        menu = self.menuBar().addMenu("Archivo")

        def agregar(texto, atajo, funcion):
            accion = menu.addAction(texto)
            accion.setShortcut(QKeySequence(atajo))
            accion.triggered.connect(lambda *_, f=funcion: f())
            return accion

        agregar("Nuevo", "Ctrl+N", self.nuevo)
        agregar("Abrir…", "Ctrl+O", self.abrir)
        self.menu_recientes = menu.addMenu("Abrir reciente")       # se llena al desplegarlo
        self.menu_recientes.setToolTipsVisible(True)
        self.menu_recientes.aboutToShow.connect(self._llenar_recientes)
        self.menu_recientes.setEnabled(False)                      # hasta que haya pantalla de inicio
        menu.addSeparator()
        agregar("Guardar", "Ctrl+S", self.guardar)
        agregar("Guardar como…", "Ctrl+Shift+S", self.guardar_como)
        menu.addSeparator()
        self.accion_cerrar = agregar("Cerrar", "Ctrl+W", self.cerrar_modelo)
        self.accion_cerrar.setToolTip("Cierra el modelo y vuelve a la pantalla de inicio")
        self.accion_cerrar.setEnabled(False)

        editar = self.menuBar().addMenu("Editar")
        self.accion_deshacer = self._accion("deshacer", "Deshacer", "Deshacer (Ctrl+Z)", atajo="Ctrl+Z")
        self.accion_rehacer = self._accion("rehacer", "Rehacer", "Rehacer (Ctrl+Y)", atajo="Ctrl+Y")
        self.accion_eliminar = QAction("Eliminar", self)
        self.accion_eliminar.setShortcut(QKeySequence(Qt.Key_Delete))
        self.accion_deshacer.triggered.connect(self.deshacer)
        self.accion_rehacer.triggered.connect(self.rehacer)
        self.accion_eliminar.triggered.connect(self.eliminar)
        for accion in (self.accion_deshacer, self.accion_rehacer):
            editar.addAction(accion)
        self.addAction(self.accion_eliminar)      # no está en el menú, pero Supr sigue borrando
        # Edición sobre lo elegido (como ETABS: Edit → Move, Replicate, Extrude, Divide, Join)
        editar.addSeparator()
        editar.setToolTipsVisible(True)
        self.acciones_edicion = []
        for texto, funcion, ayuda in (
                ("Mover…", self.editar_mover, "Mueve lo elegido Δx, Δy, Δz; lo demás queda unido (se estira)"),
                ("Replicar…", self.editar_replicar, "Copias de lo elegido a una distancia, o a otros niveles"),
                ("Extruir nodos a barras…", self.editar_extruir, "De cada nodo elegido sale una barra (o una cadena)"),
                ("Dividir barras…", self.editar_dividir, "En partes, a una distancia, en sus nodos, en sus cruces "
                                                         "o en los ejes y niveles"),
                ("Unir barras", self.editar_unir, "Las barras elegidas en línea, consecutivas e iguales, en una"),
                ("Dividir paños", self.editar_dividir_panos, "Un paño por claro (sus vigas partidas en los mismos "
                                                             "puntos)"),
                ("Unir paños", self.editar_unir_panos, "Paños vecinos de la misma losa y con las mismas cargas, "
                                                       "en uno")):
            accion = editar.addAction(texto)
            accion.setToolTip(ayuda)
            accion.triggered.connect(lambda *_, f=funcion: f())
            self.acciones_edicion.append(accion)

        ver = MenuPersistente("Ver", self)                  # no se cierra al prender o apagar un panel
        self.menu_ver = ver
        self.menuBar().addMenu(ver)
        ver.addAction(self.explorador.toggleViewAction())
        ver.addAction(self.propiedades.toggleViewAction())
        ver.addAction(self.diagrama.toggleViewAction())

        definir = self.menuBar().addMenu("Definir")         # etapas 1 y 3 de la hoja de ruta
        definir.setToolTipsVisible(True)
        # Ejes y niveles: del modelo, como en ETABS (Edit → Edit Stories and Grid Systems)
        self.accion_ejes = QAction("Ejes y niveles…", self)
        self.accion_ejes.setToolTip("Ejes en X (A, B, C…), ejes en Y (1, 2, 3…) y niveles (Base, Nivel 1…) del "
                                    "modelo: se dibujan, guían el snap y dan las vistas en planta y en elevación")
        self.accion_ejes.triggered.connect(lambda *_: self.abrir_ejes())
        definir.addAction(self.accion_ejes)
        definir.addSeparator()
        self.accion_material = self._accion("material", "Materiales…", "Materiales de concreto: crear, editar y eliminar")
        self.accion_seccion = self._accion("seccion", "Secciones…", "Secciones de concreto: crear, editar y eliminar")
        self.accion_material.triggered.connect(lambda *_: self.abrir_definir("material"))
        self.accion_seccion.triggered.connect(lambda *_: self.abrir_definir("seccion"))
        self.accion_casos = QAction("Casos de carga…", self)
        self.accion_casos.setToolTip("Casos de carga: peso propio, carga muerta adicional y los que agregues "
                                     "(viva, muerta, viento o sismo)")
        self.accion_casos.triggered.connect(lambda *_: self.abrir_casos())
        self.accion_combinaciones = QAction("Combinaciones de carga…", self)
        self.accion_combinaciones.setToolTip("Combinaciones: las predeterminadas (ASCE 7-05), SDS y ρ, y las "
                                             "tuyas. Solo para ver resultados")
        self.accion_combinaciones.triggered.connect(lambda *_: self.abrir_combinaciones())
        for accion in (self.accion_material, self.accion_seccion):
            definir.addAction(accion)
        definir.addSeparator()
        for accion in (self.accion_casos, self.accion_combinaciones):
            definir.addAction(accion)

        self.accion_configuracion = self.menuBar().addAction("Configuración")
        self.accion_configuracion.triggered.connect(self.abrir_configuracion)

    def _crear_barra_definir(self):
        self.barra_definir = QToolBar("Barra de arriba", self)
        self.barra_definir.setObjectName("definir")
        self.barra_definir.setMovable(False)
        self.barra_definir.setFloatable(False)
        self.barra_definir.setIconSize(QSize(ui.TAMANO_ICONO, ui.TAMANO_ICONO))
        self.barra_definir.addAction(self.accion_deshacer)
        self.barra_definir.addAction(self.accion_rehacer)
        self.barra_definir.addSeparator()
        # Sistema: el modelo 3D o un sistema de vigueta de una losa (la vigueta continua de una franja)
        self.etiqueta_sistema = QLabel(" Sistema ")
        self.barra_definir.addWidget(self.etiqueta_sistema)
        self.selector_sistema = Lista()
        self.selector_sistema.setToolTip(
            "Qué se ve y se analiza: el modelo 3D, o un sistema de vigueta de una losa (la vigueta continua de "
            "una franja, con apoyos simples en las vigas y sus casos de viva). Los sistemas los arman solas las "
            "losas; no se editan: se ven y se analizan")
        self.selector_sistema.currentIndexChanged.connect(self._cambio_sistema)
        self.barra_definir.addWidget(self.selector_sistema)
        self.barra_definir.addSeparator()
        # Caso y Combinación en una sola lista (decisión del usuario, noviembre de 2026): sin Σ se ve la de
        # casos; con Σ (solo con resultados) la de combinaciones, en el mismo lugar. La que no se usa se
        # esconde. En un sistema de vigueta con Σ se ven las dos: la de casos elige el caso de viva
        self.etiqueta_caso = QLabel(" Caso ")
        self.selector_caso = Lista()               # abre hacia abajo; el caso vigente, sombreado
        self.selector_caso.setToolTip("Caso de carga. Editando: las cargas nuevas van a este caso y se ven las "
                                      "suyas. Con resultados: se ven los de este caso")
        self.selector_caso.currentIndexChanged.connect(self._cambio_caso)
        self.etiqueta_combinacion = QLabel(" Combinación ")
        self.selector_combinacion = ListaDosColumnas(("Diseño", "Servicio"))
        self.selector_combinacion.setToolTip("Combinación cuyos resultados se muestran (con Σ marcado): a la "
                                             "izquierda las de diseño (resistencia), a la derecha las de servicio")
        self.selector_combinacion.currentIndexChanged.connect(self._cambio_combinacion)
        self._acciones_caso = [self.barra_definir.addWidget(w) for w in (self.etiqueta_caso, self.selector_caso)]
        self._acciones_combinacion = [self.barra_definir.addWidget(w)
                                      for w in (self.etiqueta_combinacion, self.selector_combinacion)]
        self.accion_ver_combinaciones = self._accion(
            "combinaciones", "Combinaciones",
            "Σ: la lista pasa a las combinaciones, para ver sus resultados en vez de los de un caso (con resultados "
            "a la vista). Se definen en Definir → Combinaciones de carga", activable=True)
        self.accion_ver_combinaciones.triggered.connect(self._cambio_fuente)
        self.barra_definir.addAction(self.accion_ver_combinaciones)
        self.barra_definir.addSeparator()
        self.accion_analizar = self._accion("analizar", "Analizar",
                                            "Analizar (▶): resuelve todos los casos, bloquea el modelo (candado) y "
                                            "pasa a ver los resultados. Otro clic aquí vuelve a mostrar el modelo, "
                                            "que sigue bloqueado", activable=True)
        self.accion_analizar.triggered.connect(self._alternar_resultados)
        self.barra_definir.addAction(self.accion_analizar)
        # El candado (como ETABS): cerrado mientras hay un análisis vigente; un clic lo desbloquea (pregunta,
        # porque borra los resultados). Abierto y en gris mientras se edita
        self.accion_candado = self._accion("candado_abierto", "Candado", "")
        self.accion_candado.triggered.connect(lambda *_: self.desbloquear())
        self.barra_definir.addAction(self.accion_candado)
        self.barra_definir.addSeparator()
        # Resultados: uno a la vez (otro clic sobre el activo lo apaga). Los desplazamientos van en
        # ejes globales y las cortantes y los momentos, por plano global (decisión del usuario, 2026-12-06);
        # N y T no dependen de los ejes
        self.botones_resultado = {}
        for clave, icono_, texto, opciones in (
                ("deformada", "deformada", "Deformada",
                 (("deformada", "Total: la deformada completa"),
                  ("Dx", "Δx: solo el desplazamiento en X global"),
                  ("Dy", "Δy: solo el desplazamiento en Y global"),
                  ("Dz", "Δz: solo el desplazamiento en Z global"))),
                ("N", "axial", "Axial (N): a lo largo de la barra; tracción +", None),
                ("V", "cortante", "Cortante", (("V_YZ", "V en el plano Y–Z"), ("V_XZ", "V en el plano X–Z"),
                                                ("V_XY", "V en el plano X–Y"))),
                ("M", "momento", "Momento", (("M_YZ", "M en el plano Y–Z (alrededor de X)"),
                                              ("M_XZ", "M en el plano X–Z (alrededor de Y)"),
                                              ("M_XY", "M en el plano X–Y (alrededor de Z)"))),
                ("T", "torsion", "Torsión (T): alrededor del eje de la barra", None)):
            boton = QToolButton()
            boton.setIcon(icono(icono_))
            boton.setIconSize(QSize(ui.TAMANO_ICONO, ui.TAMANO_ICONO))
            boton.setCheckable(True)
            boton.setEnabled(False)
            if opciones:
                boton.setToolTip(f"{texto}: elige " + ("qué ver" if clave == "deformada" else "el plano global"))
                boton.setPopupMode(QToolButton.InstantPopup)
                menu = QMenu(boton)
                for componente, descripcion in opciones:
                    accion = menu.addAction(descripcion)
                    accion.triggered.connect(lambda *_, c=componente: self.ver_resultado(c))
                if clave == "deformada":
                    self._opciones_escala(menu)
                boton.setMenu(menu)
            else:
                boton.setToolTip(texto)
                boton.clicked.connect(lambda *_, c=clave: self.ver_resultado(c))
            self.barra_definir.addWidget(boton)
            self.botones_resultado[clave] = boton
        # A la derecha, cómo se mira (decisión del usuario): las vistas y Medir, que no cambian el modelo y
        # sirven en todos los estados
        espacio = QWidget()
        espacio.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.barra_definir.addWidget(espacio)
        # Vistas: 3D, Planta (un nivel) y Elevación (un eje), con la lista del nivel o del eje y ▲ ▼
        grupo_vistas = QActionGroup(self)
        self.acciones_vista = {}
        # Sus tooltips dicen solo el nombre (pedido del usuario, 2026-12-10)
        for tipo, nombre_icono, texto in (("3d", "vista_3d", "3D"), ("planta", "planta", "Planta"),
                                          ("elevacion", "elevacion", "Elevación")):
            accion = self._accion(nombre_icono, texto, texto, activable=True, activa=tipo == "3d")
            accion.triggered.connect(lambda *_, t=tipo: self.cambiar_vista(t))
            grupo_vistas.addAction(accion)
            self.barra_definir.addAction(accion)
            self.acciones_vista[tipo] = accion
        self.selector_plano = Lista()
        self.selector_plano.currentIndexChanged.connect(self._cambio_plano)
        self._accion_selector_plano = self.barra_definir.addWidget(self.selector_plano)
        self.accion_subir = self._accion("subir", "Siguiente", "Siguiente")
        self.accion_bajar = self._accion("bajar", "Anterior", "Anterior")
        self.accion_subir.triggered.connect(lambda *_: self._mover_plano(1))
        self.accion_bajar.triggered.connect(lambda *_: self._mover_plano(-1))
        for accion in (self.accion_subir, self.accion_bajar):
            self.barra_definir.addAction(accion)
        self.barra_definir.addSeparator()
        self.accion_medir = self._accion("medir", "Medir", "Medir", activable=True)
        self.accion_medir.toggled.connect(self._cambio_medir)
        self.barra_definir.addAction(self.accion_medir)
        self.addToolBar(Qt.TopToolBarArea, self.barra_definir)
        self._llenar_sistemas()
        self._llenar_casos()
        self._llenar_combinaciones()
        self._llenar_planos()

    def _opciones_escala(self, menu):
        """La escala de la deformada, al final del menú Deformada ▾ (es donde se usa): automática (el
        desplazamiento mayor mide una fracción del modelo), el tamaño real (×1) u otra escala fija. Es
        lo mismo que Configuración → Vista, y se guarda en las preferencias."""
        menu.addSeparator()
        self.accion_escala_automatica = menu.addAction("Escala automática")
        self.accion_escala_automatica.setCheckable(True)
        self.accion_escala_automatica.setChecked(ui.DEFORMADA_AUTOMATICA)
        self.accion_escala_automatica.setToolTip("El desplazamiento mayor mide una fracción fija del modelo")
        self.accion_escala_automatica.triggered.connect(lambda marcada: self._poner_escala(bool(marcada), None))
        menu.addAction("Tamaño real (×1)").triggered.connect(lambda *_: self._poner_escala(False, 1.0))
        menu.addAction("Otra escala fija…").triggered.connect(self._pedir_escala)
        menu.setToolTipsVisible(True)
        menu.aboutToShow.connect(lambda: self.accion_escala_automatica.setChecked(ui.DEFORMADA_AUTOMATICA))

    def _pedir_escala(self, *_):
        from PySide6.QtWidgets import QInputDialog
        factor, ok = QInputDialog.getDouble(self, "Escala de la deformada",
                                            "Factor que multiplica los desplazamientos reales (1 = tamaño real):",
                                            ui.FACTOR_DEFORMADA, 0.01, 1e7, 2)
        if ok:
            self._poner_escala(False, factor)

    def _poner_escala(self, automatica, factor):
        """Cambia la escala de la deformada (automática o un factor fijo), la guarda en las
        preferencias y redibuja. factor None: no cambia el factor fijo."""
        from configuracion import preferencias
        ui.DEFORMADA_AUTOMATICA = automatica
        if factor is not None:
            ui.FACTOR_DEFORMADA = float(factor)
        try:
            preferencias.guardar()
        except OSError as e:
            self.mensaje(f"No se pudieron guardar las preferencias: {e}")
        if self.resultado_visible not in DEFORMADAS and self.modo_resultados and not self.viendo_envolvente():
            self.ver_resultado("deformada")
            return
        self.redibujar()
        self._aviso_deformada()

    # ---------- Vistas: 3D, planta y elevación (barra de arriba, a la derecha) ----------
    def _planos(self, tipo):
        """Los planos de ese tipo del modelo a la vista: sus niveles (planta) o sus ejes (elevación). Ninguno
        en 3D o en un sistema de vigueta (no tiene ejes: ahí solo hay vista 3D)."""
        if tipo == "3d" or self.sistema is not None:
            return []
        return planos_de(self.modelo, tipo)

    def _texto_plano(self, plano):
        """"Nivel 1 | z = 3.000 m" o "B | x = 7.600 m" (pedido del usuario), en las unidades vigentes."""
        return f"{plano.nombre} | {'xyz'[plano.eje]} = {formato.cantidad(plano.valor, 'longitud')}"

    def _vecino(self, paso):
        """El plano de al lado en la lista (planos.vecino): el nivel de arriba o de abajo; en elevación, el eje
        siguiente o el anterior, también de una dirección a la otra. None si no hay."""
        return vecino(self._planos(self.plano.tipo), self.plano, paso)

    def _llenar_planos(self):
        """La lista de la vista (los niveles en planta, los ejes en elevación) y los botones: en 3D la lista y
        ▲ ▼ se esconden; Planta y Elevación quedan en gris si no hay niveles o ejes (y en un sistema). Son los
        de la vista activa."""
        with self._en(self.vista_activa):
            self._llenar_planos_activa()

    def _llenar_planos_activa(self):
        lista = self.selector_plano
        planos = self._planos(self.plano.tipo)
        lista.blockSignals(True)
        lista.clear()
        for i, p in enumerate(planos):
            lista.addItem(self._texto_plano(p), i)
        lista.setCurrentIndex(next((i for i, p in enumerate(planos) if p == self.plano), 0))
        lista.blockSignals(False)
        dos_d = not self.plano.es_3d
        for accion in (self._accion_selector_plano, self.accion_subir, self.accion_bajar):
            accion.setVisible(dos_d)
        if hasattr(self, "selector_niveles"):
            self.selector_niveles.setEnabled(self.plano.tipo == "planta")
        self.accion_subir.setEnabled(dos_d and self._vecino(1) is not None)
        self.accion_bajar.setEnabled(dos_d and self._vecino(-1) is not None)
        for tipo, accion in self.acciones_vista.items():
            accion.setEnabled(tipo == "3d" or bool(self._planos(tipo)))
            accion.setChecked(tipo == self.plano.tipo)

    def _cambio_plano(self, *_):
        i = self.selector_plano.currentData()
        planos = self._planos(self.plano.tipo)
        if i is not None and 0 <= i < len(planos):
            self._poner_plano(planos[i])

    def _mover_plano(self, paso):
        """▲ ▼: el nivel de arriba o de abajo (o el eje siguiente o el anterior)."""
        vecino = self._vecino(paso)
        if vecino is not None:
            self._poner_plano(vecino)

    def cambiar_vista(self, tipo):
        """3D, Planta o Elevación (los tres botones). En planta y en elevación vuelve el último plano que se vio
        de ese tipo; la primera vez, en planta, el primer nivel sobre la Base y, en elevación, el primer eje."""
        if tipo == self.plano.tipo:
            self._llenar_planos()
            return
        if tipo == "3d":
            self._poner_plano(TRES_D)
            return
        planos = self._planos(tipo)
        if not planos:
            self.mensaje("No hay niveles ni ejes: defínelos en Definir → Ejes y niveles")
            self._llenar_planos()
            return
        recordado = self._ultimo_plano.get(tipo)
        elegido = next((p for p in planos if (p.eje, p.valor) == recordado), None)
        if elegido is None:
            elegido = planos[1] if tipo == "planta" and len(planos) > 1 else planos[0]
        self._poner_plano(elegido)

    def _estilo_de_vista(self, tres_d):
        """La cámara y el mouse de la vista: en 3D, con perspectiva y el arrastre gira (el cubo, a la vista); en
        planta y en elevación, paralela y sin girar (decisión del usuario): arrastrar con el botón izquierdo o
        el del medio desplaza y la rueda acerca. El cubo se esconde."""
        self._vista_actual().poner_estilo(tres_d)

    def _poner_plano(self, plano):
        """Pasa a ver ese plano (o la vista 3D): la cámara, el cubo, lo que se dibuja y lo que se puede elegir.
        Al volver a 3D, la cámara queda como se dejó. Entre niveles (o entre ejes de una dirección) se
        conservan el desplazamiento y el zoom; al cambiar de tipo de vista, se encuadra."""
        antes = self.plano
        if antes.es_3d and not plano.es_3d:
            self._camara_3d = leer_camara(self.vista.renderer.GetActiveCamera())
        if not plano.es_3d:
            self._ultimo_plano[plano.tipo] = (plano.eje, plano.valor)
        self.plano = plano
        self.herramienta.cancelar()                  # un punto ya puesto era de otro plano
        self.animador.detener()
        if antes.es_3d != plano.es_3d:
            self._estilo_de_vista(plano.es_3d)
        self._llenar_planos()
        self.redibujar()
        if plano.es_3d:
            if self._camara_3d is not None and not antes.es_3d:
                poner_camara(self.vista.renderer.GetActiveCamera(), *self._camara_3d)
                self.vista.renderer.ResetCameraClippingRange()
            self.vista.render()
        else:
            self._camara_plano(encuadrar=antes.tipo != plano.tipo or antes.eje != plano.eje)
        self.actualizar_indicacion()
        self._actualizar_puntero()
        self._titular(self._vista_actual())
        if plano.es_3d:
            self.mensaje("Vista 3D")
        else:
            self.mensaje(f"{'Planta' if plano.tipo == 'planta' else 'Elevación'}: {plano.titulo} "
                         f"({'xyz'[plano.eje]} = {formato.cantidad(plano.valor, 'longitud')})")

    def _camara_plano(self, encuadrar=True):
        """La cámara de la planta o la elevación: paralela, de frente al plano (planos.direccion_camara). Con
        encuadrar se ajusta a lo que se ve; si no, conserva el desplazamiento y el zoom y solo se mueve al
        plano nuevo (de un nivel a otro, o de un eje al siguiente)."""
        desde, arriba = direccion_camara(self.plano)
        camara = self.vista.renderer.GetActiveCamera()
        foco = np.array(camara.GetFocalPoint(), dtype=float)
        foco[self.plano.eje] = self.plano.valor
        distancia = max(camara.GetDistance(), 1.0)
        camara.SetFocalPoint(*foco)
        camara.SetPosition(*(foco + desde * distancia))
        camara.SetViewUp(*arriba)
        if encuadrar:
            self.vista.reset_camera(render=False)
        self.vista.renderer.ResetCameraClippingRange()
        self.vista.render()

    @_por_vista
    def _actualizar_plano(self):
        """El modelo cambió (otro modelo, Deshacer, otros ejes): el plano que se ve, puesto al día. Si su nivel
        o su eje ya no existe, el primero de su tipo; si no hay, la vista 3D."""
        if self.plano.es_3d:
            self._llenar_planos()
            return
        planos = self._planos(self.plano.tipo)
        igual = next((p for p in planos if p.eje == self.plano.eje and abs(p.valor - self.plano.valor) < 1e-9),
                     None)
        nuevo = igual or (planos[0] if planos else TRES_D)
        if nuevo.es_3d:
            self.plano = TRES_D
            self._estilo_de_vista(True)
            if self._camara_3d is not None:
                poner_camara(self.vista.renderer.GetActiveCamera(), *self._camara_3d)
        else:
            self.plano = nuevo
        self._titular(self._vista_actual())
        self._llenar_planos()

    # ---------- Casos, combinaciones, análisis y los tres estados ----------
    @property
    def modo_combinaciones(self):
        """True si lo que se ve son los resultados de una combinación (estado 3)."""
        return self.modo_resultados and self.ver_combinaciones

    @property
    def bloqueado(self):
        """True si el modelo 3D tiene un análisis vigente: no se edita hasta desbloquearlo con el candado,
        que borra los resultados (como ETABS; decisión del usuario, 2026-12-06). ▶ sin marcar muestra el
        modelo, pero sigue bloqueado. Con un sistema de vigueta a la vista, el del modelo 3D que espera."""
        if self.sistema is not None:
            return self._resultados_principal is not None
        return self.resultados is not None

    def _llenar_casos(self):
        """La lista Caso, con el modelo vigente. Si lo elegido ya no existe, queda el caso inicial
        (Carga muerta adicional), que es donde van las cargas. En un sistema de vigueta: el peso propio,
        la muerta adicional y sus casos de viva (no las vivas por claro, que son internas)."""
        actual = self.selector_caso.currentData()
        self.selector_caso.blockSignals(True)
        self.selector_caso.clear()
        # Los fijos primero (Peso propio, Carga muerta adicional y Carga viva), y luego los del usuario
        orden = sorted(self.modelo.casos, key=lambda c: not self.modelo.es_fijo(c))
        for cid in orden:
            caso = self.modelo.casos[cid]
            if self._sv is not None and self._sv.es_caso_interno(cid):
                continue
            self.selector_caso.addItem(f"{caso.nombre} ({caso.tipo})", cid)
        i = self.selector_caso.findData(actual)
        if i < 0:
            i = self.selector_caso.findData(self.modelo.caso_inicial())
        self.selector_caso.setCurrentIndex(max(i, 0))
        self.selector_caso.blockSignals(False)

    def _llenar_sistemas(self):
        """La lista Sistema: el modelo 3D y, por cada losa, sus franjas (los sistemas de vigueta)."""
        lista = self.selector_sistema
        lista.blockSignals(True)
        lista.clear()
        lista.addItem("Modelo 3D", None)
        principal = self._modelo_real()
        for lid, r in self._resumenes().items():
            for f in r.get("franjas", []):
                lista.addItem(f"{principal.losas[lid].nombre} · {f.nombre}", (lid, f.letra))
                lista.setItemData(lista.count() - 1, "Claros " + ", ".join(f"{c:.2f}" for c in f.claros) + " m",
                                  Qt.ToolTipRole)
        # findData de Qt no compara bien las tuplas de Python: se busca a mano
        datos = [lista.itemData(k) for k in range(lista.count())]
        i = next((k for k, d in enumerate(datos) if d is not None and tuple(d) == self.sistema), 0)
        lista.setCurrentIndex(i)
        lista.blockSignals(False)
        lista.setEnabled(lista.count() > 1)
        self.etiqueta_sistema.setEnabled(lista.count() > 1)

    def _cambio_sistema(self, *_):
        clave = self.selector_sistema.currentData()
        clave = tuple(clave) if clave is not None else None
        if clave == self.sistema:
            return
        if clave is None:
            self.salir_de_sistema()
        else:
            self.abrir_sistema(clave)

    def abrir_sistema(self, clave):
        """Muestra el sistema de vigueta (ID de losa, letra de la franja): su modelo generado, con un caso
        por cada caso de viva. Se ve y se analiza; no se edita (la vigueta se cambia en Comprobaciones)."""
        clave = tuple(clave)
        principal = self._modelo_real()

        def armar():
            losa = principal.losas[clave[0]]
            geos = ml.geometrias(principal, losa)
            franja = next(f for f in ml.franjas(principal, losa, geos) if f.letra == clave[1])
            return losa, franja, ml.sistema(principal, clave[0], franja, geos, con_patrones=True)

        try:
            losa, franja, sv = ocupado.ejecutar(armar, mensaje="Armando el sistema de vigueta…")
        except (KeyError, StopIteration, ValueError) as e:
            self.mensaje(f"No se puede abrir ese sistema: {e}")
            self._llenar_sistemas()
            return
        if self.modo_resultados:
            self.salir_de_resultados()
        self.herramienta.cancelar()
        self.usar_herramienta(self._por_nombre["seleccionar"][1])
        if not self.plano.es_3d:                        # un sistema no tiene ejes: solo vista 3D
            self.plano = TRES_D
            self._estilo_de_vista(True)
        if self._principal is None:                     # se entra desde el modelo 3D: se guardan sus resultados
            self._principal, self._resultados_principal = self.modelo, self.resultados
        self.modelo, self._sv, self.sistema = sv.modelo, sv, clave
        self.resultados, self._combinados = None, {}
        self.seleccion = self.resaltado = self._en_propiedades = None
        self.marcados = []
        self._llenar_sistemas()
        self._llenar_casos()
        self._llenar_combinaciones()
        self._actualizar_modo()
        self._actualizar_deshacer()
        self._llenar_planos()
        self.redibujar(reiniciar_camara=True)
        self._refrescar_paneles()
        self.mensaje(f"{losa.nombre} · {franja.nombre}: la vigueta con apoyos simples en las vigas. ▶ la analiza; "
                     "la lista Caso tiene sus casos de viva. Comprobaciones, a la derecha")

    def salir_de_sistema(self, redibujar=True):
        """Vuelve al modelo 3D (con sus resultados, si seguían vigentes)."""
        if self.sistema is None:
            return
        if self.modo_resultados:
            self.salir_de_resultados()
        self.modelo, self.resultados = self._principal, self._resultados_principal
        self._principal = self._resultados_principal = self._sv = self.sistema = None
        self._combinados = {}
        self.seleccion = self.resaltado = self._en_propiedades = None
        if redibujar:
            self._llenar_sistemas()
            self._llenar_casos()
            self._llenar_combinaciones()
            self._actualizar_modo()
            self._actualizar_deshacer()
            self._llenar_planos()
            self.redibujar(reiniciar_camara=True)
            self._refrescar_paneles()
            self.mensaje("Modelo 3D")

    def _patron_activo(self):
        """En un sistema: el índice del caso de viva elegido en la lista Caso (si se eligió uno de D, el
        primero: todos los claros cargados)."""
        caso = self.caso_activo()
        for i, cid in self._sv.casos_patron.items():
            if cid == caso:
                return i
        return 0

    def _llenar_combinaciones(self):
        """La lista Combinación, en dos columnas. Diseño: la carga muerta, las 13 de resistencia (con el
        SDS y el ρ del modelo), las propias y la envolvente de diseño. Servicio: las 4 de servicio y su
        envolvente, de donde sale Ma (el momento de servicio de las deflexiones)."""
        lista = self.selector_combinacion
        actual = lista.currentData()
        lista.blockSignals(True)
        lista.clear()
        for clave, co in comb.todas(self.modelo).items():
            columna = SERVICIO if comb.es_servicio(clave) else DISENO
            lista.agregar(co.nombre, clave, columna, comb.referencia(clave) if comb.es_predeterminada(clave) else None)
        # Las envolventes, al final de cada columna: máximos y mínimos (solo fuerzas internas)
        lista.agregar("Envolvente de diseño", ENVOLVENTE, DISENO,
                      "Máximo y mínimo de cada fuerza entre las 13 combinaciones de resistencia de ASCE 7-05 (sin "
                      "las de servicio, las propias ni la carga muerta). Solo fuerzas internas: sin deformada ni "
                      "reacciones")
        lista.agregar("Envolvente de servicio", ENVOLVENTE_SERVICIO, SERVICIO,
                      "Máximo y mínimo de cada fuerza entre las 4 combinaciones de servicio (sin mayorar). De aquí "
                      "sale Ma, el momento de servicio de las deflexiones (ACI 318-19 Tabla 24.2.3.5). Solo fuerzas "
                      "internas: sin deformada ni reacciones")
        i = lista.findData(actual)
        lista.setCurrentIndex(max(i, 0))
        lista.blockSignals(False)

    def caso_activo(self):
        caso = self.selector_caso.currentData()
        return caso if caso in self.modelo.casos else self.modelo.caso_inicial()

    def combinacion_activa(self):
        """Clave de la combinación elegida ("D", "C1", "C3a"… o el ID de una propia), o None."""
        clave = self.selector_combinacion.currentData()
        return clave if clave in ENVOLVENTES or clave in comb.todas(self.modelo) else None

    def viendo_envolvente(self):
        """True si lo que se ve son los resultados de una envolvente (de diseño o de servicio)."""
        return self.modo_combinaciones and self.combinacion_activa() in ENVOLVENTES

    def _cambio_caso(self, *_):
        self.redibujar()
        self._refrescar_paneles()
        caso = self.modelo.casos.get(self.caso_activo())
        if not self.modo_resultados and self.sistema is None and caso is not None and caso.viva_losas:
            self.mensaje("Carga viva: la viva de las losas llega sola (todos los paños cargados; se escribe en "
                         "cada paño). Aquí también van las vivas que pongas a mano")
        elif not self.modo_resultados and self.sistema is None and self.modelo.es_automatico(self.caso_activo()):
            self.mensaje("Peso propio: automático (A·γ de cada barra y el de las losas). Las cargas a mano van en "
                         "otro caso")
        else:
            self._aviso_deformada()

    def _cambio_combinacion(self, *_):
        if self.modo_combinaciones:
            self._ajustar_a_envolvente()
            self._actualizar_modo()
            self._cambio_caso()

    def _ajustar_a_envolvente(self):
        """La envolvente no tiene deformada: si estaba a la vista (o nada), se pasa al momento del plano de
        los pórticos (_plano_principal)."""
        if self.viendo_envolvente() and (self.resultado_visible is None or self.resultado_visible in DEFORMADAS):
            self.resultado_visible = self._ultimo_resultado = "M_" + self._plano_principal()

    def _plano_principal(self):
        """El plano global de la mayoría de las vigas: "YZ" si hay más vigas en Y (pórticos de los ejes en X)
        y "XZ" si hay más en X."""
        en_x = en_y = 0
        for eid in self.modelo.elementos:
            if not self.modelo.es_columna(eid):
                e1 = geometria(self.modelo, eid)[0][0]
                en_x += abs(e1[0]) > abs(e1[1])
                en_y += abs(e1[1]) >= abs(e1[0])
        return "XZ" if en_x > en_y else "YZ"

    def _cambio_fuente(self, marcado):
        """Σ: se ven los resultados de una combinación (marcado) o los de un caso."""
        self.ver_combinaciones = bool(marcado)
        self._ajustar_a_envolvente()
        self._actualizar_modo()
        self.redibujar()
        self._refrescar_paneles()
        self._aviso_deformada("Resultados de la combinación. " if self.modo_combinaciones
                              else "Resultados del caso. ")

    def _actualizar_modo(self):
        """Aplica el estado vigente (ver la tabla del principio): habilita lo que se usa en él y deja
        en gris lo demás."""
        resultados, combos = self.modo_resultados, self.modo_combinaciones
        en_sistema = self.sistema is not None
        self.accion_analizar.setChecked(resultados)
        self.accion_ver_combinaciones.setEnabled(resultados)
        self.accion_ver_combinaciones.setChecked(combos)
        # Una sola lista: Caso sin Σ, Combinación con Σ (la otra se esconde). En un sistema de vigueta, con Σ
        # se ven las dos: la de casos elige el caso de viva de la combinación
        for accion in self._acciones_caso:
            accion.setVisible(not combos or en_sistema)
        for accion in self._acciones_combinacion:
            accion.setVisible(combos)
        self.etiqueta_caso.setText(" Caso de viva " if combos and en_sistema else " Caso ")
        self._actualizar_resultados()
        for widget in (self.accion_cargas, self.boton_cargas):
            widget.setEnabled(not resultados)                # las cargas se ven al editar
        self.accion_reacciones.setEnabled(resultados and not self.viendo_envolvente())   # sin envolvente
        self.boton_resultados.setEnabled(resultados)          # Diagramas y Colores D/C
        # Herramientas: con el modelo bloqueado (un análisis vigente, con ▶ marcado o no) quedan en gris las
        # que cambian el modelo; Seleccionar sirve siempre (no lo cambia). En el caso automático
        # (peso propio) no se ponen cargas a mano. Un sistema de vigueta no se edita: como bloqueado
        bloqueado = self.bloqueado
        automatico = self.modelo.es_automatico(self.caso_activo())
        for nombre, (accion, _h) in self._por_nombre.items():
            accion.setEnabled(nombre == "seleccionar" or (
                not bloqueado and not en_sistema and not (automatico and nombre in HERRAMIENTAS_DE_CARGA)))
        for accion in (self.accion_ejes, self.accion_material, self.accion_seccion, self.accion_casos):
            accion.setEnabled(not en_sistema and not bloqueado)
        self.accion_combinaciones.setEnabled(not en_sistema)      # solo sirven para ver: también bloqueado
        for accion in self.acciones_edicion:
            accion.setEnabled(not bloqueado and not en_sistema)
        self.accion_candado.setIcon(icono("candado" if bloqueado else "candado_abierto"))
        self.accion_candado.setEnabled(bloqueado and not en_sistema)
        self.accion_candado.setToolTip(
            "Un sistema de vigueta no se edita: vuelve al Modelo 3D para desbloquearlo" if en_sistema and bloqueado
            else "Modelo bloqueado (hay un análisis vigente). Clic: desbloquear para editar (borra los resultados)"
            if bloqueado else "Modelo desbloqueado: se edita. Analizar (▶) lo bloquea")
        self._actualizar_deshacer()
        actual = next(accion for accion, h in self._herramientas if h is self.herramienta)
        if not actual.isEnabled():
            self.usar_herramienta(self._por_nombre["seleccionar"][1])

    def _rc(self):
        """Resultados que se muestran: los de la combinación (con Σ) o los del caso elegido. None si
        se está editando o no hay análisis vigente."""
        if not self.modo_resultados or not self.resultados:
            return None
        if self.ver_combinaciones:
            clave = self.combinacion_activa()
            if clave is None or clave in ENVOLVENTES:
                return None
            if self._sv is not None:                    # en un sistema: con el caso de viva elegido
                i = self._patron_activo()
                guardada = (clave, "caso de viva", i)
                if guardada not in self._combinados:
                    co = comb.todas(self.modelo)[clave]
                    rc = combinar(self.modelo, self.resultados, co, self._sv.casos_vista(i))
                    rc.nombre = f"{co.nombre} con {self._sv.patrones[i][0]}"
                    self._combinados[guardada] = rc
                return self._combinados[guardada]
            if clave not in self._combinados:
                self._combinados[clave] = combinar(self.modelo, self.resultados, comb.todas(self.modelo)[clave])
            return self._combinados[clave]
        return self.resultados.get(self.caso_activo())

    def _env(self):
        """La envolvente que se ve (de diseño: las 13 de resistencia; de servicio: las 4 de servicio),
        o None. Se calcula la primera vez y se guarda con las combinaciones, hasta que cambie el
        análisis o SDS y ρ."""
        if not self.modo_resultados or not self.resultados or not self.viendo_envolvente():
            return None
        clave = self.combinacion_activa()
        if clave not in self._combinados:
            if clave == ENVOLVENTE:
                combos, nombre = comb.aplicables(self.modelo), "Envolvente de diseño"
            else:
                combos, nombre = comb.servicio(), "Envolvente de servicio"
            if self._sv is not None:                    # en un sistema: todas × todos sus casos de viva
                nombre += " (todos los casos de viva)"
                combos = {(c, i): (f"{co.nombre} · {self._sv.patrones[i][0]}", co, self._sv.casos_vista(i))
                          for c, co in combos.items() for i in self._sv.casos_patron}
            env = envolvente(self.modelo, self.resultados, combos)
            env.nombre = nombre
            self._combinados[clave] = env
        return self._combinados[clave]

    def _alternar_resultados(self, marcado):
        """▶: entra a los resultados (analizando si hace falta) o vuelve a editar."""
        if marcado:
            self.analizar()
        else:
            self.salir_de_resultados()

    def analizar(self):
        """Resuelve todos los casos (si el análisis vigente ya no sirve) y pasa a ver resultados: lo
        último que se vio, o la deformada."""
        if self.resultados is None:
            try:
                self.resultados = ocupado.ejecutar(analizar, self.modelo, mensaje="Analizando…")
            except (ValueError, KeyError) as e:
                self.resultados = None
                QMessageBox.warning(self, "Analizar", f"No se pudo analizar:\n\n{e}")
                self._actualizar_modo()            # ▶ vuelve a quedar sin marcar
                return
            self._combinados = {}
            self._refrescar_derivas()
        if not self.modo_resultados:
            # Los resultados se leen mejor sobre las barras como líneas: la sección real se apaga
            # sola (se puede volver a prender a mano) y al volver a Editar queda como estaba
            self._seccion_real_antes = self.accion_seccion_real.isChecked()
            self._poner_seccion_real(False)
        self.modo_resultados = True
        self.resultado_visible = self._ultimo_resultado
        self.redibujar()
        self._refrescar_paneles()
        self._aviso_deformada("Análisis listo. ")

    def salir_de_resultados(self, *_):
        """Vuelve a Editar (otro clic en ▶). El análisis sigue vigente mientras el modelo no cambie:
        ▶ lo vuelve a mostrar sin recalcular."""
        if not self.modo_resultados:
            return
        self._ultimo_resultado = self.resultado_visible or self._ultimo_resultado
        self.modo_resultados = False
        self.resultado_visible = None
        self._restaurar_seccion_real()
        self.redibujar()
        self._refrescar_paneles()
        self.mensaje("El modelo sigue bloqueado: para editar, desbloquea con el candado. Para ver los resultados "
                     "otra vez: ▶")

    def desbloquear(self):
        """Candado: desbloquea el modelo para editarlo, como ETABS. Borra los resultados (hay que volver a
        analizar), así que antes pregunta. Un sistema de vigueta no se desbloquea: se vuelve al modelo 3D."""
        if not self.bloqueado or self.sistema is not None:
            return False
        if not self._confirmar_desbloqueo():
            return False
        self._invalidar_resultados()
        self.redibujar()
        self._refrescar_paneles()
        self.mensaje("Modelo desbloqueado: ya se puede editar. Para analizar otra vez: ▶")
        return True

    def _confirmar_desbloqueo(self):
        """True si el usuario acepta borrar los resultados (aparte, para poder probarlo sin pantalla)."""
        caja = QMessageBox(QMessageBox.Question, "Desbloquear el modelo",
                           "Desbloquear el modelo borra los resultados del análisis. ¿Continuar?", parent=self)
        si = caja.addButton("Desbloquear", QMessageBox.AcceptRole)
        caja.addButton("Cancelar", QMessageBox.RejectRole)
        caja.setDefaultButton(si)
        caja.exec()
        return caja.clickedButton() is si

    def _invalidar_resultados(self):
        """El modelo cambió: los resultados ya no valen. Se vuelve a Editar (hay que analizar de
        nuevo). Quien llama pone después los botones al día (_actualizar_modo)."""
        if self.resultados is not None:
            self.mensaje("El modelo cambió: vuelve a analizar (▶)")
        self.resultados = None
        self._combinados = {}
        self._ultimo_resultado = self.resultado_visible or self._ultimo_resultado
        self.modo_resultados = False
        self.resultado_visible = None
        self._restaurar_seccion_real()

    def ver_resultado(self, componente):
        """Muestra la deformada o un diagrama; otro clic sobre el mismo lo apaga."""
        self.resultado_visible = None if componente == self.resultado_visible else componente
        self._ultimo_resultado = self.resultado_visible or self._ultimo_resultado
        self._actualizar_resultados()
        self.redibujar()
        self._mostrar_propiedades(self._en_propiedades)
        self._aviso_deformada()

    def _aviso_deformada(self, antes=""):
        """Aviso: `antes` y, con la deformada a la vista, cuánto se amplificaron los desplazamientos
        (×1 sería el tamaño real); si se pidió una sola componente y es cero, lo dice. Con las barras
        pintadas por D/C, el mayor (y de qué barra) y cuántas pasan de 1.0."""
        dc = self._relaciones_dc()
        if dc:
            finitos = {eid: r for eid, r in dc.items() if np.isfinite(r)}
            if finitos:
                eid, mayor = max(finitos.items(), key=lambda par: par[1])
                tipo = ("columna, P–M" if self.modelo.es_columna(eid)
                        else "viga, flexión" if self._que_dc() == "flexion" else "viga, cortante")
                fallan = sum(1 for r in finitos.values() if r > 1 + 1e-9)
                self.mensaje(f"{antes}{self._titulo_dc()} · máx {mayor:.2f} en el Elemento {eid} ({tipo}) · "
                             f"{fallan} de {len(finitos)} barras pasan de 1.0")
                return
        if self.resultado_visible in DEFORMADAS and self._rc() is not None:
            cual = NOMBRE_DEFORMADA[self.resultado_visible]
            if self.factor_deformada is None:
                self.mensaje(f"{antes}Deformada {cual}: sin desplazamientos"
                             + (" en esa dirección" if self.resultado_visible != "deformada" else ""))
            else:
                tipo = "automática" if ui.DEFORMADA_AUTOMATICA else "fija"
                self.mensaje(f"{antes}Deformada {cual} ×{_factor_texto(self.factor_deformada)} "
                             f"({tipo}; 1 = tamaño real), con la inercia bruta Ig")
        elif antes:
            self.mensaje(antes.strip())

    def _actualizar_resultados(self):
        """Los botones de resultados: habilitados con resultados a la vista y marcado el que se ve."""
        visible = self.resultado_visible
        activo = ("deformada" if visible in DEFORMADAS else None if visible is None
                  else visible[0])                   # "N", "T", "V" (V_YZ…) o "M" (M_YZ…)
        for clave, boton in self.botones_resultado.items():
            # la envolvente es de fuerzas internas: sin deformada
            boton.setEnabled(self.modo_resultados and not (clave == "deformada" and self.viendo_envolvente()))
            boton.setChecked(clave == activo)

    # ---------- Herramientas (izquierda) ----------
    def _crear_herramientas(self):
        self.herramientas = QToolBar("Herramientas", self)
        self.herramientas.setObjectName("herramientas")   # la hoja de estilo le pone un borde
        self.herramientas.setMovable(False)
        self.herramientas.setFloatable(False)
        self.herramientas.setIconSize(QSize(ui.TAMANO_ICONO, ui.TAMANO_ICONO))
        self.addToolBar(Qt.LeftToolBarArea, self.herramientas)

        grupo = QActionGroup(self)                 # una sola herramienta activa a la vez
        # Opcional: con Medir prendido no queda ninguna marcada (Medir y las herramientas se excluyen, pedido
        # del usuario, 2026-12-10). usar_herramienta vuelve a marcar la que se elige con un clic
        grupo.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        self._grupo_herramientas = grupo
        self._herramientas = []                    # (acción, herramienta)
        self._por_nombre = {}                      # nombre -> (acción, herramienta)
        for nombre, texto, ayuda, clase in (
                ("seleccionar", "Seleccionar", "Seleccionar: clic sobre un nodo, un apoyo, una barra o un paño (otro "
                 "clic lo quita); arrastrando, una ventana: de izquierda a derecha elige lo que queda adentro y de "
                 "derecha a izquierda lo que toca. Esc deselecciona", Seleccionar),
                ("nodo", "Nodo", "Agregar nodo: clic sobre un punto de la rejilla o escribe x, y, z", AgregarNodo),
                ("elemento", "Elemento", "Agregar elemento: elige su sección en Propiedades; clic en el punto "
                 "inicial y en el final (o escribe sus coordenadas)", AgregarElemento),
                ("columna", "Columna", "Agregar columna (en planta): clic en un cruce de ejes; baja hasta el nivel de "
                 "abajo, con la sección elegida en Propiedades", AgregarColumna),
                ("losa", "Agregar losa", "Agregar losa de viguetas: elige la losa, la vigueta y las cargas en "
                 "Propiedades; clic en la primera viga de apoyo y en la de enfrente", AgregarLosa),
                # Asignar (menú, no van en la barra): se aplican a lo elegido
                ("asignar_seccion", "Sección…", "La sección (y su material) de las barras elegidas", AsignarSeccion),
                ("giro", "Giro α…", "El giro de la sección de las barras elegidas", AsignarGiro),
                ("liberaciones", "Liberaciones…", "Articulaciones en los extremos de las barras elegidas (N, V, T o M "
                 "en i y en j)", AsignarLiberaciones),
                ("apoyo", "Apoyo…", "El apoyo de los nodos elegidos (empotrado, fijo o libre)", AsignarApoyo),
                ("carga_nodo", "En nodos…", "Una carga en los nodos elegidos, en el caso activo", AsignarCargaNodo),
                ("carga_barra", "En barras…", "Una carga en las barras elegidas, en el caso activo",
                 AsignarCargaBarra),
                ("cargas_area", "Cargas de área…", "La muerta adicional y la viva de los paños elegidos",
                 AsignarCargasArea)):
            accion = (self._accion(nombre, texto, ayuda, activable=True)
                      if nombre not in ("giro", "cargas_area", "liberaciones")
                      else QAction(texto, self, checkable=True, toolTip=ayuda))
            herramienta = clase(self)
            accion.triggered.connect(lambda *_, h=herramienta: self.usar_herramienta(h))
            grupo.addAction(accion)
            if not isinstance(herramienta, Asignar):
                self.herramientas.addAction(accion)
            self._herramientas.append((accion, herramienta))
            self._por_nombre[nombre] = (accion, herramienta)
        self.accion_seleccionar, self.herramienta = self._por_nombre["seleccionar"]
        self.herramienta_apoyo = self._por_nombre["apoyo"][1]
        self.herramienta_asignar = self._por_nombre["asignar_seccion"][1]
        self.herramienta_elemento = self._por_nombre["elemento"][1]
        self.propiedades.panel_apoyo.cambiado.connect(self._tipo_apoyo)
        self.propiedades.panel_asignar.cambiado.connect(self._seccion_a_asignar)
        self.propiedades.panel_asignar.definir.connect(lambda: self.abrir_definir("seccion"))
        self.propiedades.panel_elemento.cambiado.connect(           # Elemento y Columna usan el mismo panel
            lambda sid: setattr(self.herramienta, "seccion", sid)
            if isinstance(self.herramienta, (AgregarElemento, AgregarColumna)) else None)
        self.propiedades.panel_elemento.definir.connect(lambda: self.abrir_definir("seccion"))
        self.propiedades.panel_losa.definir.connect(lambda: self.abrir_definir("seccion"))
        self.propiedades.panel_losa.losa.currentIndexChanged.connect(
            lambda *_: setattr(self._por_nombre["losa"][1], "losa", self.propiedades.panel_losa.losa.currentData()))
        self.propiedades.panel.aplicar.connect(self._aplicar_asignacion)
        self.accion_seleccionar.setChecked(True)   # herramienta por defecto
        self._crear_menus_seleccion()

    def _aplicar_asignacion(self):
        """El botón "Aplicar a N…" del formulario de Asignar."""
        if isinstance(self.herramienta, Asignar):
            self.herramienta.aplicar()

    # ---------- Menús Seleccionar y Asignar, y Ver → Mostrar ----------
    def _crear_menus_seleccion(self):
        """Seleccionar y Asignar van entre Definir y Configuración (como ETABS: Select y Assign); Mostrar, en
        Ver. Se arman aquí porque usan las acciones de las herramientas."""
        barra = self.menuBar()
        menu = QMenu("Seleccionar", self)
        menu.setToolTipsVisible(True)

        def agregar(m, texto, funcion, atajo=None, ayuda=None, nombre_icono=None):
            accion = m.addAction(icono(nombre_icono), texto) if nombre_icono else m.addAction(texto)
            accion.triggered.connect(lambda *_, f=funcion: f())
            if atajo:
                accion.setShortcut(QKeySequence(atajo))
            if ayuda:
                accion.setToolTip(ayuda)
            return accion

        self.accion_todo = agregar(menu, "Todo", self.seleccionar_todo, "Ctrl+A", "Todo lo que se ve en la vista activa")
        agregar(menu, "Invertir", self.invertir_seleccion, ayuda="Lo que se ve y no estaba elegido")
        menu.addSeparator()
        # Los que abren una lista ("…") llevan su ícono (pedido del usuario, 2026-12-10); Ninguno (Esc) y
        # Anterior se quitaron
        agregar(menu, "Por sección…", lambda: self._elegir_por("seccion"), ayuda="Las barras con las secciones que marques",
                nombre_icono="seccion_viga")
        agregar(menu, "Por material…", lambda: self._elegir_por("material"),
                ayuda="Las barras con los materiales que marques", nombre_icono="material_simple")
        tipos = menu.addMenu("Por tipo")
        for clave, texto in (("columnas", "Columnas"), ("vigas", "Vigas"), ("inclinadas", "Barras inclinadas"),
                             ("nodos", "Nodos"), ("apoyos", "Apoyos"), ("panos", "Paños de losa")):
            agregar(tipos, texto, lambda c=clave: self._elegir_tipo(c))
        agregar(menu, "Por nivel…", lambda: self._elegir_por("nivel"),
                ayuda="Lo de los niveles que marques: nodos, vigas y paños del nivel y las columnas que llegan a él",
                nombre_icono="nivel")
        agregar(menu, "Por eje…", lambda: self._elegir_por("eje"),
                ayuda="Lo que está en el plano de los ejes que marques (sus columnas, vigas y nodos)",
                nombre_icono="eje")
        barra.insertMenu(self.accion_configuracion, menu)

        asignar = QMenu("Asignar", self)
        asignar.setToolTipsVisible(True)
        for titulo, nombres in (("Barras", ("asignar_seccion", "giro", "liberaciones")), ("Nodos", ("apoyo",)),
                                ("Cargas", ("carga_nodo", "carga_barra")), ("Paños", ("cargas_area",))):
            sub = asignar.addMenu(titulo)
            sub.setToolTipsVisible(True)
            for nombre in nombres:
                sub.addAction(self._por_nombre[nombre][0])
        barra.insertMenu(self.accion_configuracion, asignar)

        # Ver → Mostrar (de la vista activa)
        self.menu_mostrar = MenuPersistente("Mostrar", self)
        self.acciones_mostrar = {}
        for clave, texto in TIPOS_VISIBLES:
            accion = self.menu_mostrar.addAction(texto)
            accion.setCheckable(True)
            accion.setChecked(True)
            accion.toggled.connect(lambda visible, c=clave: self._mostrar_tipo(c, visible))
            self.acciones_mostrar[clave] = accion
        self.menu_mostrar.addSeparator()
        agregar(self.menu_mostrar, "Ocultar lo seleccionado", self.ocultar_seleccion)
        agregar(self.menu_mostrar, "Mostrar solo lo seleccionado", self.mostrar_solo_seleccion)
        agregar(self.menu_mostrar, "Mostrar todo", self.mostrar_todo)
        self.menu_mostrar.aboutToShow.connect(self._llenar_mostrar)
        self.menu_ver.addSeparator()
        self.menu_ver.addMenu(self.menu_mostrar)
        # Ver → Ventanas se quitó (pedido del usuario, 2026-12-10): las vistas en mosaico se eligen en
        # Configuración → Interfaz

    def _visibles(self):
        """(nodos, barras, paños) que se ven y se eligen en la vista activa."""
        with self._en(self.vista_activa):
            f = self.filtro
        panos = {p for losa in getattr(self.modelo, "losas", {}).values() for p in losa.panos}
        if f is None:
            return set(self.modelo.nodos), set(self.modelo.elementos), panos if self.sistema is None else set()
        return f.nodos, f.barras, f.panos

    def seleccionar_todo(self):
        nodos, barras, panos = self._visibles()
        self.seleccionar_varios([("nodo", n) for n in sorted(nodos)] + [("barra", e) for e in sorted(barras)]
                                + [("pano", p) for p in sorted(panos)], agregar=False)
        self.mensaje(f"{len(self.elegidos)} elegidos")

    def invertir_seleccion(self):
        nodos, barras, panos = self._visibles()
        todo = [("nodo", n) for n in sorted(nodos)] + [("barra", e) for e in sorted(barras)] + \
               [("pano", p) for p in sorted(panos)]
        antes = set(self.elegidos)
        self.seleccionar_varios([i for i in todo if i not in antes], agregar=False)
        self.mensaje(f"{len(self.elegidos)} elegidos")

    def _elegir_tipo(self, clave):
        """Seleccionar → Por tipo: agrega a lo elegido todo lo de ese tipo que se ve en la vista activa."""
        nodos, barras, panos = self._visibles()
        m = self.modelo
        if clave in ("columnas", "vigas", "inclinadas"):
            items = [("barra", e) for e in sorted(barras) if tipo_de_barra(m, e) == clave]
        elif clave == "nodos":
            items = [("nodo", n) for n in sorted(nodos)]
        elif clave == "apoyos":
            items = [("apoyo", n) for n in sorted(nodos) if any(m.nodos[n].apoyo)]
        else:
            items = [("pano", p) for p in sorted(panos)]
        self.seleccionar_varios(items)
        self.mensaje(f"{len(items)} agregados ({len(self.elegidos)} elegidos)")

    def _elegir_por(self, que):
        """Seleccionar → Por sección, material, nivel o eje: una lista con casillas; agrega lo que se ve en la
        vista activa."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QListWidget, QListWidgetItem, QVBoxLayout
        m = self.modelo
        nodos, barras, panos = self._visibles()
        if que == "seccion":
            opciones = [(s, textos.nombre(sec, m)) for s, sec in m.secciones.items()]
            titulo = "Seleccionar por sección"
        elif que == "material":
            opciones = [(k, textos.nombre(mat, m)) for k, mat in m.materiales.items() if mat.fy is None]
            titulo = "Seleccionar por material"
        elif que == "nivel":
            opciones = [(p, self._texto_plano(p)) for p in plantas(m)]
            titulo = "Seleccionar por nivel"
        else:
            opciones = [(p, self._texto_plano(p)) for p in self._planos("elevacion") or planos_de(m, "elevacion")]
            titulo = "Seleccionar por eje"
        if not opciones:
            self.mensaje("No hay nada que elegir")
            return
        dialogo = QDialog(self)
        dialogo.setWindowTitle(titulo)
        capa = QVBoxLayout(dialogo)
        lista = QListWidget()
        for clave, texto in opciones:
            fila = QListWidgetItem(texto)
            fila.setFlags(fila.flags() | Qt.ItemIsUserCheckable)
            fila.setCheckState(Qt.Unchecked)
            fila.setData(Qt.UserRole, clave)
            lista.addItem(fila)
        capa.addWidget(lista)
        botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        botones.accepted.connect(dialogo.accept)
        botones.rejected.connect(dialogo.reject)
        capa.addWidget(botones)
        if dialogo.exec() != QDialog.Accepted:
            return
        elegidas = [lista.item(i).data(Qt.UserRole) for i in range(lista.count())
                    if lista.item(i).checkState() == Qt.Checked]
        self.seleccionar_varios(self._items_por(que, elegidas, nodos, barras, panos))
        self.mensaje(f"{len(self.elegidos)} elegidos")

    def _items_por(self, que, claves, nodos, barras, panos):
        """Lo que eligen las claves marcadas en Seleccionar → Por… (entre lo que se ve)."""
        m = self.modelo
        if que == "seccion":
            return [("barra", e) for e in sorted(barras) if m.elementos[e].seccion in claves]
        if que == "material":
            return [("barra", e) for e in sorted(barras) if m.elementos[e].material in claves]
        items = []
        for plano in claves:
            f = filtro_de(m, plano)
            items += [("nodo", n) for n in sorted(f.nodos & nodos)]
            items += [("barra", e) for e in sorted((f.barras | f.contexto) & barras)]   # en un nivel, sus columnas
            items += [("pano", p) for p in sorted(f.panos & panos)]
        return items

    def _llenar_mostrar(self):
        """Ver → Mostrar: las casillas de la vista activa."""
        ver = self.vista_activa.ver
        for clave, accion in self.acciones_mostrar.items():
            accion.blockSignals(True)
            accion.setChecked(clave not in ver.ocultos)
            accion.blockSignals(False)

    def _mostrar_tipo(self, clave, visible):
        ver = self.vista_activa.ver
        (ver.ocultos.discard if visible else ver.ocultos.add)(clave)
        self._redibujar_activa()

    def ocultar_seleccion(self):
        """Ver → Mostrar → Ocultar lo seleccionado (en la vista activa)."""
        items = {e for e in self.elegidos if e[0] in ("barra", "nodo", "pano")}
        if not items:
            self.mensaje("Elige qué ocultar (barras, nodos o paños)")
            return
        self.vista_activa.ver.items |= items
        self.seleccionar(None)
        self._redibujar_activa()
        self.mensaje(f"{len(items)} ocultos (Ver → Mostrar → Mostrar todo los devuelve)")

    def mostrar_solo_seleccion(self):
        if not self.elegidos:
            self.mensaje("Elige qué mostrar")
            return
        self.vista_activa.ver.solo = set(self.elegidos)
        self._redibujar_activa()

    def mostrar_todo(self):
        self.vista_activa.ver = Visibilidad()
        self._llenar_mostrar()
        self._redibujar_activa()

    def _redibujar_activa(self):
        with self._en(self.vista_activa):
            self.redibujar()
        self._actualizar_puntero()

    def usar_herramienta(self, herramienta):
        """Cambia la herramienta activa (desde su botón o desde el código). Elegir una apaga Medir (se
        excluyen)."""
        for accion, h in self._herramientas:
            if h is herramienta:
                accion.setChecked(True)
        if hasattr(self, "accion_medir") and self.accion_medir.isChecked():
            self.accion_medir.setChecked(False)
        if herramienta is self.herramienta:
            return
        self.herramienta.cancelar()
        self.herramienta = herramienta
        self.comando.clear()
        self.resaltado = None                      # el resaltado es solo de Seleccionar
        if herramienta.muestra_cargas and not self.accion_cargas.isChecked():
            self.accion_cargas.setChecked(True)    # para ver la carga que se va a poner
        self.pintar()
        self._mostrar_propiedades(self.seleccion)  # el panel de la herramienta, o de nuevo lo seleccionado
        self.actualizar_indicacion()
        self._actualizar_puntero()

    # ---------- Barra de comandos (abajo) ----------
    def _crear_barra_comandos(self):
        self.barra_comandos = QToolBar("Comandos", self)
        self.barra_comandos.setObjectName("barra_comandos")
        self.barra_comandos.setMovable(False)
        self.barra_comandos.setFloatable(False)
        self.comando = QLineEdit()                 # coordenadas exactas; la guía es la plantilla gris
        self.comando.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.comando.returnPressed.connect(self._ejecutar_comando)
        self.comando.textChanged.connect(self._validar_comando)
        self.aviso = QLabel()                      # avisos cortos ("Nodo 6 agregado")
        for widget in (self.comando, self.aviso):
            self.barra_comandos.addWidget(widget)
        self.addToolBar(Qt.BottomToolBarArea, self.barra_comandos)
        self._reloj_aviso = QTimer(self)
        self._reloj_aviso.setSingleShot(True)
        self._reloj_aviso.timeout.connect(self.aviso.clear)

    def actualizar_indicacion(self):
        """Plantilla de la barra de comandos. Solo está activa con Nodo o Elemento."""
        self.comando.setPlaceholderText(self.herramienta.indicacion())
        self.barra_comandos.setEnabled(self.herramienta.usa_previsualizacion)
        self._validar_comando()

    def comando_valido(self, texto=None):
        """True si lo escrito ya es un punto válido (se puede colocar con Enter)."""
        texto = self.comando.text() if texto is None else texto
        if not texto.strip() or self.rejilla is None:
            return False
        try:
            interpretar(texto, self.rejilla, self.herramienta.ultimo_punto(), self.plano)
        except ValueError:
            return False
        return True

    def _validar_comando(self, *_):
        """Gris mientras lo escrito todavía no es un punto válido; negro cuando ya lo es."""
        paleta = self.comando.palette()
        color = colores.INTERFAZ_TEXTO if self.comando_valido() else colores.INTERFAZ_DESHABILITADO
        paleta.setColor(QPalette.Text, QColor(color))
        self.comando.setPalette(paleta)

    def mensaje(self, texto):
        """Aviso corto en la barra de comandos; se borra solo."""
        self.aviso.setText(texto)
        self._reloj_aviso.start(ui.DURACION_MENSAJE_MS)

    def _ejecutar_comando(self):
        texto = self.comando.text().strip()
        if not texto:
            return
        try:
            punto = interpretar(texto, self.rejilla, self.herramienta.ultimo_punto(), self.plano)
        except ValueError as e:
            self.mensaje(str(e))
            self.comando.selectAll()               # lo próximo que se escriba lo reemplaza
            return
        self.comando.clear()
        self.herramienta.punto_escrito(punto)
        self.actualizar_indicacion()
        self._actualizar_puntero()

    def _cambio_medir(self, activa):
        """Medir prendido: los clics miden (no seleccionan ni editan) y ninguna herramienta queda marcada (se
        excluyen: lo que estaba a medias se cancela y, al apagar Medir, vuelve Seleccionar). Apagado: se borra
        la medición."""
        if activa:
            seleccionar = self._por_nombre["seleccionar"][1]
            if self.herramienta is not seleccionar:
                self.herramienta.cancelar()
                self.herramienta = seleccionar
                self.comando.clear()
                self._mostrar_propiedades(self.seleccion)
                self.actualizar_indicacion()
            self.resaltado = None
            for accion, _h in self._herramientas:
                accion.setChecked(False)
            for vista in self.vistas:
                vista.previsualizacion.ocultar()
            self.pintar()
            self.mensaje("Medir: clic en el primer punto y en el segundo (con snap). Esc borra; otro Esc apaga Medir")
        else:
            for vista in self.vistas:
                with self._en(vista):
                    vista.medicion.cancelar()
            for accion, h in self._herramientas:
                if h is self.herramienta:
                    accion.setChecked(True)
            self._actualizar_puntero()

    def cancelar(self):
        """Esc: cancela lo que esté a medias; si no hay nada, vuelve a Seleccionar o deselecciona. Con
        Medir: borra la medición y, si no había, apaga Medir."""
        if self.accion_medir.isChecked():
            habia = False
            for vista in self.vistas:
                with self._en(vista):
                    habia = vista.medicion.cancelar() or habia
            if not habia:
                self.accion_medir.setChecked(False)
            return
        self.comando.clear()
        seleccionar = self._por_nombre["seleccionar"][1]
        if self.herramienta.cancelar():
            self.mensaje("Cancelado")
        elif self.herramienta is not seleccionar:
            self.usar_herramienta(seleccionar)
        elif self.seleccion is not None:
            self.seleccionar(None)
        self.actualizar_indicacion()
        self._actualizar_puntero()

    def _tecla_en_vista(self, evento):
        """Una tecla sobre una vista: los números van a la barra de comandos. True si se usó."""
        if (evento.text() and evento.text() in TECLAS_A_COMANDOS and self.barra_comandos.isEnabled()
                and not evento.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            if not self.comando.hasFocus():
                self.comando.clear()               # escribir sobre la vista empieza un comando nuevo
            self.comando.setFocus()
            self.comando.insert(evento.text())
            return True
        return False

    # ---------- Barra inferior: coordenadas y vista ----------
    def _crear_barra_inferior(self):
        barra = QToolBar("Vista", self)
        barra.setObjectName("barra_inferior")
        barra.setMovable(False)
        barra.setFloatable(False)
        tamano = QSize(ui.TAMANO_ICONO_INFERIOR, ui.TAMANO_ICONO_INFERIOR)
        barra.setIconSize(tamano)

        # Ejes y niveles (pedido del usuario, 2026-12-10): el botón de la rejilla abre un menú con dos casillas,
        # como Cargas. Los ejes se ven en 3D (en la base), en planta y en elevación; los niveles, solo en
        # elevación. F7 apaga los dos si alguno se ve y, si no, prende los dos
        self.boton_rejilla = BotonMenu()
        self.boton_rejilla.setIcon(icono("rejilla"))
        self.boton_rejilla.setIconSize(tamano)
        menu_rejilla = MenuPersistente(self.boton_rejilla)
        # Sin ícono: así Qt dibuja el gancho de lo que está activo (pedido del usuario, 2026-12-10)
        self.accion_ver_ejes = menu_rejilla.addAction("Ejes")
        self.accion_ver_niveles = menu_rejilla.addAction("Niveles (en elevación)")
        for accion, nombre in ((self.accion_ver_ejes, "REJILLA_VISIBLE"),
                               (self.accion_ver_niveles, "NIVELES_VISIBLES")):
            accion.setCheckable(True)
            accion.setChecked(getattr(ui, nombre))
            accion.toggled.connect(lambda marcada, n=nombre: self._cambio_rejilla(n, marcada))
        self.boton_rejilla.setMenu(menu_rejilla)
        self.boton_rejilla.setChecked(ui.REJILLA_VISIBLE or ui.NIVELES_VISIBLES)
        self.accion_rejilla = QAction("Ejes y niveles", self)
        self.accion_rejilla.setShortcut(QKeySequence(ui.ATAJO_REJILLA))
        self.accion_rejilla.triggered.connect(self._alternar_rejilla)
        self.addAction(self.accion_rejilla)
        self.accion_snap = self._accion("snap", "Snap",
                                        f"Snap ({ui.ATAJO_SNAP}): pega el punto a nodos y a la rejilla",
                                        activable=True, activa=ui.SNAP_ACTIVO, atajo=ui.ATAJO_SNAP)
        self.accion_snap.toggled.connect(lambda marcada: (self._recordar("SNAP_ACTIVO", bool(marcada)),
                                                          self._actualizar_puntero()))
        self.boton_etiquetas = QToolButton()
        self.boton_etiquetas.setIcon(icono("etiqueta"))
        self.boton_etiquetas.setIconSize(tamano)
        self.boton_etiquetas.setToolTip("Etiquetas: qué textos se ven en el dibujo, y los ejes locales de la "
                                        "barra seleccionada (no con la deformada, que va en ejes globales)")
        self.boton_etiquetas.setPopupMode(QToolButton.InstantPopup)
        menu = MenuPersistente(self.boton_etiquetas)
        self.etiquetas = {}
        for nombre, texto in ETIQUETAS:
            accion = menu.addAction(texto)
            accion.setCheckable(True)
            accion.setChecked(getattr(ui, ETIQUETAS_GUARDADAS[nombre]))
            accion.toggled.connect(lambda marcada, n=nombre: (self._recordar(ETIQUETAS_GUARDADAS[n], bool(marcada)),
                                                              self._aplicar_visibilidad()))
            self.etiquetas[nombre] = accion
        self.boton_etiquetas.setMenu(menu)
        self.accion_seccion_real = self._accion("seccion_real", "Sección real",
                                                "Sección real: barras con sus medidas b × h (o como líneas). Al "
                                                "analizar se apaga sola (se puede prender) y vuelve al editar",
                                                activable=True, activa=ui.SECCION_REAL_VISIBLE)
        self.accion_seccion_real.toggled.connect(self._cambio_seccion_real)
        # Transparencia del concreto: un deslizador junto a Sección real (deja ver el acero)
        self.deslizador_transparencia = QSlider(Qt.Horizontal)
        self.deslizador_transparencia.setRange(0, round((1 - ui.OPACIDAD_MINIMA) * 100))
        self.deslizador_transparencia.setFixedWidth(ui.ANCHO_DESLIZADOR_PX)
        transparencia = min(max(int(ui.TRANSPARENCIA), 0), self.deslizador_transparencia.maximum())
        self.deslizador_transparencia.setValue(transparencia)          # la que quedó la última vez
        self.opacidad_concreto = 1.0 - transparencia / 100
        self.deslizador_transparencia.setToolTip(f"{transparencia} %")  # solo su valor (pedido del usuario)
        self.deslizador_transparencia.valueChanged.connect(self._cambio_transparencia)
        self.deslizador_transparencia.setEnabled(ui.SECCION_REAL_VISIBLE)
        # Cargas: como Etiquetas, un botón que abre un menú que no se cierra al marcar (decisión del usuario,
        # noviembre de 2026: el botón dividido dibujaba su flecha encima del ícono). Arriba, mostrar u ocultar
        # todas; debajo, cuáles. El botón queda sombreado mientras se ven (BotonMenu: un clic solo abre el menú)
        self.boton_cargas = BotonMenu()
        self.boton_cargas.setIcon(icono("cargas"))
        self.boton_cargas.setIconSize(tamano)
        self.boton_cargas.setToolTip("Cargas: muestra u oculta las cargas del caso activo (al editar) y elige "
                                     "cuáles: en nodos y barras, de área o de las losas a las vigas")
        self.boton_cargas.setChecked(ui.CARGAS_VISIBLES)
        menu_cargas = MenuPersistente(self.boton_cargas)
        self.accion_cargas = menu_cargas.addAction("Mostrar las cargas")
        self.accion_cargas.setCheckable(True)
        self.accion_cargas.setChecked(ui.CARGAS_VISIBLES)
        self.accion_cargas.setToolTip("Muestra u oculta las cargas del caso activo (al editar)")
        self.accion_cargas.toggled.connect(self._cambio_cargas)
        menu_cargas.addSeparator()
        self.cargas_tipo = {}
        for nombre, texto, ayuda in (
                ("barras", "En nodos y barras", "Las puestas a mano y el peso propio de vigas y columnas"),
                ("areas", "De área (losas)", "La muerta adicional y la viva de cada paño (y el peso de la losa en "
                                             "el caso de peso propio), como una lámina sobre el paño"),
                ("losas", "De las losas a las vigas", "Lo que las losas le pasan a sus vigas: las viguetas a las de "
                                                      "apoyo y la franja de cada lateral (no se guarda)")):
            accion = menu_cargas.addAction(texto)
            accion.setCheckable(True)
            accion.setChecked(getattr(ui, CARGAS_GUARDADAS[nombre]))
            accion.setToolTip(ayuda)
            accion.toggled.connect(lambda marcada, n=nombre: (self._recordar(CARGAS_GUARDADAS[n], bool(marcada)),
                                                              self.redibujar()))
            self.cargas_tipo[nombre] = accion
        menu_cargas.setToolTipsVisible(True)
        self.boton_cargas.setMenu(menu_cargas)
        self.accion_reacciones = self._accion("reacciones", "Reacciones",
                                              "Reacciones: muestra las reacciones de los apoyos para el caso o la "
                                              "combinación que se ve (con resultados a la vista)",
                                              activable=True, activa=ui.REACCIONES_VISIBLES)
        self.accion_reacciones.toggled.connect(lambda marcada: (self._recordar("REACCIONES_VISIBLES", bool(marcada)),
                                                                self._aplicar_visibilidad()))
        # Resultados (pedido del usuario, 2026-12-10): ver los diagramas (y la deformada) y las barras pintadas
        # por D/C, las dos cosas, una o ninguna. Como Cargas: un clic abre el menú; sombreado si algo se ve
        self.boton_resultados = BotonMenu()
        self.boton_resultados.setIcon(icono("diagrama"))
        self.boton_resultados.setIconSize(tamano)
        menu_resultados = MenuPersistente(self.boton_resultados)
        menu_resultados.setToolTipsVisible(True)
        self.accion_diagramas = menu_resultados.addAction("Diagramas")
        self.accion_diagramas.setToolTip("Los diagramas de Axial, Cortante, Momento y Torsión, y la deformada")
        self.accion_colores_dc = menu_resultados.addAction("Colores D/C")
        self.accion_colores_dc.setToolTip("Con Momento, cada viga en degradado por su D/C de flexión y cada columna "
                                          "por su D/C P–M; con Cortante, cada viga por su D/C de cortante")
        for accion, nombre in ((self.accion_diagramas, "DIAGRAMAS_VISIBLES"), (self.accion_colores_dc, "COLOREAR_DC")):
            accion.setCheckable(True)
            accion.setChecked(getattr(ui, nombre))
            accion.toggled.connect(lambda marcada, n=nombre: self._cambio_resultados(n, marcada))
        self.boton_resultados.setMenu(menu_resultados)
        self.boton_resultados.setChecked(ui.DIAGRAMAS_VISIBLES or ui.COLOREAR_DC)
        self.accion_encuadre = self._accion("encuadre", "Encuadre", "Encuadre: ajusta la vista al modelo")
        self.accion_encuadre.triggered.connect(self.encuadre)

        # Un nivel, Todos o Similares (como ETABS): en planta, lo que se dibuja o se elige va también a esos niveles
        self.selector_niveles = Lista()
        for texto, clave in (("Un nivel", "uno"), ("Todos los niveles", "todos"), ("Niveles similares", "similares")):
            self.selector_niveles.addItem(texto, clave)
        self.selector_niveles.setEnabled(False)
        barra.addWidget(self.selector_niveles)
        barra.addSeparator()
        barra.addWidget(self.boton_rejilla)
        barra.addAction(self.accion_snap)
        barra.addWidget(self.boton_etiquetas)
        barra.addAction(self.accion_seccion_real)
        barra.addWidget(self.deslizador_transparencia)
        barra.addWidget(self.boton_cargas)
        barra.addAction(self.accion_reacciones)
        barra.addWidget(self.boton_resultados)
        barra.addSeparator()                       # a la izquierda, estados; a la derecha, una acción
        barra.addAction(self.accion_encuadre)
        # Sin tooltips en los botones de abajo (pedido del usuario): se reconocen por su ícono. Las opciones
        # de sus menús (Etiquetas, Cargas) sí conservan su ayuda
        sin_tooltip(self.boton_etiquetas, self.boton_cargas, self.boton_rejilla, self.boton_resultados,
                    *(barra.widgetForAction(a) for a in (self.accion_snap, self.accion_seccion_real,
                                                         self.accion_reacciones, self.accion_encuadre)))

        estado = self.statusBar()
        estado.setSizeGripEnabled(False)
        # El anillo de carga (interfaz/ocupado.py): abajo a la izquierda, solo mientras algo tarda
        self.indicador = Indicador()
        estado.addWidget(self.indicador)
        ocupado.registrar(self.indicador)
        self.coordenadas = QLabel()                # posición del puntero
        estado.addWidget(self.coordenadas, 1)
        estado.addPermanentWidget(barra)
        self.barra_inferior = barra

    def _cambio_cargas(self, visibles):
        """Mostrar las cargas (menú del botón Cargas): el botón queda sombreado mientras se ven."""
        self.boton_cargas.setChecked(bool(visibles))
        self._recordar("CARGAS_VISIBLES", bool(visibles))
        self._aplicar_visibilidad()

    def _cambio_rejilla(self, nombre, visible):
        """Ejes o Niveles (menú del botón de la rejilla): el botón queda sombreado si alguno se ve."""
        self.boton_rejilla.setChecked(self.accion_ver_ejes.isChecked() or self.accion_ver_niveles.isChecked())
        self._recordar(nombre, bool(visible))
        self._aplicar_visibilidad()

    def _alternar_rejilla(self, *_):
        """F7: si se ve algo de la rejilla, la apaga entera; si no, prende los ejes y los niveles."""
        prender = not (self.accion_ver_ejes.isChecked() or self.accion_ver_niveles.isChecked())
        for accion in (self.accion_ver_ejes, self.accion_ver_niveles):
            accion.setChecked(prender)

    def _cambio_resultados(self, nombre, visible):
        """Diagramas o Colores D/C (menú del botón Resultados): se guarda y se redibuja."""
        self.boton_resultados.setChecked(self.accion_diagramas.isChecked() or self.accion_colores_dc.isChecked())
        self._recordar(nombre, bool(visible))
        if self.modo_resultados:
            self.redibujar()
            self._aviso_deformada()

    def _recordar(self, nombre, valor):
        """Guarda en las preferencias cómo quedó una casilla de la vista (ui.<nombre>), para que al volver a abrir
        el programa quede igual (pedido del usuario, 2026-12-10: los números de los nodos, por ejemplo). Solo si
        cambió; se escribe un momento después (varios cambios seguidos, una sola vez) y al cerrar."""
        if getattr(ui, nombre) == valor:
            return
        setattr(ui, nombre, valor)
        self._reloj_preferencias.start()

    def _guardar_preferencias(self):
        """Escribe las preferencias (lo que _recordar dejó pendiente)."""
        self._reloj_preferencias.stop()
        from configuracion import preferencias
        try:
            preferencias.guardar()
        except OSError as e:
            self.mensaje(f"No se pudieron guardar las preferencias: {e}")

    def _poner_estado_vista(self):
        """Las casillas de la vista, como dicen ui.* (después de Restablecer o Importar en Configuración)."""
        casillas = [(self.accion_ver_ejes, "REJILLA_VISIBLE"), (self.accion_ver_niveles, "NIVELES_VISIBLES"),
                    (self.accion_snap, "SNAP_ACTIVO"), (self.accion_cargas, "CARGAS_VISIBLES"),
                    (self.accion_reacciones, "REACCIONES_VISIBLES"), (self.accion_diagramas, "DIAGRAMAS_VISIBLES"),
                    (self.accion_colores_dc, "COLOREAR_DC")]
        casillas += [(self.etiquetas[n], ETIQUETAS_GUARDADAS[n]) for n in self.etiquetas]
        casillas += [(self.cargas_tipo[n], CARGAS_GUARDADAS[n]) for n in self.cargas_tipo]
        for accion, nombre in casillas:
            accion.blockSignals(True)
            accion.setChecked(bool(getattr(ui, nombre)))
            accion.blockSignals(False)
        self.boton_rejilla.setChecked(ui.REJILLA_VISIBLE or ui.NIVELES_VISIBLES)
        self.boton_cargas.setChecked(ui.CARGAS_VISIBLES)
        self.boton_resultados.setChecked(ui.DIAGRAMAS_VISIBLES or ui.COLOREAR_DC)
        for clave, nombre in PANELES_GUARDADOS.items():
            panel = getattr(self, clave)
            if panel.isHidden() == bool(getattr(ui, nombre)):
                panel.setVisible(bool(getattr(ui, nombre)))
        if self._seccion_real_antes is None:       # editando (con resultados, la apagó el programa)
            self._poner_seccion_real(bool(ui.SECCION_REAL_VISIBLE))
            self.deslizador_transparencia.setEnabled(bool(ui.SECCION_REAL_VISIBLE))
        self.deslizador_transparencia.blockSignals(True)
        self.deslizador_transparencia.setValue(int(ui.TRANSPARENCIA))
        self.deslizador_transparencia.blockSignals(False)
        self.opacidad_concreto = 1.0 - self.deslizador_transparencia.value() / 100
        self.deslizador_transparencia.setToolTip(f"{self.deslizador_transparencia.value()} %")

    def _mostrar(self, nombre, visible):
        """Muestra u oculta un actor de la vista ("rejilla", "etiquetas"...), sin redibujar."""
        actor = self.dibujado.actores.get(nombre)
        if actor is not None:
            actor.SetVisibility(visible)

    @_por_vista
    def _aplicar_visibilidad(self, dibujar=True):
        """Rejilla, etiquetas, cargas y reacciones, según sus botones. Los valores de las cargas y de
        las reacciones se ven solo si se ven sus flechas."""
        cargas, reacciones = self.accion_cargas.isChecked(), self.accion_reacciones.isChecked()
        visibles = {nombre: self.accion_ver_ejes.isChecked() for nombre in ("ejes", "ejes_burbujas")}
        visibles.update({nombre: self.accion_ver_niveles.isChecked() for nombre in ("niveles", "niveles_nombres")})
        visibles["reacciones"] = reacciones
        visibles.update({nombre: cargas for nombre in ("cargas", "cargas_lineas", "cargas_solidas", "cargas_area",
                                                        "cargas_capa")})
        for nombre, accion in self.etiquetas.items():
            visibles[nombre] = accion.isChecked()
        visibles["valores_cargas"] = visibles["valores_cargas"] and cargas
        visibles["valores_reacciones"] = visibles["valores_reacciones"] and reacciones
        visibles["letras_ejes_locales"] = visibles["ejes_locales"]       # las letras x, y, z, con sus flechas
        for nombre, visible in visibles.items():
            self._mostrar(nombre, visible)
        if dibujar:
            self.vista.render()

    def _cambio_seccion_real(self, activa):
        """Sección real: las barras como cajas b × h o como líneas. La transparencia es de las cajas. Lo que
        elige el usuario se guarda; lo que hace el programa al analizar (y al volver), no."""
        self.deslizador_transparencia.setEnabled(bool(activa))
        if not self._cambiando_seccion_real:
            if self._seccion_real_antes is None:   # editando: es la que queda al abrir
                self._recordar("SECCION_REAL_VISIBLE", bool(activa))
            self.redibujar()

    def _poner_seccion_real(self, activa):
        """Prende o apaga Sección real desde el programa (al entrar a los resultados y al salir), sin
        redibujar: lo hace quien llama, una sola vez."""
        self._cambiando_seccion_real = True
        self.accion_seccion_real.setChecked(activa)
        self._cambiando_seccion_real = False

    def _restaurar_seccion_real(self):
        """Al dejar los resultados, Sección real vuelve a como estaba antes de analizar."""
        if self._seccion_real_antes is not None:
            self._poner_seccion_real(self._seccion_real_antes)
            self._seccion_real_antes = None

    @_por_vista
    def _cambio_transparencia(self, porcentaje):
        """Deslizador: opacidad de las cajas de concreto. No se redibuja: el acero ya está dibujado
        dentro (lo tapa el concreto opaco) y basta cambiar la opacidad. Con depth peeling el acero
        aparece poco a poco, sin saltos."""
        self.opacidad_concreto = 1.0 - porcentaje / 100
        self.deslizador_transparencia.setToolTip(f"{porcentaje} %")
        self._recordar("TRANSPARENCIA", int(porcentaje))
        for nombre in ("solidos", "losas"):
            actor = self.dibujado.actores.get(nombre)
            if actor is not None:
                actor.GetProperty().SetOpacity(self.opacidad_concreto)
        self.vista.render()

    def encuadre(self):
        """Ajusta la vista al modelo sin cambiar la dirección, con el mismo giro suave del cubo. En planta o en
        elevación, de una vez, a lo que se ve en el plano (con sus ejes)."""
        if not self.plano.es_3d:
            self.vista.reset_camera(render=False)
            self.vista.renderer.ResetCameraClippingRange()
            self.vista.render()
            return
        self.animador.animar(lambda: self.vista.reset_camera(render=False))

    # ---------- Dibujo ----------
    def _vigente(self, item):
        """El item si todavía existe en el modelo; si no, None."""
        if item is None:
            return None
        tipo, ident = item
        if tipo == "apoyo":
            nodo = self.modelo.nodos.get(ident)
            return item if nodo is not None and any(nodo.apoyo) else None
        if tipo == "pano":
            return item if getattr(self.modelo, "losas", None) and self.modelo.losa_de_pano(ident) is not None else None
        coleccion = {"nodo": self.modelo.nodos, "barra": self.modelo.elementos, "carga": self.modelo.cargas,
                     "losa": getattr(self.modelo, "losas", {})}
        return item if ident in coleccion.get(tipo, {}) else None

    def _tamano(self):
        """Tamaño del modelo (m), para dibujar cargas y resultados en proporción."""
        if not self.modelo.nodos:
            return 1.0
        puntos = np.array([n.coords for n in self.modelo.nodos.values()], dtype=float)
        return float(np.ptp(puntos, axis=0).max()) or 1.0

    @_por_vista
    def redibujar(self, reiniciar_camara=False):
        """Vuelve a dibujar el modelo y la rejilla. No mueve la cámara, salvo que se pida.
        Editando se dibujan las cargas del caso elegido; con resultados, lo prendido arriba y las
        reacciones."""
        capa = self._vista_actual().capa
        for actor in self.dibujado.actores.values():
            self.vista.remove_actor(actor, render=False)
            capa.RemoveActor(actor)                    # las cargas de la capa de encima
        self.vista.set_background(colores.FONDO_VISTA)
        real = self.accion_seccion_real.isChecked()
        # Las losas se dibujan solo al editar el modelo 3D: con resultados (también la deformada) se ven
        # vigas y columnas (decisión del usuario). En un sistema de vigueta, el acero de arriba va
        # solo sobre los apoyos
        losas = self._resumenes() if (not self.modo_resultados and self.sistema is None
                                      and getattr(self.modelo, "losas", None)) else None
        cortes = cortes_superiores(self._sv.franja, self.modelo) if self._sv is not None else None
        # En planta o en elevación se dibuja (y se elige) solo lo de ese plano
        self.filtro = filtro_de(self.modelo, self.plano, self._vista_actual().ver)
        # Con Momento o Cortante, las barras en degradado por su D/C a lo largo (pedido del usuario, 2026-12-10)
        curvas = self._curvas_dc()
        self.dibujado = dibujar_modelo(self.vista, self.modelo, real, self.opacidad_concreto if real else 1.0,
                                       losas=losas, cortes=cortes, filtro=self.filtro, degradado=curvas)
        self.rejilla = geometria_rejilla(self.modelo)
        dos_d = not self.plano.es_3d
        self.dibujado.actores.update(dibujar_rejilla(self.vista, self.rejilla,
                                                     cuenta_para_camara=not self.modelo.nodos or dos_d,
                                                     plano=self.plano if dos_d else None))
        tamano = self._tamano()
        rc = self._rc()
        self.factor_deformada = None
        self._escala_diagrama = 0.0
        filtro = self.filtro
        if not self.modo_resultados:
            extra = areas = None
            if self.sistema is None and getattr(self.modelo, "losas", None):
                if self.cargas_tipo["losas"].isChecked():
                    extra = [c for _eid, c in cargas_de_losas(self.modelo, self.caso_activo(), self._cargas_losas())]
                if self.cargas_tipo["areas"].isChecked():
                    areas = cargas_de_area(self.modelo, self._resumenes(), self.caso_activo(), real,
                                           filtro.panos if filtro is not None else None)
            self.dibujado.actores.update(dibujar_cargas(self.vista, self.modelo, self.caso_activo(), tamano,
                                                        seccion_real=real, extra=extra, areas=areas,
                                                        con_barras=self.cargas_tipo["barras"].isChecked(),
                                                        filtro=filtro, capa=self._vista_actual().capa))
        elif rc is not None:
            if self.resultado_visible in DEFORMADAS and ui.DIAGRAMAS_VISIBLES:
                faltan = [eid for eid in self.modelo.elementos if eid not in rc.curvas]
                if faltan:                          # numpy puro: en otro hilo, con el anillo si tarda
                    ocupado.ejecutar(preparar_deformadas, self.modelo, rc, faltan, mensaje="Calculando la deformada…")
                actores, self.factor_deformada = dibujar_deformada(self.vista, self.modelo, rc, tamano,
                                                                   self.resultado_visible, filtro=filtro)
                self.dibujado.actores.update(actores)
            else:
                self._dibujar_diagramas(tamano)
            self.dibujado.actores.update(dibujar_reacciones(self.vista, self.modelo, rc, tamano, filtro=filtro))
        else:
            self._dibujar_diagramas(tamano)
        boton = self.botones_resultado["deformada"]
        boton.setToolTip("Deformada: total, Δx, Δy o Δz (ejes globales), con la inercia bruta Ig. Las fuerzas "
                         "internas y las reacciones van con la agrietada del concreto (0.70·Ig columnas, 0.35·Ig vigas)"
                         + (f". Ahora, ×{_factor_texto(self.factor_deformada)} el tamaño real"
                            if self.factor_deformada is not None else ""))
        if curvas:                                 # la escala vertical, debajo del cubo
            self.dibujado.actores.update(dibujar_escala_dc(self.vista))
        self.elegidos = [e for e in map(self._vigente, self.elegidos) if e is not None]
        self.resaltado = self._vigente(self.resaltado)
        self._dibujar_ejes_locales()
        self._dibujar_corte(self._corte, dibujar=False)
        self._aplicar_visibilidad(dibujar=False)
        self.marcados = [m for m in self.marcados if m[1] in self.modelo.elementos]
        self.dibujado.pintar(self.resaltado, self._pintados(), self._enlazados(), self.marcados)
        self.previsualizacion.actualizar_estilo()
        if reiniciar_camara:
            if self.plano.es_3d:
                self.vista.view_isometric()
                self.vista.reset_camera()
            else:
                self._camara_plano(encuadrar=True)
        self.vista.renderer.ResetCameraClippingRange()
        self.vista.render()

    def _barras_elegidas(self):
        """IDs de las barras elegidas (en el orden en que se eligieron)."""
        return [e[1] for e in self.elegidos if e[0] == "barra"]

    def _dibujar_diagramas(self, tamano):
        """El diagrama prendido arriba (N, V, M o T, de un caso, una combinación o la envolvente), en la vista
        que se dibuja. Con barras elegidas, solo el de ellas, con su propia escala (pedido del usuario,
        2026-12-10); sin ninguna, el de todas. Con Resultados → Diagramas apagado, ninguno."""
        self._escala_diagrama = 0.0
        visible = self.resultado_visible
        self._diagrama_de = None
        if not self.modo_resultados or not visible or visible in DEFORMADAS or not ui.DIAGRAMAS_VISIBLES:
            return
        solo = set(self._barras_elegidas()) or None
        self._diagrama_de = solo
        rc, env = self._rc(), self._env()
        if rc is not None:
            actores, self._escala_diagrama = dibujar_diagrama(self.vista, self.modelo, rc, visible, tamano,
                                                              filtro=self.filtro, solo=solo)
        elif env is not None:
            actores, self._escala_diagrama = dibujar_envolvente(self.vista, self.modelo, env, visible, tamano,
                                                                filtro=self.filtro, solo=solo)
        else:
            return
        self.dibujado.actores.update(actores)

    @_por_vista
    def _redibujar_diagramas(self):
        """Cambiaron las barras elegidas: vuelve a dibujar solo el diagrama (sin rehacer el modelo) y el corte."""
        for nombre in [n for n in self.dibujado.actores if n.startswith("diagrama") or n == "valores_resultados"]:
            self.vista.remove_actor(self.dibujado.actores.pop(nombre), render=False)
        self._dibujar_diagramas(self._tamano())
        self._aplicar_visibilidad(dibujar=False)
        self._dibujar_corte(self._corte, dibujar=False)
        self.vista.render()

    @_por_vista
    def _dibujar_corte(self, dato, dibujar=True):
        """El punto verde del corte del panel Diagrama sobre su barra (pedido del usuario): dice en qué
        barra y en qué punto se lee. dato: (ID de barra, x desde el nodo i) o None (sin corte).
        - Con un diagrama (o la envolvente): el punto en el eje y una línea verde hasta la curva (las dos
          curvas en la envolvente), con la escala del dibujo.
        - Con la deformada: el punto sobre la curva deformada, con el mismo factor.
        Solo con resultados a la vista (al editar el panel no tiene corte)."""
        self._corte = dato
        for nombre in ("corte", "corte_linea"):
            actor = self.dibujado.actores.pop(nombre, None)
            if actor is not None:
                self.vista.remove_actor(actor, render=False)
        if dato is None or not self.modo_resultados or dato[0] not in self.modelo.elementos:
            if dibujar:
                self.vista.render()
            return
        import pyvista as pv
        from interfaz.vista3d.resultados import punto_del_diagrama
        from modelo.analisis import desplazamientos_globales, envolvente_en_x, fuerzas_en_x, geometria
        eid, x = dato
        x = min(max(float(x), 0.0), geometria(self.modelo, eid)[2])
        rc, env, comp = self._rc(), self._env(), self.resultado_visible
        base, topes = punto_del_diagrama(self.modelo, eid, x, 0.0, "N", 0.0)[0], []
        if comp in DEFORMADAS and rc is not None and self.factor_deformada is not None:
            d = desplazamientos_globales(self.modelo, rc, eid, x=[x])
            delta = np.array([d["Dx"][0], d["Dy"][0], d["Dz"][0]])
            if DEFORMADAS[comp] is not None:
                solo = np.zeros(3)
                solo[DEFORMADAS[comp]] = 1.0
                delta = delta * solo
            base = base + delta * self.factor_deformada
        elif comp and comp not in DEFORMADAS and self._escala_diagrama:
            if env is not None and eid in env.barras:
                valores = envolvente_en_x(env, eid, comp, x)[:2]
            elif rc is not None:
                valores = (fuerzas_en_x(self.modelo, rc, eid, x)[comp],)
            else:
                valores = ()
            topes = [punto_del_diagrama(self.modelo, eid, x, v, comp, self._escala_diagrama)[1] for v in valores]
        comunes = dict(pickable=False, reset_camera=False, render=False)
        self.dibujado.actores["corte"] = self.vista.add_points(
            np.array([base]), color=colores.CORTE, point_size=ui.TAMANO_CORTE_PX, render_points_as_spheres=True,
            name="corte", **comunes)
        if topes:                                   # del eje a la curva (en la envolvente, a las dos)
            puntos = [base, topes[0]] if len(topes) == 1 else [topes[0], base, topes[1]]
            self.dibujado.actores["corte_linea"] = self.vista.add_mesh(
                pv.lines_from_points(np.array(puntos)), color=colores.CORTE, line_width=3, name="corte_linea",
                **comunes)
        for nombre in ("corte", "corte_linea"):
            if nombre in self.dibujado.actores:
                self.dibujado.actores[nombre].SetUseBounds(False)
        if dibujar:
            self.vista.render()

    @_por_vista
    def _dibujar_ejes_locales(self):
        """Los ejes locales x, y, z de la barra seleccionada (o de la barra de la carga elegida). Se
        rehacen al cambiar la selección y al redibujar; el menú Etiquetas los muestra u oculta.
        Sirven para leer los diagramas (N, V, M y T están en esos ejes) y las cargas en x, y, z.
        Con la deformada a la vista NO se dibujan: los desplazamientos van en ejes globales, y los
        locales (con los mismos colores) harían creer que Δx es a lo largo de la barra."""
        for nombre in ("ejes_locales", "letras_ejes_locales"):
            actor = self.dibujado.actores.pop(nombre, None)
            if actor is not None:
                self.vista.remove_actor(actor, render=False)
        elegido = self._en_3d(self.seleccion)
        if elegido is None or elegido[0] != "barra":
            return
        if self.modo_resultados and self.resultado_visible in DEFORMADAS:
            return
        actores = dibujar_ejes_locales(self.vista, self.modelo, elegido[1], self._tamano(),
                                       self.accion_seccion_real.isChecked())
        visible = self.etiquetas["ejes_locales"].isChecked()
        for actor in actores.values():
            actor.SetVisibility(visible)
        self.dibujado.actores.update(actores)

    def _relacionados(self, seleccion):
        """Lo relacionado con la selección: (mismos, enlazados).

        - nodo: mismos = sus cargas del caso activo; enlazados = su apoyo y sus barras;
        - apoyo: enlazado = su nodo;
        - barra: mismos = sus cargas; enlazados = sus nodos y los apoyos de esos nodos;
        - carga: enlazado = su nodo o su barra.
        En 3D lo enlazado va en el gris intermedio y lo seleccionado en gris oscuro. Viendo una
        combinación no hay cargas a la vista."""
        if seleccion is None:
            return [], []
        tipo, ident = seleccion
        caso = self.caso_activo()

        def cargas(clase, i):
            return [] if self.modo_combinaciones else [("carga", c) for c in self.modelo.cargas_en(clase, i, caso)]

        def apoyos(nodos):
            return [("apoyo", n) for n in nodos if any(self.modelo.nodos[n].apoyo)]

        if tipo == "nodo":
            return (cargas("nodo", ident),
                    apoyos([ident]) + [("barra", e) for e in self.modelo.elementos_conectados(ident)])
        if tipo == "apoyo":
            return [], [("nodo", ident)]
        if tipo == "barra":
            el = self.modelo.elementos[ident]
            return cargas("barra", ident), [("nodo", el.ni), ("nodo", el.nj)] + apoyos([el.ni, el.nj])
        if tipo == "losa":                             # sus paños, y las vigas en que se apoya
            losa = self.modelo.losas[ident]
            vigas = {e for p in losa.panos.values() for e in p.apoyo_a + p.apoyo_b}
            return [("pano", p) for p in losa.panos], [("barra", e) for e in sorted(vigas)]
        if tipo == "pano":                             # su losa y sus dos vigas de apoyo
            lid = self.modelo.losa_de_pano(ident)
            pano = self.modelo.losas[lid].panos[ident]
            return [], [("losa", lid)] + [("barra", e) for e in pano.apoyo_a + pano.apoyo_b]
        c = self.modelo.cargas[ident]
        return [], [("nodo", c.nodo) if hasattr(c, "nodo") else ("barra", c.barra)]

    def _en_3d(self, seleccion):
        """Qué se pinta como seleccionado en 3D: una carga elegida se ve en su nodo o su barra."""
        if seleccion is not None and seleccion[0] == "carga":
            return self._relacionados(seleccion)[1][0]
        return seleccion

    def _pintados(self):
        """Lo que se pinta como seleccionado en 3D: cada elegido (una carga, en su nodo o su barra)."""
        return [self._en_3d(e) for e in self.elegidos]

    def _enlazados(self):
        """Lo que se pinta como relacionado en 3D junto con la selección: lo de cada elegido (sin las cargas;
        de un paño, sus vigas y no toda su losa), menos lo que ya está elegido."""
        vistos, salida = set(self.elegidos), []
        for elegido in self.elegidos:
            if elegido[0] == "carga":
                continue
            for r in self._relacionados(elegido)[1]:
                if r[0] not in ("carga", "losa") and r not in vistos:
                    vistos.add(r)
                    salida.append(r)
        return salida

    @_por_vista
    def pintar(self):
        """Colores vigentes: gris; un gris intermedio lo relacionado y lo que está bajo el mouse;
        gris oscuro lo seleccionado."""
        self.dibujado.pintar(self.resaltado, self._pintados(), self._enlazados(), self.marcados)
        self.vista.render()

    def _pulso_al_dia(self):
        """El pulso corre mientras haya algo elegido (y esté prendido en Configuración → Vista)."""
        if self.elegidos and ui.PULSO_SELECCION and not self._cerrando:
            self._pulso.setInterval(ui.INTERVALO_PULSO_MS)
            if not self._pulso.isActive():
                self._fase_pulso = 0.0
                self._pulso.start()
        elif self._pulso.isActive():
            self._pulso.stop()
            self.pintar()                          # lo elegido vuelve a su gris oscuro

    def _latir(self):
        """Un cuadro del pulso: el gris de lo elegido va y viene entre el de selección y uno intermedio (solo
        cambia el color de sus celdas). No late con la ventana minimizada ni mientras se calcula algo."""
        if not self.elegidos or not ui.PULSO_SELECCION or self._cerrando:
            self._pulso_al_dia()
            return
        if self.isMinimized() or not self.isVisible() or ocupado.ocupado():
            return
        import math
        self._fase_pulso = (self._fase_pulso + ui.INTERVALO_PULSO_MS / max(ui.PERIODO_PULSO_MS, 1)) % 1.0
        t = 0.5 - 0.5 * math.cos(2 * math.pi * self._fase_pulso)       # 0 → 1 → 0, suave
        oscuro, claro = np.array(colores.rgb(colores.SELECCIONADO)), np.array(colores.rgb(colores.RESALTADO))
        rgb = np.round(oscuro + 0.6 * t * (claro - oscuro)).astype(np.uint8)
        for vista in self.vistas:
            if vista.dibujado.pulsar(rgb):
                vista.plotter.render()

    # ---------- Cambios, Deshacer y Eliminar ----------
    def antes_de_cambiar(self):
        """Lo llama todo lo que va a cambiar el modelo: guarda una copia para Deshacer."""
        self.historial.guardar(self.modelo, not self.modificado)
        self._actualizar_deshacer()

    def _actualizar_deshacer(self):
        quieto = self.sistema is not None or self.bloqueado   # un sistema no se edita, ni un modelo bloqueado
        self.accion_deshacer.setEnabled(self.historial.puede_deshacer() and not quieto)
        self.accion_rehacer.setEnabled(self.historial.puede_rehacer() and not quieto)

    def _volver(self, modelo, guardado, texto):
        """Pone una copia del historial como modelo actual."""
        self.salir_de_sistema(redibujar=False)
        self._cache = {}
        self.modelo, self.modificado = modelo, not guardado
        self._invalidar_resultados()
        self.herramienta.cancelar()
        self._actualizar_titulo()
        self._llenar_casos()
        self._llenar_combinaciones()
        self._actualizar_modo()
        self._actualizar_plano()
        self.redibujar()
        self.seleccionar_varios(self.elegidos, agregar=False)
        self._refrescar_paneles()
        self._actualizar_deshacer()
        self.mensaje(texto)
        self._actualizar_puntero()

    def deshacer(self):
        if self.bloqueado:
            self.mensaje(BLOQUEADO)
        elif self.historial.puede_deshacer():
            self._volver(*self.historial.deshacer(self.modelo, not self.modificado), "Deshecho")

    def rehacer(self):
        if self.bloqueado:
            self.mensaje(BLOQUEADO)
        elif self.historial.puede_rehacer():
            self._volver(*self.historial.rehacer(self.modelo, not self.modificado), "Rehecho")

    def eliminar(self):
        """Supr: borra lo seleccionado y lo que depende de ello:
        - un apoyo: solo el apoyo (el nodo queda libre, con sus barras);
        - un nodo: el nodo con su apoyo, sus cargas y sus barras (una barra no existe sin sus nodos);
        - una barra: la barra con sus cargas (los nodos quedan);
        - una carga: la carga."""
        if self.sistema is not None:
            self.mensaje("Un sistema de vigueta no se edita: vuelve al Modelo 3D (lista Sistema)")
            return
        if self.bloqueado:
            self.mensaje(BLOQUEADO)
            return
        if not self.elegidos:
            self.mensaje("Selecciona un nodo, un apoyo, una barra, una carga, un paño o una losa para eliminar")
            return
        # Todo lo elegido, en un solo paso de Deshacer: primero lo que depende de lo demás (cargas, apoyos,
        # paños y losas), después las barras y al final los nodos. Lo que ya se fue con otro, se salta
        orden = {"carga": 0, "apoyo": 1, "pano": 2, "losa": 3, "barra": 4, "nodo": 5}
        elegidos = sorted(self.elegidos, key=lambda e: orden.get(e[0], 9))
        self.antes_de_cambiar()
        textos_ = [t for t in (self._borrar(e) for e in elegidos if self._vigente(e) is not None) if t]
        self.seleccion = None
        if len(textos_) == 1:
            self.modelo_cambiado(textos_[0])
        else:
            self.modelo_cambiado(f"{len(textos_)} objetos eliminados")

    def _borrar(self, item):
        """Borra un objeto elegido (ver eliminar) y devuelve el aviso."""
        tipo, ident = item
        if tipo == "pano":
            lid = self.modelo.losa_de_pano(ident)
            nombre = self.modelo.losas[lid].nombre
            self.modelo.eliminar_pano(ident)
            return f"Paño {ident} de {nombre} eliminado" + ("" if lid in self.modelo.losas else " (y su losa)")
        if tipo == "losa":
            nombre = self.modelo.losas[ident].nombre
            self.modelo.eliminar_losa(ident)
            return f"{nombre} eliminada"
        if tipo == "carga":
            self.modelo.eliminar_carga(ident)
            texto = f"Carga {ident} eliminada"
        elif tipo == "apoyo":
            self.modelo.restringir(ident, *TIPOS["libre"])
            texto = f"Apoyo del nodo {ident} eliminado"
        elif tipo == "nodo":
            apoyo = any(self.modelo.nodos[ident].apoyo)
            conectadas = self.modelo.elementos_conectados(ident)
            n_cargas = len(self.modelo.cargas_en("nodo", ident)) + sum(
                len(self.modelo.cargas_en("barra", e)) for e in conectadas)
            barras = self.modelo.eliminar_nodo(ident)
            partes = (["su apoyo"] if apoyo else []) + ([_plural(len(barras), "barra")] if barras else []) + \
                     ([_plural(n_cargas, "carga")] if n_cargas else [])
            texto = f"Nodo {ident} eliminado"
            if partes:
                texto += " (con " + (", ".join(partes[:-1]) + " y " + partes[-1] if len(partes) > 1 else partes[0]) + ")"
        else:
            self.modelo.eliminar_elemento(ident)
            texto = f"Elemento {ident} eliminado (sus nodos quedan)"
        return texto

    # ---------- Editar: mover, replicar, extruir, dividir y unir (modelo/edicion.py) ----------
    def _editar(self, funcion, aviso):
        """Hace una edición del modelo: se prueba en una copia (si no sirve, se avisa y nada cambia) y se aplica
        en un paso de Deshacer. aviso: texto, o función del resultado que da el texto. Devuelve el resultado."""
        if self.sistema is not None:
            self.mensaje("Un sistema de vigueta no se edita: vuelve al Modelo 3D (lista Sistema)")
            return None
        if self.bloqueado:
            self.mensaje(BLOQUEADO)
            return None
        try:
            funcion(copy.deepcopy(self.modelo))
        except (ValueError, KeyError) as e:
            self.mensaje(f"No se pudo: {e}")
            return None
        self.antes_de_cambiar()
        resultado = funcion(self.modelo)
        self.modelo_cambiado(aviso(resultado) if callable(aviso) else aviso)
        return resultado

    def _elegidos_de(self, tipo):
        """IDs elegidos de un tipo ("nodo" cuenta también los apoyos; "pano", los paños de una losa elegida)."""
        ids = []
        for t, i in self.elegidos:
            if tipo == "nodo" and t == "apoyo":
                t = "nodo"
            if tipo == "pano" and t == "losa" and i in getattr(self.modelo, "losas", {}):
                ids += [p for p in self.modelo.losas[i].panos if p not in ids]
            elif t == tipo and i not in ids:
                ids.append(i)
        return ids

    def editar_mover(self):
        from interfaz.ventanas.edicion import pedir_mover
        from modelo import edicion as ed
        nodos = set(self._elegidos_de("nodo"))
        for e in self._elegidos_de("barra"):
            nodos |= {self.modelo.elementos[e].ni, self.modelo.elementos[e].nj}
        if not nodos:
            self.mensaje("Elige qué mover (nodos o barras)")
            return
        datos = pedir_mover(self, len(nodos))
        if datos:
            self._editar(lambda m: ed.mover(m, nodos, datos["delta"]), f"{len(nodos)} nodos movidos")

    def editar_replicar(self):
        from interfaz.ventanas.edicion import pedir_replicar
        from modelo import edicion as ed
        nodos, barras = self._elegidos_de("nodo"), self._elegidos_de("barra")
        if not nodos and not barras:
            self.mensaje("Elige qué replicar (nodos o barras)")
            return
        datos = pedir_replicar(self, [(p, self._texto_plano(p)) for p in plantas(self.modelo)], len(nodos) + len(barras))
        if not datos:
            return
        if datos["lineal"]:
            desplazamientos = [[k * c for c in datos["delta"]] for k in range(1, datos["n"] + 1)]
        else:
            todos = set(nodos) | {n for e in barras for n in (self.modelo.elementos[e].ni, self.modelo.elementos[e].nj)}
            base = min(self.modelo.nodos[n].z for n in todos)
            desplazamientos = [[0.0, 0.0, cota - base] for cota in datos["cotas"] if abs(cota - base) > 1e-9]
        if not desplazamientos:
            self.mensaje("Nada que replicar: marca un nivel distinto o pon un Δ")
            return
        hecho = self._editar(lambda m: ed.replicar(m, nodos, barras, desplazamientos, datos["apoyos"], datos["cargas"]),
                             lambda r: f"Replicado: {len(r[1])} barras y {len(r[0])} nodos nuevos")
        if hecho:
            self.seleccionar_varios([("barra", e) for e in hecho[1]] + [("nodo", n) for n in hecho[0]], agregar=False)

    def editar_extruir(self):
        from interfaz.ventanas.edicion import pedir_extruir
        from modelo import edicion as ed
        nodos = self._elegidos_de("nodo")
        if not nodos:
            self.mensaje("Elige los nodos que se extruyen")
            return
        datos = pedir_extruir(self, self.modelo, len(nodos), self.herramienta_elemento.seccion)
        if not datos:
            return
        hecho = self._editar(lambda m: ed.extruir(m, nodos, datos["delta"], datos["n"], datos["material"],
                                                   datos["seccion"]),
                             lambda r: f"Extruido: {len(r)} barras nuevas")
        if hecho:
            self.seleccionar_varios([("barra", e) for e in hecho], agregar=False)

    def editar_dividir(self):
        from interfaz.ventanas.edicion import pedir_dividir
        from modelo import edicion as ed
        barras = self._elegidos_de("barra")
        if not barras:
            self.mensaje("Elige las barras que se dividen")
            return
        datos = pedir_dividir(self, len(barras))
        if not datos:
            return

        def dividir(m):
            if datos["modo"] == "cruces":
                return ed.dividir_en_cruces(m, barras)
            partes = []
            for e in barras:
                if datos["modo"] == "partes":
                    partes += ed.dividir_en_partes(m, e, datos["n"])
                elif datos["modo"] == "distancia":
                    partes += ed.dividir(m, e, [datos["x"]])
                elif datos["modo"] == "nodos":
                    partes += ed.dividir_en_nodos(m, e)
                else:
                    partes += ed.dividir_en_ejes(m, e)
            return partes
        hecho = self._editar(dividir, lambda r: f"{len(barras)} barras divididas en {len(r)} partes")
        if hecho:
            self.seleccionar_varios([("barra", e) for e in hecho], agregar=False)

    def editar_unir(self):
        from modelo import edicion as ed
        barras = self._elegidos_de("barra")
        if len(barras) < 2:
            self.mensaje("Elige dos barras o más, en línea y consecutivas")
            return
        hecho = self._editar(lambda m: ed.unir_en_linea(m, barras),
                             lambda r: f"{len(barras)} barras unidas en {len(r)}")
        if hecho:
            if len(hecho) == len(barras):
                self.mensaje("Ninguna se pudo unir: deben estar en línea, ser consecutivas e iguales (material, "
                             "sección y α) y el nodo del medio sin otras barras, apoyo ni cargas")
            self.seleccionar_varios([("barra", e) for e in hecho], agregar=False)

    def editar_dividir_panos(self):
        from modelo import edicion as ed
        panos = self._elegidos_de("pano")
        if not panos:
            self.mensaje("Elige los paños que se dividen")
            return
        hecho = self._editar(lambda m: [p for pid in panos for p in ed.dividir_pano(m, pid)],
                             lambda r: f"{len(panos)} paños divididos en {len(r)}")
        if hecho:
            self.seleccionar_varios([("pano", p) for p in hecho], agregar=False)

    def editar_unir_panos(self):
        from modelo import edicion as ed
        panos = self._elegidos_de("pano")
        if len(panos) < 2:
            self.mensaje("Elige dos paños vecinos o más")
            return

        def unir(m):
            quedan = list(panos)
            unidos = True
            while unidos:
                unidos = False
                for i, p1 in enumerate(quedan):
                    for p2 in quedan[i + 1:]:
                        try:
                            nuevo = ed.unir_panos(m, p1, p2)
                        except (ValueError, KeyError):
                            continue
                        quedan = [p for p in quedan if p not in (p1, p2)] + [nuevo]
                        unidos = True
                        break
                    if unidos:
                        break
            if len(quedan) == len(panos):
                raise ValueError("ninguno se pudo unir: deben ser vecinos, de la misma losa y con las mismas cargas")
            return quedan
        hecho = self._editar(unir, lambda r: f"{len(panos)} paños unidos en {len(r)}")
        if hecho:
            self.seleccionar_varios([("pano", p) for p in hecho], agregar=False)

    def _asignar_seccion(self, eid, sid):
        el = self.modelo.elementos.get(eid)
        if el is None or el.seccion == sid:
            return
        if self.bloqueado:
            self.mensaje(BLOQUEADO)
            self._mostrar_propiedades(self._en_propiedades)
            return
        self.antes_de_cambiar()
        self.modelo.asignar_seccion(eid, sid)
        nombre = textos.nombre(self.modelo.secciones[sid], self.modelo) if sid is not None else "sin sección"
        self.modelo_cambiado(f"Elemento {eid}: {nombre}")

    def _editar_vigas(self, datos, texto=None):
        """Acero nuevo desde la pestaña Diseño ({ID de barra: datos de viga}): otra sección de viga (o una igual
        que ya exista) para cada una, con lo que pide su viga continua (las corridas a todos sus claros y los
        bastones de un apoyo compartido al vecino: vigas_continuas.con_continuidad), en un paso de Deshacer. No
        borra el análisis: b y h no cambian y el acero no entra en la rigidez (la inercia agrietada es 0.35Ig,
        fija), así que solo se vuelve a diseñar. Con el modelo bloqueado no se cambia (decisión del usuario,
        2026-12-10: el candado bloquea todo, también el acero)."""
        if self.sistema is not None or self._sigue_bloqueado():
            return
        datos = {e: d for e, d in datos.items() if vc._es_viga(self.modelo, e)}
        if not datos:
            return
        prueba = copy.deepcopy(self.modelo)
        try:
            todos = vc.con_continuidad(prueba, datos)
            cambiadas = vc.aplicar(prueba, todos)
        except ValueError as e:
            self.mensaje(f"No se pudo: {e}")
            self._mostrar_propiedades(self._en_propiedades)      # vuelven los valores anteriores
            return
        if not cambiadas:
            self.mensaje("El acero no cambió")
            self._mostrar_propiedades(self._en_propiedades)
            return
        self.antes_de_cambiar()
        vc.aplicar(self.modelo, vc.con_continuidad(self.modelo, datos))
        if texto is None:
            eid = next(iter(datos))
            sec = self.modelo.secciones[self.modelo.elementos[eid].seccion]
            texto = f"Elemento {eid}: {textos.nombre(sec, self.modelo)}"
            otras = [e for e in cambiadas if e != eid]
            if otras:
                texto += f" (y su viga continua: {', '.join(map(str, otras))})"
        self.modelo_cambiado(texto + ": se vuelve a diseñar", invalida=False)

    def _unir_continua(self, barras):
        """Une las vigas elegidas en una viga continua (despiece continuo) y les deja el acero como lo pide la
        continuidad. Un paso de Deshacer; no borra el análisis (el acero no entra en la rigidez)."""
        if self.sistema is not None or self._sigue_bloqueado():
            return
        prueba = copy.deepcopy(self.modelo)
        try:
            vc.unir(prueba, barras)
        except ValueError as e:
            self.mensaje(f"No se pudo unir: {e}")
            return
        self.antes_de_cambiar()
        gid, cambiadas = vc.unir(self.modelo, barras)
        orden = self.modelo.vigas_continuas[gid]
        texto = f"Viga continua {gid}: elementos {', '.join(map(str, orden))}"
        if cambiadas:
            texto += f" (acero unificado en {', '.join(map(str, cambiadas))})"
        self.modelo_cambiado(texto, invalida=False)

    def _separar_continua(self, eid):
        """Separa la viga continua de la barra eid: cada claro queda suelto, con su acero."""
        gid = vc.grupo_de(self.modelo, eid) if self.sistema is None else None
        if gid is None or self._sigue_bloqueado():
            return
        self.antes_de_cambiar()
        barras = list(self.modelo.vigas_continuas.pop(gid))
        self.modelo_cambiado(f"Viga continua {gid} separada: {', '.join(map(str, barras))} quedan sueltas",
                             invalida=False)

    def _sigue_bloqueado(self):
        """True (y lo dice) si el modelo está bloqueado: con un análisis vigente no se cambia nada, ni el acero de
        las vigas (decisión del usuario, 2026-12-10). Se desbloquea con el candado."""
        if self.bloqueado:
            self.mensaje("El modelo está bloqueado: para cambiarlo, desbloquéalo con el candado (borra los resultados)")
        return self.bloqueado

    def _buscar_armado(self, barras, barra_maxima):
        """Busca el acero más económico que resiste (modelo/armado_viga.buscar_armado) en las vigas elegidas y sus
        vigas continuas, con el anillo de carga, y lo aplica en un paso de Deshacer. Necesita los resultados (las
        demandas) y cambia el modelo: con el modelo bloqueado, busca y, antes de aplicar, pregunta si
        desbloquearlo, lo que borra los resultados (hay que volver a analizar)."""
        from modelo.armado_viga import buscar_armado
        if not self.resultados or self.sistema is not None:
            self.mensaje("Analiza (▶) primero: la búsqueda usa las demandas de las 13 combinaciones")
            return
        try:
            disenos = self._disenos_vigas()
            armados = ocupado.ejecutar(buscar_armado, self.modelo, disenos, list(barras), barra_maxima,
                                       mensaje="Buscando el acero que resiste…")
        except (ValueError, KeyError) as e:
            self.mensaje(f"No se pudo buscar: {e}")
            return
        datos = {e: d for a in armados if not a.error for e, d in a.datos.items()}
        errores = [f"{', '.join(map(str, a.barras))}: {a.error}" for a in armados if a.error]
        avisos = [x for a in armados for x in a.avisos]
        if not datos:
            self.mensaje("No se encontró un armado. " + " · ".join(errores))
            return
        prueba = copy.deepcopy(self.modelo)
        try:
            cambiaria = vc.aplicar(prueba, datos)
        except ValueError as e:
            self.mensaje(f"No se pudo aplicar el armado: {e}")
            return
        if cambiaria and self.bloqueado and not self.desbloquear():
            self.mensaje("No se aplicó el armado: el modelo sigue bloqueado")
            return
        self.antes_de_cambiar()
        cambiadas = vc.aplicar(self.modelo, datos)
        texto = (f"Acero que resiste en {len(datos)} vigas (hasta #{barra_maxima})" if cambiadas
                 else f"El acero de las {len(datos)} vigas ya era el más económico que resiste")
        if errores:
            texto += " · sin armado: " + " · ".join(errores)
        if avisos:
            texto += " · sigue sin cumplir: " + "; ".join(avisos)
        if cambiadas:
            self.modelo_cambiado(texto, invalida=False)
        else:
            self.mensaje(texto)

    def _cambiar_fragiles(self, fragiles):
        """Desde la pestaña Diseño: si las vigas sostienen elementos que se dañan (ℓn/480) o no (ℓn/240). Un
        paso de Deshacer; no borra el análisis (solo se vuelve a diseñar)."""
        if self.sistema is not None or fragiles == self.modelo.vigas_fragiles or self._sigue_bloqueado():
            return
        self.antes_de_cambiar()
        self.modelo.vigas_fragiles = bool(fragiles)
        self.modelo_cambiado("Vigas: deflexión por carga muerta ≤ ℓn/" + ("480" if fragiles else "240") +
                             " (sostienen elementos que " + ("se dañan)" if fragiles else "no se dañan)"),
                             invalida=False)

    def _editar_seccion(self, eid, valores):
        """Medidas nuevas para la sección de una barra: se usa (o crea) otra sección solo para ella."""
        if eid not in self.modelo.elementos:
            return
        if self.bloqueado:
            self.mensaje(BLOQUEADO)
            self._mostrar_propiedades(self._en_propiedades)
            return
        material, b, h, d, barra, nx, ny, fy = valores[:8]
        acero = valores[8] if len(valores) > 8 and valores[8] in self.modelo.materiales else None
        mat = self.modelo.materiales.get(material)
        error = None
        if mat is None or mat.fc is None:
            error = "La sección necesita un material de concreto (Definir → Materiales)"
        elif not 0 < d < min(b, h) / 2:
            error = "d debe ser menor que la mitad de b y de h"
        else:
            from modelo import interaccion as puente
            from modelo.estructura import Concreto
            try:
                puente.propiedades(Concreto("rectangular", mat.fc, d, barra, b, h, nx, ny, fy=fy))
            except ValueError as e:
                error = str(e)
        if error:
            self.mensaje(error)
            self._mostrar_propiedades(self._en_propiedades)      # vuelven los valores anteriores
            return
        # Los estribos de la sección que tenía siguen (con las ramas que quepan en las barras nuevas)
        actual = self.modelo.secciones.get(self.modelo.elementos[eid].seccion)
        estribos = cc.estribos_columna(actual.concreto if actual is not None else None) or None
        if estribos:
            estribos.update(ramas=max(2, min(estribos["ramas"], nx)), ramas_b=max(2, min(estribos["ramas_b"], ny)))
        prueba = copy.deepcopy(self.modelo)
        try:
            cc.buscar_o_crear_seccion(prueba, material, b, h, d, barra, nx, ny, fy, acero, estribos=estribos)
        except ValueError as e:
            self.mensaje(str(e))
            self._mostrar_propiedades(self._en_propiedades)
            return
        self.antes_de_cambiar()
        sid, nueva = cc.buscar_o_crear_seccion(self.modelo, material, b, h, d, barra, nx, ny, fy, acero,
                                               estribos=estribos)
        self.modelo.asignar_seccion(eid, sid)
        texto = f"Elemento {eid}: {textos.nombre(self.modelo.secciones[sid], self.modelo)}"
        self.modelo_cambiado(texto + (" (sección nueva)" if nueva else ""))

    # ---------- Losas: cambios desde Propiedades, Comprobaciones y el Explorador ----------
    def _cambiar_losas(self, funcion, texto):
        """Aplica funcion(modelo 3D), un cambio de una losa, con un paso de Deshacer. Se prueba antes en
        una copia: si no sirve, se avisa y nada cambia. Con un sistema de vigueta a la vista, se vuelve a
        abrir (la vigueta cambió) y, si se veían resultados, se vuelve a analizar."""
        if self.bloqueado:
            self.mensaje(BLOQUEADO)
            self._mostrar_propiedades(self._en_propiedades)
            return False
        try:
            funcion(copy.deepcopy(self._modelo_real()))
        except (ValueError, KeyError) as e:
            self.mensaje(f"No se pudo: {e}")
            self._mostrar_propiedades(self._en_propiedades)
            return False
        sistema, resultados, combos = self.sistema, self.modo_resultados, self.ver_combinaciones
        visible = self.resultado_visible or self._ultimo_resultado
        self.salir_de_sistema(redibujar=False)
        self.antes_de_cambiar()
        funcion(self.modelo)
        self.modelo_cambiado(texto)
        if sistema is not None and sistema in [tuple(d) for d in (self.selector_sistema.itemData(i)
                                                                  for i in range(self.selector_sistema.count()))
                                               if d is not None]:
            self.abrir_sistema(sistema)
            if resultados:
                self._ultimo_resultado, self.ver_combinaciones = visible, combos
                self.analizar()
        return True

    def _editar_losa(self, lid, cambios):
        """Datos de la losa desde Propiedades: n, paño de referencia, ξ, ψ o si sostiene elementos frágiles."""
        def cambiar(m):
            losa = m.losas[lid]
            for clave, valor in cambios.items():
                setattr(losa, clave, valor)
            if "n_viguetas" in cambios or "referencia" in cambios:
                ml.actualizar_seccion(m, losa)                 # s cambia: bf también
        self._cambiar_losas(cambiar, f"{self._modelo_real().losas[lid].nombre}: datos cambiados")

    def _editar_pano(self, pid, muerta, viva):
        def cambiar(m):
            pano = m.losas[m.losa_de_pano(pid)].panos[pid]
            pano.muerta, pano.viva = muerta, viva
        self._cambiar_losas(cambiar, f"Paño {pid}: cargas cambiadas")

    def _editar_vigueta(self, lid, v):
        """La vigueta nueva desde Comprobaciones: una T con esos datos y el bf que le toca por s."""
        def cambiar(m):
            losa = m.losas[lid]
            sec = m.secciones[losa.seccion]
            geos = ml.geometrias(m, losa)
            bf = ml.ala_efectiva(geos, losa, v["bw"], v["hf"])
            if bf <= v["bw"] + 1e-6:
                raise ValueError("con esa separación no queda ala: pon menos viguetas o un alma más angosta")
            sid, _nueva = cc.buscar_o_crear_seccion_T(
                m, sec.material, v["bw"], v["h"], round(bf, 6), v["hf"], 0.0, v["barra"], v["n"], sec.concreto.fy,
                acero=sec.concreto.acero, acero_estribo=sec.concreto.acero_estribo,
                barra_sup=v["barra_sup"], n_sup=v["n_sup"], rec=v["rec"], estribo=v["estribo"],
                s_estribo=v["s_estribo"])
            losa.seccion = sid
        self._cambiar_losas(cambiar, f"Vigueta de {self._modelo_real().losas[lid].nombre} cambiada")

    def _menu_losa(self, dato, posicion):
        """Clic derecho en el Explorador sobre una losa, un paño, una franja o un caso de viva."""
        tipo, valor = dato
        menu = QMenu(self)
        en_sistema = self.sistema is not None or self.bloqueado      # no se edita: sistema o modelo bloqueado
        if tipo == "franja":
            menu.addAction("Ver el sistema de vigueta", lambda: self.abrir_sistema(valor))
            menu.addAction("Nuevo caso de viva…", lambda: self._nuevo_caso_viva(*valor)).setEnabled(not en_sistema)
        elif tipo == "patron":
            lid, letra, i, auto = valor
            menu.addAction("Ver el sistema de vigueta", lambda: self.abrir_sistema((lid, letra)))
            accion = menu.addAction("Eliminar caso de viva", lambda: self._eliminar_caso_viva(lid, letra, i))
            accion.setEnabled(not auto and not en_sistema)
            if auto:
                accion.setToolTip("Los casos automáticos (§6.4.2) no se eliminan")
        elif tipo == "pano":
            lid = self._modelo_real().losa_de_pano(valor)
            menu.addAction("Hacerlo el paño de referencia (n viguetas)",
                           lambda: self._editar_losa(lid, {"referencia": valor})).setEnabled(not en_sistema)
            menu.addAction("Eliminar paño", lambda: (self.seleccionar(("pano", valor)), self.eliminar())
                           ).setEnabled(not en_sistema)
        elif tipo == "losa":
            menu.addAction("Eliminar losa", lambda: (self.seleccionar(("losa", valor)), self.eliminar())
                           ).setEnabled(not en_sistema)
        menu.exec(posicion)

    def _nuevo_caso_viva(self, lid, letra):
        """Un caso de viva propio para la franja: la viva en los claros que se marquen."""
        from interfaz.ventanas.casos_viva import pedir_claros
        principal = self._modelo_real()
        franja = next((f for f in self._resumenes().get(lid, {}).get("franjas", []) if f.letra == letra), None)
        if franja is None:
            return
        claros = pedir_claros(self, franja)
        if not claros:
            return
        existentes = ml.patrones(principal.losas[lid], franja)
        if any(tuple(c) == tuple(claros) for _n, c, _a in existentes):
            self.mensaje("Ese caso de viva ya existe")
            return
        nombre = f"Caso {len(existentes) + 1}"

        def cambiar(m):
            m.losas[lid].patrones.setdefault(franja.firma, []).append([nombre, list(claros)])
        self._cambiar_losas(cambiar, f"{franja.nombre}: {nombre} con viva en {ml.describir_claros(claros)}")

    def _eliminar_caso_viva(self, lid, letra, indice):
        principal = self._modelo_real()
        franja = next((f for f in self._resumenes().get(lid, {}).get("franjas", []) if f.letra == letra), None)
        if franja is None:
            return
        nombre, claros, auto = ml.patrones(principal.losas[lid], franja)[indice]
        if auto:
            return

        def cambiar(m):
            lista = m.losas[lid].patrones.get(franja.firma, [])
            lista[:] = [p for p in lista if tuple(p[1]) != tuple(claros)]
        self._cambiar_losas(cambiar, f"{franja.nombre}: {nombre} eliminado")

    def modelo_cambiado(self, texto, invalida=True):
        """Lo llaman las herramientas y los paneles después de cambiar el modelo.

        invalida=False: el cambio no toca los resultados de los casos (editar combinaciones, que se
        calculan sumando esos resultados); solo se rehacen las combinaciones."""
        self.modificado = True
        self.marcados = []
        self._cache = {}                           # lo calculado de las losas ya no vale
        if invalida:
            self._invalidar_resultados()
        else:
            self._combinados = {}
        self._actualizar_deshacer()
        self._actualizar_titulo()
        self._llenar_sistemas()
        self._llenar_casos()
        self._llenar_combinaciones()
        self._actualizar_modo()
        self._actualizar_plano()                   # otros ejes o niveles: la lista de la vista, al día
        self.redibujar()
        self._refrescar_paneles()
        self.mensaje(texto)
        self.actualizar_indicacion()
        self._actualizar_puntero()

    def _refrescar_paneles(self):
        """Los botones del estado vigente, el Explorador, Propiedades, Diagrama y las ventanas
        abiertas, con el modelo y las unidades vigentes."""
        self._llenar_casos()
        self._llenar_combinaciones()
        self._actualizar_modo()
        caso = None if self.modo_combinaciones else self.caso_activo()
        con_losas = self.sistema is None and getattr(self.modelo, "losas", None)
        self.explorador.actualizar(
            self.modelo, caso,
            cargas_losas=cargas_de_losas(self.modelo, caso, self._cargas_losas()) if con_losas and caso else None,
            resumenes=self._resumenes() if con_losas else None)
        self._marcar_explorador()
        self._mostrar_propiedades(self._en_propiedades)
        self.modelo_actualizado.emit()
        if self.ventana_matriz.isVisible():
            self.ventana_matriz.refrescar(self.modelo)
        self._refrescar_derivas()
        for ventana in self.diagramas:
            ventana.refrescar()

    def _refrescar_derivas(self):
        """La tabla de derivas, si está abierta, con el análisis y los datos del sismo de ahora."""
        if self.ventana_derivas.isVisible():
            self.ventana_derivas.refrescar(self.modelo, self.resultados)

    # ---------- Mouse ----------
    def _actualizar_puntero(self):
        """Recalcula dónde caería un clic: coordenadas en la barra de estado y previsualización gris."""
        if self._mouse is None or self.cubo.contiene(*self._mouse):
            cand = Candidato()
        else:
            cand = candidato(self.vista.renderer, *self._mouse, self.modelo, self.rejilla,
                             self.accion_snap.isChecked(), self.plano, self.filtro)
        self.candidato = cand
        self.coordenadas.setText(texto_coordenadas(cand, self.herramienta.inicio()))
        habia = self.previsualizacion.visible
        if self.herramienta.usa_previsualizacion:
            self.herramienta.previsualizar(cand)
        else:
            self.previsualizacion.ocultar()
        if habia or self.previsualizacion.visible:
            self.vista.render()

    def _actualizar_resaltado(self):
        """Con Seleccionar, el nodo, el apoyo o la barra bajo el mouse se ve en el gris intermedio."""
        nuevo = None
        if (self._mouse is not None and isinstance(self.herramienta, Seleccionar)
                and not self.cubo.contiene(*self._mouse)):
            nuevo = elemento_en(self.vista.renderer, self.modelo, *self._mouse, ui.TOL_SELECCION_PX,
                                self.dibujado.cajas_apoyo, self.dibujado.cajas_nudo, self.dibujado.esquinas_pano,
                                self.filtro)
        if nuevo != self.resaltado:
            self.resaltado = nuevo
            self.pintar()

    def _izquierdo_a_vtk(self, vista, x, y):
        """True si el botón izquierdo debe llegar a VTK: solo sobre el cubo de vistas (que se atiende solo).
        La cámara se mueve con el botón del medio (desplaza) y Shift + medio (gira); la Mano se quitó a pedido
        del usuario (2026-12-10)."""
        return vista.cubo is not None and vista.cubo.contiene(x, y)

    def _presionar(self, x, y):
        """Botón izquierdo presionado sobre una vista (que pasa a ser la activa)."""
        if self._evento is not None:
            self.activar_vista(self._evento)       # la vista del clic pasa a ser la activa
        self.animador.detener()                    # si la cámara estaba girando, manda el usuario
        self._pos_presion = (x, y)

    def _arrastrar(self, x, y):
        """Arrastrando con el botón izquierdo: con Seleccionar, la ventana de selección (de izquierda a
        derecha, continua: lo que queda adentro; de derecha a izquierda, discontinua: lo que toca)."""
        if self._pos_presion is None:
            return
        x0, y0 = self._pos_presion
        rect = self._vista_actual().rectangulo
        lejos = abs(x - x0) > ui.TOL_CLIC_PX or abs(y - y0) > ui.TOL_CLIC_PX
        if lejos and isinstance(self.herramienta, Seleccionar) and not self.accion_medir.isChecked():
            rect.mostrar(x0, y0, x, y, cruce=x < x0)
            self.vista.render()
        elif rect.visible:
            rect.ocultar()
            self.vista.render()

    def _soltar(self, x, y):
        """Se soltó el botón izquierdo: un clic (casi sin moverse) o el final de la ventana de selección."""
        if self._pos_presion is None:
            return
        x0, y0 = self._pos_presion
        self._pos_presion = None
        rect = self._vista_actual().rectangulo
        if rect.visible:
            rect.ocultar()
            self.vista.render()
            cruce = x < x0
            items = en_rectangulo(self.vista.renderer, self.modelo, x0, y0, x, y, cruce=cruce,
                                  esquinas_pano=self.dibujado.esquinas_pano, filtro=self.filtro)
            antes = len(self.elegidos)
            self.seleccionar_varios(items + self._en_otros_niveles(items))
            nuevos = len(self.elegidos) - antes
            self.mensaje(f"{'Cruce' if cruce else 'Ventana'}: {nuevos} más ({len(self.elegidos)} elegidos)"
                         if items else f"{'Cruce' if cruce else 'Ventana'}: nada")
            self._al_mover_a(x, y)
            return
        if abs(x - x0) > ui.TOL_CLIC_PX or abs(y - y0) > ui.TOL_CLIC_PX:
            return                                 # un arrastre con otra herramienta: no es un clic
        self._clic(x, y)

    def _al_mover_a(self, x, y):
        """El mouse está en (x, y): resaltado, snap y coordenadas (después de soltar una ventana)."""
        self._mouse = (x, y)
        self._actualizar_resaltado()
        self._actualizar_puntero()

    def _al_mover(self, *_):
        if self._pos_presion is not None:          # arrastrando para rotar: no se recalcula nada
            return
        self._mouse = self.vista.iren.get_event_position()
        if self.accion_medir.isChecked():
            if not self.cubo.contiene(*self._mouse):
                self.medicion.mover(*self._mouse)
            return
        self._actualizar_resaltado()               # el cubo se resalta solo (filtra los eventos de la vista)
        self._actualizar_puntero()

    def _al_salir(self, *_):
        self._mouse = None
        self._actualizar_resaltado()
        self._actualizar_puntero()

    def _clic(self, x, y):
        if self.cubo.contiene(x, y):               # clic en la zona del cubo: lo atiende el propio cubo
            return
        if self.accion_medir.isChecked():          # midiendo: el clic pone un punto de la medición
            self.medicion.clic(x, y)
            return
        self._mouse = (x, y)
        self._actualizar_puntero()
        self.herramienta.clic(x, y, self.candidato)
        self.actualizar_indicacion()
        self._actualizar_puntero()

    # ---------- Selección ----------
    def seleccionar(self, seleccion):
        """Selecciona solo un ("nodo", id), ("apoyo", id), ("barra", id) o ("carga", id) (reemplaza lo
        elegido): gris oscuro en 3D (con lo relacionado en un gris más tenue), marcado en el explorador con
        todo lo relacionado y sus datos en Propiedades. None quita la selección."""
        self.seleccion = self._vigente(seleccion)
        self._seleccion_cambiada()

    def otras_cotas(self):
        """En planta, con Todos o Similares (barra de abajo): las cotas de los otros niveles donde también va lo que
        se dibuja o se elige (sin la Base, el nivel más bajo). En 3D y en elevación, ninguna."""
        plano = self.vista_activa.plano
        modo = self.selector_niveles.currentData() if hasattr(self, "selector_niveles") else "uno"
        if plano.tipo != "planta" or modo == "uno":
            return []
        ejes = self.modelo.ejes
        niveles = sorted(ejes.niveles, key=lambda n: n.cota)
        actual = ejes.nivel_en(plano.valor)
        if modo == "todos":
            otros = niveles[1:]
        else:
            otros = ejes.similares(actual) if actual is not None else []
        return [n.cota for n in otros if abs(n.cota - plano.valor) > 1e-9 and n is not niveles[0]]

    def _en_otros_niveles(self, items):
        """Lo mismo que items (nodos y barras de la planta) en los otros niveles (otras_cotas), si existe."""
        m, extra = self.modelo, []
        for cota in self.otras_cotas():
            mapa = {}

            def igual(nid):
                if nid not in mapa:
                    x, y, _z = m.nodos[nid].coords
                    mapa[nid] = m.nodo_en(x, y, cota)
                return mapa[nid]
            for tipo, ident in items:
                if tipo == "nodo" and igual(ident) is not None:
                    extra.append(("nodo", igual(ident)))
                elif tipo == "barra" and ident in m.elementos:
                    el = m.elementos[ident]
                    a, b = igual(el.ni), igual(el.nj)
                    otra = m.elemento_entre(a, b) if a is not None and b is not None else None
                    if otra is not None:
                        extra.append(("barra", otra))
        return extra

    def alternar(self, item):
        """Selección aditiva, como ETABS: un clic agrega lo que no estaba y quita lo que ya estaba elegido (en
        planta con Todos o Similares, también lo mismo en esos niveles)."""
        item = self._vigente(item)
        if item is None:
            return
        grupo = [item] + self._en_otros_niveles([item])
        if item in self.elegidos:
            self.elegidos = [e for e in self.elegidos if e not in grupo]
        else:
            self.elegidos += [e for e in grupo if e not in self.elegidos]
        self._seleccion_cambiada()

    def seleccionar_varios(self, items, agregar=True):
        """Agrega varios a la selección (la ventana, el menú Seleccionar) o, con agregar=False, la reemplaza.
        Lo que ya estaba elegido queda (no se alterna)."""
        nuevos = list(self.elegidos) if agregar else []
        for item in items:
            item = self._vigente(item)
            if item is not None and item not in nuevos:
                nuevos.append(item)
        self.elegidos = nuevos
        self._seleccion_cambiada()

    def _seleccion_cambiada(self):
        """Lo elegido cambió: 3D, Explorador, Propiedades, Diagrama y el pulso. Con un diagrama a la vista, si
        cambiaron las barras elegidas, se dibuja el de ellas (o el de todas, sin ninguna)."""
        self.marcados = []                         # una selección nueva quita lo marcado por una sección
        if (self.modo_resultados and self.resultado_visible and self.resultado_visible not in DEFORMADAS
                and ui.DIAGRAMAS_VISIBLES and (set(self._barras_elegidas()) or None) != self._diagrama_de):
            self._redibujar_diagramas()
        self._dibujar_ejes_locales()
        self.pintar()
        self._marcar_explorador()
        self._mostrar_propiedades(self.seleccion)
        self._pulso_al_dia()

    def _marcar_explorador(self):
        """En el Explorador: las filas de todo lo elegido y, con uno solo, lo relacionado con él."""
        principal = self.seleccion
        mismos, enlazados = self._relacionados(principal)
        if len(self.elegidos) > 1:
            mismos, enlazados = [e for e in self.elegidos if e != principal] + list(mismos), []
        self.explorador.marcar(principal, mismos, enlazados)

    # ---------- Archivo ----------
    def _actualizar_titulo(self):
        nombre = self.ruta.name if self.ruta else "Sin título"
        self.setWindowTitle(f"{ui.NOMBRE_PROGRAMA} — {nombre}{'*' if self.modificado else ''}")

    def _carpeta(self):
        return str(self.ruta.parent) if self.ruta else str(Path.home())

    def _confirmar_descartar(self):
        """True si se puede seguir: no hay cambios, se guardaron o el usuario los descarta."""
        if not self.modificado:
            return True
        respuesta = QMessageBox.question(
            self, "Cambios sin guardar", "El modelo tiene cambios sin guardar. ¿Quieres guardarlos?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if respuesta == QMessageBox.Save:
            return self.guardar()
        return respuesta == QMessageBox.Discard

    def nuevo(self, modelo=None):
        """Un modelo vacío (con el acero de refuerzo Grado 60) o, si se da, ese modelo como "Sin título" (la
        copia de un ejemplo). False si el usuario canceló."""
        if not self._confirmar_descartar():
            return False
        if modelo is None:
            modelo = Modelo()
            cc.acero_por_defecto(modelo)           # el acero de refuerzo Grado 60 viene por defecto
            modelo.ejes = ejes_por_defecto()       # y los ejes y niveles de Configuración → Ejes
        self._cargar(modelo, None, {})
        return True

    def abrir(self, ruta=None, copia=False, padre=None):
        """Abre un modelo (sin ruta, la pide). Con copia=True entra como "Sin título": Guardar pregunta dónde y
        el original no cambia. padre es la ventana de los avisos (la pantalla de inicio, si se abre desde ahí).
        True si se abrió."""
        padre = padre or self
        if not self._confirmar_descartar():
            return False
        if ruta is None:
            ruta, _ = QFileDialog.getOpenFileName(padre, "Abrir modelo", self._carpeta(), "Modelos (*.json)")
            if not ruta:
                return False
        try:
            modelo, vista = archivo.abrir(ruta)
        except (OSError, ValueError) as e:
            QMessageBox.warning(padre, "Abrir", f"No se pudo abrir {Path(ruta).name}:\n\n{e}")
            return False
        self._cargar(modelo, None if copia else Path(ruta), vista)
        if not copia:
            self.archivo_usado.emit(str(ruta), True)
        return True

    def guardar(self):
        return self._escribir(self.ruta) if self.ruta else self.guardar_como()

    def guardar_como(self, ruta=None):
        if ruta is None:
            sugerido = str(self.ruta) if self.ruta else str(Path(self._carpeta()) / "modelo.json")
            ruta, _ = QFileDialog.getSaveFileName(self, "Guardar modelo como", sugerido, "Modelos (*.json)")
            if not ruta:
                return False
        ruta = Path(ruta)
        if ruta.suffix.lower() != ".json":
            ruta = ruta.with_name(ruta.name + ".json")
        return self._escribir(ruta)

    def _escribir(self, ruta):
        try:
            archivo.guardar(self._modelo_real(), ruta)        # el modelo 3D, aunque se vea un sistema
        except OSError as e:
            QMessageBox.warning(self, "Guardar", f"No se pudo guardar {Path(ruta).name}:\n\n{e}")
            return False
        anterior = self.ruta
        self.ruta = Path(ruta)
        self.modificado = False
        self.historial.marcar_sin_guardar()       # solo el estado actual coincide con el archivo
        self._actualizar_titulo()
        self.mensaje(f"Guardado en {self.ruta.name}")
        self.archivo_usado.emit(str(self.ruta), anterior != self.ruta)   # con otro nombre cuenta como abierto
        return True

    # ---------- Pantalla de inicio ----------
    def conectar_inicio(self, recientes):
        """La ventana trabaja con la pantalla de inicio (interfaz/aplicacion.py): Archivo → Cerrar vuelve a
        ella y Abrir reciente usa su lista de recientes."""
        self.recientes = recientes
        self.accion_cerrar.setEnabled(True)
        self.menu_recientes.setEnabled(True)

    def cerrar_modelo(self):
        """Archivo → Cerrar (Ctrl+W): pregunta si guardar, deja la ventana con un modelo vacío y vuelve a la
        pantalla de inicio. False si no hay pantalla de inicio o el usuario canceló."""
        if not self.accion_cerrar.isEnabled() or not self._confirmar_descartar():
            return False
        for dialogo in self._dialogos_definir.values():   # Materiales y Secciones son ventanas aparte
            dialogo.close()
        self._guardar_preferencias()               # cómo quedó la vista
        m = Modelo()
        cc.acero_por_defecto(m)
        m.ejes = ejes_por_defecto()
        self._cargar(m, None, {})
        self.al_inicio.emit()
        return True

    def _llenar_recientes(self):
        """Archivo → Abrir reciente: los últimos abiertos (con su ruta en el tooltip)."""
        self.menu_recientes.clear()
        lista = self.recientes.ultimos(ui.RECIENTES_EN_MENU) if self.recientes is not None else []
        for i, r in enumerate(lista, 1):
            nombre = r.nombre.replace("&", "&&")             # & marcaría un atajo
            accion = self.menu_recientes.addAction(f"&{i}  {nombre}" if i < 10 else f"{i}  {nombre}")
            accion.setToolTip(r.ruta)
            accion.triggered.connect(lambda *_, ruta=r.ruta: self.abrir(ruta))
        if not lista:
            self.menu_recientes.addAction("No hay proyectos recientes").setEnabled(False)

    def _cargar(self, modelo, ruta, vista):
        """Pone otro modelo en la ventana (Nuevo o Abrir). Un modelo sin ejes (un ejemplo armado en código)
        los toma de sus nodos o, si está vacío, los de un modelo nuevo; eso no cuenta como un cambio."""
        _completar_ejes(modelo)
        self.salir_de_sistema(redibujar=False)
        for vista in [v for v in self._ranuras if v is not None]:
            with self._en(vista):
                if not self.plano.es_3d:           # otro modelo: se empieza en la vista 3D
                    self.plano = TRES_D
                    self._estilo_de_vista(True)
                self._camara_3d, self._ultimo_plano = None, {}
                vista.ver = Visibilidad()          # otro modelo: se ve todo
        self.explorador.reiniciar()                # otro modelo: el explorador empieza con todo cerrado
        self._cache = {}
        self.modelo, self.ruta, self.modificado = modelo, ruta, False
        self.ver_combinaciones = False
        self._ultimo_resultado = "deformada"
        self._invalidar_resultados()
        self._llenar_casos()
        self._llenar_combinaciones()
        self.historial.vaciar()
        self._actualizar_deshacer()
        self._llenar_sistemas()
        for _, herramienta in self._herramientas:
            herramienta.reiniciar()
        self.seleccion = self.resaltado = self._en_propiedades = None
        self.ventana_matriz.close()
        self.ventana_derivas.close()
        for ventana in list(self.diagramas):
            ventana.close()
        self._actualizar_modo()
        self._llenar_planos()
        self.redibujar(reiniciar_camara=True)
        self._refrescar_paneles()
        self._actualizar_titulo()
        self.actualizar_indicacion()
        self._actualizar_puntero()

    # ---------- Configuración ----------
    def abrir_configuracion(self):
        """El diálogo aplica cada cambio en el momento; aquí solo se abre."""
        DialogoConfiguracion(self).exec()

    def aplicar_configuracion(self):
        """Toma los valores vigentes de configuracion/ (lo llama el diálogo en cada cambio)."""
        aplicar_tema(QApplication.instance())
        for barra in (self.herramientas, self.barra_definir):
            barra.setIconSize(QSize(ui.TAMANO_ICONO, ui.TAMANO_ICONO))
        for boton in self.botones_resultado.values():
            boton.setIconSize(QSize(ui.TAMANO_ICONO, ui.TAMANO_ICONO))
        inferior = QSize(ui.TAMANO_ICONO_INFERIOR, ui.TAMANO_ICONO_INFERIOR)
        self.barra_inferior.setIconSize(inferior)
        for boton in (self.boton_etiquetas, self.boton_cargas, self.boton_rejilla, self.boton_resultados):
            boton.setIconSize(inferior)
        self._poner_estado_vista()                 # después de Restablecer o Importar, las casillas como ui.*
        for vista in self.vistas:
            vista.cubo.actualizar_colores()
        if ui.DISTRIBUCION_VISTAS != self.distribucion:
            self.poner_distribucion(ui.DISTRIBUCION_VISTAS, guardar=False)
        self._ajustar_esquinas()
        self._llenar_planos()                      # la lista de la vista, con las coordenadas en las unidades nuevas
        self.propiedades.actualizar_unidades()     # campos a medias (cargas, formularios) en las nuevas
        self.redibujar()
        self._refrescar_paneles()
        self.actualizar_indicacion()
        self._actualizar_puntero()
        for barra in (self.herramientas, self.barra_definir, self.barra_inferior):
            barra.update()                         # los íconos se vuelven a pintar con su color

    # ---------- Ventana ----------
    def _ajustar_esquinas(self):
        """Cubo arriba a la derecha y ejes abajo a la izquierda, en cada vista: cuadrados y con el mismo
        margen."""
        for vista in self.vistas:
            vista.ajustar_esquinas()

    def showEvent(self, evento):
        super().showEvent(evento)
        QTimer.singleShot(0, self._ajustar_y_dibujar)

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        if self.vista_activa.cubo is not None:
            QTimer.singleShot(0, self._ajustar_y_dibujar)   # después de que la vista tome su tamaño

    def _ajustar_y_dibujar(self):
        for vista in self.vistas:
            vista.ajustar_y_dibujar()

    def closeEvent(self, evento):
        if not self._confirmar_descartar():
            evento.ignore()
            return
        self._cerrando = True
        self._guardar_preferencias()               # cómo quedó la vista (por si quedó algo pendiente)
        for ventana in list(self.diagramas):
            ventana.close()
        self.ventana_matriz.close()
        self.ventana_derivas.close()
        self.propiedades.interaccion.cerrar()      # la vista 3D de la pestaña Interacción, si se creó
        for vista in [v for v in self._ranuras if v is not None]:   # el giro se detiene, el cubo se apaga
            vista.cerrar()                                             # y se libera el 3D
        super().closeEvent(evento)
