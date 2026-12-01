"""Una vista del modelo (VistaModelo): el dibujo 3D con su cámara, su plano y lo que tiene dibujado.

La ventana puede tener varias (en mosaico, como ETABS) y una es la **activa**: la del último clic, sobre la
que actúan los botones 3D, Planta y Elevación, la lista del plano, ▲ ▼, Encuadre y la barra de comandos.
El modelo, la selección, las herramientas, los resultados y los paneles son de la ventana (uno solo para
todas las vistas); cada vista tiene lo suyo:
- el QtInteractor de PyVista (plotter), con depth peeling y los ejes X, Y, Z de la esquina;
- el cubo de vistas, el animador de la cámara, la previsualización gris y la medición (Medir);
- el plano que mira (3D, una planta o una elevación) y su filtro (lo que se ve y se elige en él), lo dibujado
  (ModeloDibujado) y la rejilla de los ejes;
- la cámara 3D guardada al pasar a planta o elevación y el último plano visto de cada tipo;
- dónde está el mouse y dónde se presionó el botón.

Los eventos del mouse llegan a la ventana con la vista de donde vienen (ventana._en_evento): así un clic en
una vista elige con su cámara y su plano, aunque no sea la activa (y la vuelve activa).
"""
from PySide6.QtCore import QEvent, QTimer
from PySide6.QtWidgets import QFrame, QVBoxLayout
from pyvistaqt import QtInteractor

from configuracion import colores
from configuracion import interfaz as ui
from interfaz.vista3d.camara import AnimadorCamara
from interfaz.vista3d.cubo import CuboVistas, viewport_esquina
from interfaz.vista3d.dibujo import ModeloDibujado, Previsualizacion
from interfaz.vista3d.medicion import Medicion
from interfaz.vista3d.planos import TRES_D


class VistaModelo(QFrame):
    """Una vista del modelo. ventana: la Ventana (recibe los eventos del mouse y las teclas)."""

    def __init__(self, ventana, parent=None):
        super().__init__(parent)
        self.ventana = ventana
        self.setObjectName("vista_modelo")
        self.setProperty("activa", False)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.setSpacing(0)
        # Tres luces blancas: los grises se ven grises (las de pyvista por defecto los tiñen)
        self.plotter = QtInteractor(self, lighting="three lights")
        capa.addWidget(self.plotter)
        # Transparencia bien ordenada (depth peeling). Sin esto VTK dibuja lo translúcido sin ordenar:
        # con 1 % de transparencia el acero y las caras interiores de los nudos aparecían de golpe
        try:
            self.plotter.enable_depth_peeling(number_of_peels=6, occlusion_ratio=0.0)
        except Exception:                          # tarjetas que no lo soportan: se ve igual, menos preciso
            pass
        # Ejes X (rojo), Y (verde) y Z (azul) abajo a la izquierda: los mismos colores de los ejes
        # locales x, y, z de la barra seleccionada
        self.plotter.add_axes(x_color=colores.EJE_X, y_color=colores.EJE_Y, z_color=colores.EJE_Z)
        self.animador = AnimadorCamara(self.plotter)   # giro suave de la cámara (cubo y Encuadre)
        self.previsualizacion = Previsualizacion(self.plotter)
        self.medicion = Medicion(ventana)
        self.cubo = None                           # se crea después del primer dibujo (crear_cubo)

        self.plano = TRES_D                        # planos.Plano que se ve
        self.filtro = None                         # lo que se ve en él (planos.Filtro; None en 3D: todo)
        self.dibujado = ModeloDibujado()
        self.rejilla = None                        # la geometría de los ejes (se rehace en cada redibujar)
        self.camara_3d = None                      # la cámara 3D, guardada al pasar a planta o elevación
        self.ultimo_plano = {}                     # tipo -> (eje, valor) del último plano visto de ese tipo
        self.pos_presion = None                    # dónde se presionó el botón izquierdo
        self.mouse = None                          # última posición del mouse sobre la vista

        self._conectar()
        self.plotter.installEventFilter(self)

    def _conectar(self):
        """Los eventos del mouse de VTK van a la ventana, con esta vista."""
        v, iren = self.ventana, self.plotter.iren
        iren.add_observer("LeftButtonPressEvent", lambda *_: v._en_evento(self, v._al_presionar))
        self.registrar_soltar()
        # Si el usuario desplaza o hace zoom a mitad de un giro, manda el usuario
        for evento in ("MiddleButtonPressEvent", "RightButtonPressEvent",
                       "MouseWheelForwardEvent", "MouseWheelBackwardEvent"):
            iren.add_observer(evento, lambda *_: self.animador.detener())
        iren.add_observer("MouseMoveEvent", lambda *_: v._en_evento(self, v._al_mover))
        iren.add_observer("LeaveEvent", lambda *_: v._en_evento(self, v._al_salir))

    def registrar_soltar(self):
        """PyVista (0.49) registra el "soltar" del botón izquierdo en el estilo de la cámara, no en el
        interactor: al cambiar de estilo (planta, elevación) hay que volver a registrarlo."""
        v = self.ventana
        self.plotter.iren.add_observer("LeftButtonReleaseEvent", lambda *_: v._en_evento(self, v._al_soltar))
        self.pos_presion = None

    def crear_cubo(self):
        self.cubo = CuboVistas(self.plotter, self.animador)

    def posicion_evento(self):
        return self.plotter.iren.get_event_position()

    # ---------- Tamaño y esquinas ----------
    def ajustar_esquinas(self):
        """Cubo arriba a la derecha y ejes abajo a la izquierda: cuadrados y con el mismo margen."""
        if self.plotter.ren_win is None:
            return
        ancho, alto = self.plotter.ren_win.GetSize()
        if ancho <= 0 or alto <= 0:
            return
        if self.cubo is not None:
            self.cubo.ajustar_tamano()
        ejes = self.plotter.renderer.axes_widget
        if ejes is not None:
            ejes.SetViewport(*viewport_esquina(ancho, alto, ui.EJES_TAMANO, "abajo_izquierda"))

    def ajustar_y_dibujar(self):
        if not self.ventana._cerrando and self.plotter.ren_win is not None:
            self.ajustar_esquinas()
            self.plotter.render()

    def eventFilter(self, objeto, evento):
        if objeto is self.plotter:
            if evento.type() == QEvent.Resize and self.cubo is not None:
                # La vista cambió de tamaño (la ventana, o un panel que se ensancha): el cubo y los ejes
                # vuelven a quedar cuadrados, después de que la vista tome su tamaño
                QTimer.singleShot(0, self.ajustar_y_dibujar)
            elif evento.type() == QEvent.KeyPress and self.ventana._tecla_en_vista(evento):
                return True
        return super().eventFilter(objeto, evento)

    def cerrar(self):
        """Antes de cerrar la ventana: el giro se detiene, el cubo se apaga y se libera la vista 3D."""
        self.animador.detener()
        if self.cubo is not None:
            self.cubo.apagar()
        self.plotter.close()
