"""frameS. Desde la raíz:
    python main.py                  la pantalla de inicio (recientes, ejemplos y aprendizaje)
    python main.py archivo.json     abre ese modelo directamente
El acceso directo del escritorio (python -m scripts.acceso_directo) hace lo mismo con pythonw, sin terminal: los
errores salen entonces en un cuadro y quedan en %APPDATA%\\Analisis3D\\registro.txt (interfaz/errores.py).
"""
import sys

from PySide6.QtWidgets import QApplication

from configuracion import interfaz as ui
from configuracion import preferencias
from configuracion.formato import configurar
from interfaz import errores
from interfaz.tema import aplicar_tema, icono_programa


def main():
    errores.preparar(preferencias.ARCHIVO.parent)   # primero: sin terminal, sys.stdout es None y configurar() fallaría
    preferencias.cargar()                 # cambios del usuario encima de la personalización base
    configurar()
    if sys.platform == "win32":           # su ícono y su botón en la barra de tareas, no los de Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ui.ID_APLICACION)
    app = QApplication(sys.argv)
    app.setWindowIcon(icono_programa())   # todas las ventanas y los diálogos
    aplicar_tema(app)                     # interfaz en blanco y negro
    from interfaz.aplicacion import Aplicacion   # aquí y no arriba: la pantalla de inicio sale antes que el 3D
    aplicacion = Aplicacion()
    aplicacion.iniciar(sys.argv[1] if len(sys.argv) > 1 else None)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
