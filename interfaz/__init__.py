"""Interfaz gráfica (PySide6 + PyVista). Solo muestra y recibe: no hace cálculos de ingeniería.

- aplicacion.py: coordina las dos ventanas (la pantalla de inicio y la del modelo); main.py la arranca.
- inicio/: la pantalla de inicio (Recientes, Ejemplos y Aprendizaje), con el concepto de la de Civil 3D.
- fuentes/: Outfit, la letra del nombre del programa (frameS), con su licencia.
- ventana.py: la ventana del modelo, que une todo.
- tema.py, iconos.py: aspecto (grises) e íconos propios.
- herramientas.py: lo que hace un clic (Seleccionar, Nodo, Elemento, Asignar sección, Apoyo, cargas...).
- historial.py: Deshacer y Rehacer.
- textos.py: textos de cargas y resultados, y los nombres de materiales y secciones en las unidades vigentes.
- vista3d/: el dibujo 3D (con los nudos, el acero de columnas y vigas y los ejes locales), las cargas, los resultados y las reacciones, el
  cubo de vistas, la cámara, la rejilla y la selección.
- paneles/: el Explorador, Propiedades (con la pestaña Interacción), el panel Diagrama y sus piezas
  (formularios, árboles, título, CampoNumero).
- ventanas/: ventanas aparte (Configuración, Materiales y Secciones, Casos y Combinaciones, matriz K,
  diagramas de interacción).
"""
