"""frameS. Desde la raíz:
    python main.py                  la pantalla de inicio (recientes, ejemplos y aprendizaje)
    python main.py archivo.json     abre ese modelo directamente
"""
import sys

from PySide6.QtWidgets import QApplication

from configuracion import preferencias
from configuracion.formato import configurar
from interfaz.tema import aplicar_tema, cargar_fuentes


def main():
    preferencias.cargar()                 # cambios del usuario encima de la personalización base
    configurar()
    app = QApplication(sys.argv)
    aplicar_tema(app)                     # interfaz en blanco y negro
    cargar_fuentes()                      # Outfit, solo para el nombre del programa
    from interfaz.aplicacion import Aplicacion   # aquí y no arriba: la pantalla de inicio sale antes que el 3D
    aplicacion = Aplicacion()
    aplicacion.iniciar(sys.argv[1] if len(sys.argv) > 1 else None)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
