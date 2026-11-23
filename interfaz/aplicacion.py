"""El coordinador de las dos ventanas del programa: la pantalla de inicio y la del modelo.

Ninguna de las dos conoce a la otra (así cada una se entiende y se prueba sola): la pantalla de inicio pide
abrir o crear con señales, y la del modelo avisa cuando se abrió o se guardó un archivo, o cuando se quiere
volver al inicio (Archivo → Cerrar). Aplicacion escucha esas señales y hace el resto:
- crea la ventana del modelo la primera vez que hace falta y después la reutiliza (crear la vista 3D tarda);
- pasa de una ventana a la otra (la nueva se muestra antes de esconder la anterior: no se ve el escritorio);
- lleva la lista de recientes: al abrir o guardar, el archivo va a la lista y su previsualización se dibuja en
  segundo plano, mientras se trabaja en el 3D (la pantalla de inicio la pide; ver inicio/miniaturas.py).
Arranque rápido: la pantalla de inicio sale antes de cargar PyVista (1.6 s, y unos 11 s la primera vez después de
prender la PC). Mientras se elige, un hilo lo importa en segundo plano; al abrir un proyecto se espera a que
termine (con el cursor de espera) y recién entonces se importa la ventana del modelo, en el hilo principal.
"""
import shutil
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from interfaz.inicio.pantalla import PantallaInicio
from interfaz.inicio.recientes import Recientes
from interfaz.ocupado import ejecutar


def _precargar():
    """Importa lo que más tarda (PyVista y su vista para Qt). Si algo falla aquí, volverá a fallar (con su
    mensaje) al crear la ventana del modelo."""
    try:
        import pyvista  # noqa: F401
        import pyvistaqt  # noqa: F401
    except Exception:
        pass


class Aplicacion(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.recientes = Recientes().cargar()
        # Las capturas de la vista de la primera versión (con números y rejilla): ya no se usan
        shutil.rmtree(self.recientes.archivo.parent / "miniaturas", ignore_errors=True)
        self.inicio = PantallaInicio(self.recientes)
        self.inicio.abrir_pedido.connect(self.abrir)
        self.inicio.ejemplo_pedido.connect(self.abrir_ejemplo)
        self.inicio.nuevo_pedido.connect(self.nuevo)
        self.inicio.cerrada.connect(self._al_cerrar_inicio)
        self.ventana = None
        self._precarga = None

    def iniciar(self, ruta=None):
        """Con una ruta (python main.py archivo.json) abre ese archivo; si no, o si no se pudo, la pantalla de
        inicio, y el 3D se prepara mientras tanto."""
        if ruta and self.abrir(ruta):
            return
        self.mostrar_inicio()
        self._precarga = threading.Thread(target=_precargar, name="precarga del 3D", daemon=True)
        self._precarga.start()

    # ---------- Las dos ventanas ----------
    def _la_ventana(self):
        """La ventana del modelo (se crea la primera vez). Si PyVista todavía se está cargando, se espera con
        el anillo de carga al centro de la pantalla de inicio (interfaz/ocupado.py)."""
        if self.ventana is None:
            if self._precarga is not None and self._precarga.is_alive():
                ejecutar(self._precarga.join, mensaje="Abriendo el 3D…", indicador=self.inicio.indicador)
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                from interfaz.ventana import Ventana
                self.ventana = Ventana()
            finally:
                QApplication.restoreOverrideCursor()
                self.inicio.indicador.ocultar()
            self.ventana.conectar_inicio(self.recientes)
            self.ventana.archivo_usado.connect(self._archivo_usado)
            self.ventana.al_inicio.connect(self.mostrar_inicio)
        return self.ventana

    def _pasar(self, mostrar, ocultar):
        """Muestra una ventana (maximizada, o del tamaño de la otra si esa no lo estaba) y luego esconde la otra."""
        if ocultar is not None and ocultar.isVisible() and not ocultar.isMaximized():
            mostrar.setGeometry(ocultar.geometry())
            mostrar.showNormal()
        else:
            mostrar.showMaximized()
        mostrar.raise_()
        mostrar.activateWindow()
        if ocultar is not None:
            ocultar.hide()

    def mostrar_inicio(self):
        self.inicio.refrescar()
        self._pasar(self.inicio, self.ventana)

    def _mostrar_modelo(self):
        self._pasar(self.ventana, self.inicio)

    def _al_cerrar_inicio(self):
        """Se cerró el programa desde la pantalla de inicio: la vista 3D (escondida) también se cierra bien."""
        if self.ventana is not None:
            self.ventana.close()

    # ---------- Lo que pide la pantalla de inicio ----------
    def abrir(self, ruta, copia=False):
        """Abre un proyecto (de Recientes, de Abrir… o de la línea de comandos). True si se abrió."""
        ruta = Path(ruta)
        if not ruta.is_file():
            self._no_encontrado(ruta)
            return False
        ventana = self._la_ventana()
        if not ventana.abrir(ruta, copia=copia, padre=self.inicio):
            return False
        self._mostrar_modelo()
        return True

    def abrir_ejemplo(self, ejemplo):
        """Un ejemplo, siempre como copia ("Sin título")."""
        try:
            modelo = ejemplo.cargar()
        except (OSError, ValueError) as e:
            QMessageBox.warning(self.inicio, "Ejemplos", f"No se pudo abrir {ejemplo.nombre}:\n\n{e}")
            return False
        ventana = self._la_ventana()
        if not ventana.nuevo(modelo):
            return False
        self._mostrar_modelo()
        return True

    def nuevo(self):
        ventana = self._la_ventana()
        if ventana.nuevo():
            self._mostrar_modelo()

    def _no_encontrado(self, ruta):
        if self.recientes.buscar(ruta) is None:
            QMessageBox.warning(self.inicio, "Abrir", f"No se encontró el archivo:\n{ruta}")
            return
        respuesta = QMessageBox.question(
            self.inicio, "Abrir", f"No se encontró {ruta.name}:\n{ruta}\n\nSe movió, se renombró o se borró. "
            "¿Quitarlo de la lista de recientes?", QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if respuesta == QMessageBox.Yes:
            self.recientes.quitar(ruta)
            self.inicio.refrescar()

    # ---------- Lo que avisa la ventana del modelo ----------
    def _archivo_usado(self, ruta, abierto):
        """Se abrió o se guardó un archivo: va a Recientes (primero, si se abrió o se guardó con otro nombre) y la
        pantalla de inicio, escondida, pide su previsualización (si falta o el archivo cambió): se dibuja en otro
        proceso mientras se sigue trabajando, y al volver al inicio ya está."""
        if abierto or self.recientes.buscar(ruta) is None:
            self.recientes.registrar(ruta)
        self.inicio.refrescar()
