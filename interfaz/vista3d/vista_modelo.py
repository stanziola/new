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

El mouse (decisión del usuario, noviembre de 2026, como en Civil 3D y ETABS):
- botón izquierdo: lo atiende la ventana (no VTK): un clic es de la herramienta y, con Seleccionar, arrastrar
  dibuja la ventana de selección (de izquierda a derecha, lo que queda entero adentro; de derecha a
  izquierda, lo que toca). Solo con la herramienta **Mano** (o sobre el cubo) el arrastre llega a VTK y gira
  (en planta y en elevación, desplaza);
- botón del medio: desplaza; **Shift + medio** gira (en planta y elevación también desplaza); la rueda acerca;
  el derecho acerca arrastrando.
"""
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout
from pyvistaqt import QtInteractor
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
from vtkmodules.vtkRenderingCore import vtkActor2D, vtkPolyDataMapper2D

from configuracion import colores
from configuracion import interfaz as ui
from interfaz.vista3d.camara import AnimadorCamara
from interfaz.vista3d.cubo import CuboVistas, viewport_esquina
from interfaz.vista3d.dibujo import ModeloDibujado, Previsualizacion
from interfaz.vista3d.medicion import Medicion
from interfaz.vista3d.planos import TRES_D, Visibilidad

LARGO_TRAZO_PX, HUECO_TRAZO_PX = 6, 4      # la línea discontinua de la selección por cruce


class Rectangulo:
    """El rectángulo de la selección con ventana, en píxeles de la vista: borde continuo (ventana, de izquierda
    a derecha) o discontinuo (cruce, de derecha a izquierda) y un relleno gris translúcido. Son actores 2D."""

    def __init__(self, renderer):
        self.renderer = renderer
        self.relleno, self._datos_relleno = self._actor()
        self.borde, self._datos_borde = self._actor()
        self.visible = False

    def _actor(self):
        datos = vtkPolyData()
        mapper = vtkPolyDataMapper2D()
        mapper.SetInputData(datos)
        actor = vtkActor2D()
        actor.SetMapper(mapper)
        actor.SetVisibility(False)
        actor.SetPickable(False)
        self.renderer.AddViewProp(actor)
        return actor, datos

    def mostrar(self, x0, y0, x1, y1, cruce):
        color = [c / 255 for c in colores.rgb(colores.SELECCIONADO)]
        esquinas = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        puntos = vtkPoints()
        for x, y in esquinas:
            puntos.InsertNextPoint(x, y, 0)
        caras = vtkCellArray()
        caras.InsertNextCell(4, list(range(4)))
        self._datos_relleno.SetPoints(puntos)
        self._datos_relleno.SetPolys(caras)
        self._datos_relleno.Modified()
        prop = self.relleno.GetProperty()
        prop.SetColor(color)
        prop.SetOpacity(ui.OPACIDAD_VENTANA_SELECCION)
        # El borde: los cuatro lados enteros o en trazos
        puntos, lineas = vtkPoints(), vtkCellArray()
        for (ax, ay), (bx, by) in zip(esquinas, esquinas[1:] + esquinas[:1]):
            largo = max(abs(bx - ax), abs(by - ay))
            tramos = [(0.0, 1.0)]
            if cruce and largo > 0:
                paso = LARGO_TRAZO_PX + HUECO_TRAZO_PX
                tramos = [(t / largo, min(t + LARGO_TRAZO_PX, largo) / largo) for t in range(0, int(largo), paso)]
            for t0, t1 in tramos:
                i = puntos.InsertNextPoint(ax + (bx - ax) * t0, ay + (by - ay) * t0, 0)
                j = puntos.InsertNextPoint(ax + (bx - ax) * t1, ay + (by - ay) * t1, 0)
                lineas.InsertNextCell(2, [i, j])
        self._datos_borde.SetPoints(puntos)
        self._datos_borde.SetLines(lineas)
        self._datos_borde.Modified()
        prop = self.borde.GetProperty()
        prop.SetColor(color)
        prop.SetLineWidth(1)
        self.relleno.SetVisibility(True)
        self.borde.SetVisibility(True)
        self.visible = True

    def ocultar(self):
        self.relleno.SetVisibility(False)
        self.borde.SetVisibility(False)
        self.visible = False


class VistaModelo(QFrame):
    """Una vista del modelo. ventana: la Ventana (recibe los eventos del mouse y las teclas)."""

    def __init__(self, ventana, parent=None):
        super().__init__(parent)
        self.ventana = ventana
        self.setObjectName("vista_modelo")
        self.setProperty("activa", False)
        self.setProperty("mosaico", False)
        capa = QVBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.setSpacing(0)
        self._capa = capa
        # El título ("3D", "Planta · Nivel 1"): solo con varias vistas (Ver → Ventanas)
        self.titulo = QLabel("3D")
        self.titulo.setObjectName("titulo_vista")
        self.titulo.hide()
        capa.addWidget(self.titulo)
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
        self.ver = Visibilidad()                   # Ver → Mostrar: lo que se ve en esta vista
        self.pos_presion = None                    # dónde se presionó el botón izquierdo (lo atiende la ventana)
        self.mouse = None                          # última posición del mouse sobre la vista
        self.rectangulo = Rectangulo(self.plotter.renderer)   # la ventana de selección
        # La capa de encima (decisión del usuario, diciembre de 2026): un renderer en la capa 1 que comparte la
        # cámara; lo que va ahí (la carga a lo largo de una columna) se ve a través del concreto
        from vtkmodules.vtkRenderingCore import vtkRenderer
        self.capa = vtkRenderer()
        self.capa.SetLayer(1)
        self.capa.InteractiveOff()
        self.capa.SetActiveCamera(self.plotter.renderer.GetActiveCamera())
        ventana_vtk = self.plotter.ren_win
        ventana_vtk.SetNumberOfLayers(max(2, ventana_vtk.GetNumberOfLayers()))
        ventana_vtk.AddRenderer(self.capa)
        self._izquierdo = False                    # el botón izquierdo está presionado y lo atiende la ventana

        self.poner_estilo(True)
        self._conectar()
        self.plotter.installEventFilter(self)

    def _conectar(self):
        """El movimiento del mouse (para resaltar y el snap) llega por VTK; el botón izquierdo, por Qt
        (eventFilter)."""
        v, iren = self.ventana, self.plotter.iren
        # Si el usuario gira, desplaza o hace zoom a mitad de un giro animado, manda el usuario
        for evento in ("LeftButtonPressEvent", "MiddleButtonPressEvent", "RightButtonPressEvent",
                       "MouseWheelForwardEvent", "MouseWheelBackwardEvent"):
            iren.add_observer(evento, lambda *_: self.animador.detener())
        iren.add_observer("MouseMoveEvent", lambda *_: v._en_evento(self, v._al_mover))
        iren.add_observer("LeaveEvent", lambda *_: v._en_evento(self, v._al_salir))

    def poner_estilo(self, tres_d):
        """Qué hace cada botón en VTK. El izquierdo solo le llega con la Mano (o sobre el cubo): en 3D gira (con
        Shift desplaza), en planta y elevación desplaza. El del medio desplaza y, con Shift, gira en 3D. El
        derecho acerca. En planta y elevación nada gira; la cámara es paralela."""
        p = self.plotter
        if tres_d:
            p.disable_parallel_projection()
            p.enable_custom_trackball_style(left="rotate", shift_left="pan", control_left="spin", middle="pan",
                                            shift_middle="rotate", control_middle="pan", right="dolly",
                                            shift_right="dolly", control_right="dolly")
        else:
            p.enable_parallel_projection()
            p.enable_custom_trackball_style(left="pan", shift_left="pan", control_left="pan", middle="pan",
                                            shift_middle="pan", control_middle="pan", right="dolly",
                                            shift_right="dolly", control_right="dolly")
        self.pos_presion = None
        if self.cubo is not None:
            self.cubo.mostrar(tres_d)

    def poner_mosaico(self, mosaico, activa):
        """Con varias vistas: borde (oscuro en la activa) y título. Con una sola, nada alrededor."""
        self.setProperty("mosaico", bool(mosaico))
        self.setProperty("activa", bool(activa))
        self._capa.setContentsMargins(*((2, 2, 2, 2) if mosaico else (0, 0, 0, 0)))
        self.titulo.setVisible(bool(mosaico))
        self.style().unpolish(self)
        self.style().polish(self)
        self.titulo.style().unpolish(self.titulo)
        self.titulo.style().polish(self.titulo)

    def poner_titulo(self, texto):
        self.titulo.setText(texto)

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

    def _pixeles(self, evento):
        """Posición del evento en píxeles de VTK: el eje y hacia arriba y en píxeles del dispositivo (la
        misma conversión que hace pyvistaqt antes de pasarle el evento a VTK)."""
        escala = self.plotter.devicePixelRatioF()
        p = evento.position()
        return round(p.x() * escala), round((self.plotter.height() - p.y() - 1) * escala)

    def _boton_izquierdo(self, evento):
        """El botón izquierdo: lo atiende la ventana (clic y ventana de selección) y VTK no lo ve; salvo con
        la Mano o sobre el cubo, que giran la cámara. True si se usó."""
        v, tipo = self.ventana, evento.type()
        if tipo in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and evento.button() == Qt.LeftButton:
            x, y = self._pixeles(evento)
            if v._izquierdo_a_vtk(self, x, y):
                return False
            self._izquierdo = True
            self.plotter.setFocus()                # las teclas (números, Esc) siguen llegando a la vista
            v._en_evento(self, lambda: v._presionar(x, y))
            return True
        if tipo == QEvent.MouseMove and self._izquierdo:
            x, y = self._pixeles(evento)
            v._en_evento(self, lambda: v._arrastrar(x, y))
            return True
        if tipo == QEvent.MouseButtonRelease and evento.button() == Qt.LeftButton and self._izquierdo:
            self._izquierdo = False
            x, y = self._pixeles(evento)
            v._en_evento(self, lambda: v._soltar(x, y))
            return True
        return False

    def eventFilter(self, objeto, evento):
        if objeto is self.plotter:
            if self._boton_izquierdo(evento):
                return True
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
