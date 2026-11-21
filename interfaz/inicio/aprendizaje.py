"""Aprendizaje: el plan de estudio y las notas de normas, leídos dentro del programa.

En esta PC los .md no tienen un programa asociado (Windows preguntaría con qué abrirlos), así que se muestran
con LectorMarkdown: Qt convierte el Markdown (títulos, listas, tablas, negritas, código y enlaces) en texto con
formato. Los enlaces a otro .md se abren en el mismo lector; los de la web, en el navegador; cualquier otro
archivo (un PDF de docs/codigos/), con su programa de Windows.
"""
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QTextCursor, QTextFrameFormat, QTextTable
from PySide6.QtWidgets import QFrame, QTextBrowser, QTextEdit

from configuracion import colores
from configuracion import interfaz as ui

DOCS = Path(__file__).resolve().parents[2] / "docs"


def documentos():
    """El plan de estudio, el índice de normas y las notas de las etapas (las que existan)."""
    rutas = [DOCS / "plan_de_estudio.md", DOCS / "normas" / "indice.md", *sorted((DOCS / "normas").glob("etapa*.md"))]
    return [r for r in rutas if r.is_file()]


def titulo(ruta):
    """El primer título ("# ...") del archivo; si no tiene, su nombre."""
    try:
        with open(ruta, encoding="utf-8") as f:
            for linea in f:
                if linea.startswith("# "):
                    return linea[2:].strip()
    except OSError:
        pass
    return Path(ruta).stem


def titulo_corto(ruta):
    """El título sin lo que va entre paréntesis, para la tarjeta: "Etapa 7: Sismo (cargas…)" -> "Etapa 7: Sismo"."""
    return titulo(ruta).split(" (")[0]


class LectorMarkdown(QTextBrowser):
    """Muestra un .md con formato. Emite abierto(título) cada vez que abre un documento."""
    abierto = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("lector_inicio")
        self.setFrameShape(QFrame.NoFrame)
        self.setOpenLinks(False)                   # los enlaces los decide _enlace
        self.anchorClicked.connect(self._enlace)
        self.setLineWrapMode(QTextEdit.FixedPixelWidth)
        self.setLineWrapColumnOrWidth(ui.ANCHO_LECTURA_PX)
        fuente = QFont(self.font())
        fuente.setPixelSize(ui.TAMANO_TEXTO_INICIO_PX)
        self.document().setDefaultFont(fuente)
        self.ruta = None

    def abrir(self, ruta):
        self.ruta = Path(ruta)
        try:
            texto = self.ruta.read_text(encoding="utf-8")
        except OSError as e:
            texto = f"No se pudo leer {self.ruta.name}:\n\n{e}"
        self.setMarkdown(texto)                    # Markdown de GitHub (con tablas); el cursor vuelve al principio
        self._bordes_de_tablas()
        self.moveCursor(QTextCursor.Start)         # y la vista también, aunque antes se hubiera leído más abajo
        self.abierto.emit(titulo(self.ruta))

    def _bordes_de_tablas(self):
        """Las tablas del Markdown, con líneas grises finas entre celdas (sin esto, Qt las deja sin bordes)."""
        for marco in self.document().rootFrame().childFrames():
            if isinstance(marco, QTextTable):
                formato = marco.format()
                formato.setBorder(1)
                formato.setBorderStyle(QTextFrameFormat.BorderStyle_Solid)   # no "en relieve", como Qt por defecto
                formato.setBorderBrush(QColor(colores.INTERFAZ_ACTIVO_BORDE))
                formato.setBorderCollapse(True)
                formato.setCellSpacing(0)
                formato.setCellPadding(4)
                marco.setFormat(formato)

    def _enlace(self, url):
        if url.scheme() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)
            return
        camino = url.path(QUrl.FullyDecoded)
        if not camino:                             # un ancla del mismo documento ("#seccion")
            if url.fragment():
                self.scrollToAnchor(url.fragment())
            return
        base = self.ruta.parent if self.ruta else DOCS
        destino = (base / camino).resolve()
        if destino.suffix.lower() == ".md" and destino.is_file():
            self.abrir(destino)
        elif destino.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(destino)))
