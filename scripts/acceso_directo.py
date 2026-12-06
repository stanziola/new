"""El acceso directo de frameS, en el escritorio y en el menú Inicio. Desde la raíz:
    python -m scripts.acceso_directo            crea (o rehace) frameS.lnk en los dos lugares
    python -m scripts.acceso_directo --quitar   los borra

El acceso directo corre pythonw.exe (el mismo Python, pero sin terminal) con main.py, en la carpeta del proyecto.
Así abre siempre el código de hoy: no hay nada que reconstruir después de cada cambio, como pasaría con un .exe.
Arrastrar un .json sobre el ícono lo abre (main.py lo recibe como argumento). Sin terminal, los errores salen en
un cuadro y quedan en %APPDATA%\\Analisis3D\\registro.txt (interfaz/errores.py).
Lleva el ícono interfaz/logo/frameS.ico y el mismo AppUserModelID que main.py (ui.ID_APLICACION): sin eso, la
barra de tareas mostraría el ícono de Python, juntaría frameS con cualquier otro programa de Python y, anclado,
el ícono de la barra y la ventana abierta serían dos botones distintos.
Si se mueve la carpeta del proyecto o se cambia de Python (otra versión, otro entorno), se vuelve a correr.
Necesita pywin32 (requirements.txt).
"""
import argparse
import sys
from pathlib import Path

from configuracion import interfaz as ui

RAIZ = Path(__file__).resolve().parent.parent
NOMBRE = "frameS.lnk"
DESCRIPCION = "frameS: análisis y diseño estructural 3D"


def datos_acceso(raiz, python):
    """Lo que lleva el acceso directo, sin crear nada (así se puede probar). python es el ejecutable con que se
    corre este script: el acceso usa el pythonw.exe de su misma carpeta (la de un entorno virtual, si es uno)."""
    raiz = Path(raiz)
    return {"destino": Path(python).with_name("pythonw.exe"),
            "argumentos": f'"{raiz / "main.py"}"',              # entre comillas: la ruta puede tener espacios
            "carpeta": raiz,
            "icono": raiz / "interfaz" / "logo" / "frameS.ico",
            "descripcion": DESCRIPCION,
            "id": ui.ID_APLICACION}


def carpetas():
    """El escritorio y la carpeta Programas del menú Inicio, como las da Windows: con OneDrive, el escritorio
    está dentro de OneDrive (por eso no se arma la ruta a mano)."""
    from win32com.shell import shell
    return [Path(shell.SHGetKnownFolderPath(shell.FOLDERID_Desktop)),
            Path(shell.SHGetKnownFolderPath(shell.FOLDERID_Programs))]


def crear(ruta, datos):
    """Escribe el acceso directo ruta (.lnk) con los datos de datos_acceso."""
    import pythoncom
    from win32com.propsys import propsys, pscon
    from win32com.shell import shell

    enlace = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                        shell.IID_IShellLink)
    enlace.SetPath(str(datos["destino"]))
    enlace.SetArguments(datos["argumentos"])
    enlace.SetWorkingDirectory(str(datos["carpeta"]))
    enlace.SetIconLocation(str(datos["icono"]), 0)
    enlace.SetDescription(datos["descripcion"])
    propiedades = enlace.QueryInterface(propsys.IID_IPropertyStore)       # System.AppUserModel.ID
    propiedades.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(datos["id"], pythoncom.VT_LPWSTR))
    propiedades.Commit()
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    enlace.QueryInterface(pythoncom.IID_IPersistFile).Save(str(ruta), 0)


def refrescar():
    """Avisa a Windows que cambiaron íconos: si no, el escritorio puede seguir mostrando el de antes."""
    from win32com.shell import shell, shellcon
    shell.SHChangeNotify(shellcon.SHCNE_ASSOCCHANGED, shellcon.SHCNF_IDLIST, None, None)


def main():
    parser = argparse.ArgumentParser(description="Crea o quita el acceso directo de frameS (escritorio e Inicio).")
    parser.add_argument("--quitar", action="store_true", help="borrar los accesos directos")
    argumentos = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.platform != "win32":
        sys.exit("El acceso directo es para Windows.")
    datos = datos_acceso(RAIZ, sys.executable)
    if not argumentos.quitar:
        if not datos["destino"].exists():
            sys.exit(f"No se encontró {datos['destino']} (el Python sin terminal).")
        if not datos["icono"].exists():
            sys.exit(f"No se encontró {datos['icono']}: genéralo con python -m scripts.logo")
    for carpeta in carpetas():
        ruta = carpeta / NOMBRE
        if argumentos.quitar:
            if ruta.exists():
                ruta.unlink()
                print("Borrado:", ruta)
        else:
            crear(ruta, datos)
            print("✓", ruta)
    refrescar()
    if not argumentos.quitar:
        print(f"Abre {datos['destino'].name} \"{RAIZ / 'main.py'}\", sin terminal.")


if __name__ == "__main__":
    main()
