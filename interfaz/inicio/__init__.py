"""Pantalla de inicio de frameS: el concepto de la de Civil 3D, con la estética del programa (grises).

- pantalla.py: la ventana (barra lateral con el nombre, Abrir… ▾, Nuevo ▾ y las secciones Recientes, Ejemplos y
  Aprendizaje). No sabe nada de la ventana del modelo: pide abrir o crear con señales (interfaz/aplicacion.py
  las atiende).
- recientes.py: la lista de proyectos recientes (Python puro, sin Qt), guardada junto a las preferencias.
- tarjetas.py: las tarjetas con Modelo/Vista de Qt (los datos, el filtro que ordena y busca, y el delegado que
  las pinta: la previsualización y solo el nombre), en cuadrícula o en lista.
- previsualizar.py: el 3D limpio de cada modelo, dibujado en otro proceso, sin pantalla ni Qt.
- miniaturas.py: leer esas imágenes y lanzar ese proceso (Generador) cuando faltan o el archivo cambió.
- ejemplos.py: el catálogo de modelos de ejemplo (se abren como copia).
- aprendizaje.py: el plan de estudio y las notas de normas, con un lector de Markdown.
"""
