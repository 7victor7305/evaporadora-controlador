"""
Controlador de la evaporadora (aplicación principal).

Uso desde el código:
    app\\.venv\\Scripts\\python app\\evaporadora_app.py
Empaquetado como .exe: ver empaquetado\\LEEME.md

Busca automáticamente el Arduino con el firmware "evaporadora" en los puertos USB.
"""
import datetime as dt
import sys
import traceback
from pathlib import Path

from PySide6 import QtGui, QtWidgets

from evaporadora.rutas import VERSION_APP, carpeta_usuario
from evaporadora.ventana_principal import VentanaPrincipal


def carpeta_recursos() -> Path:
    """Carpeta del icono: dentro del paquete del .exe o junto a este archivo."""
    base = getattr(sys, "_MEIPASS", None)
    return (Path(base) if base else Path(__file__).resolve().parent) / "recursos"


def avisar_error(tipo, valor, rastro):
    """Si algo falla sin controlar: se guarda en errores.log y se avisa en
    pantalla (el .exe no tiene consola donde ver el error)."""
    texto = "".join(traceback.format_exception(tipo, valor, rastro))
    log = carpeta_usuario() / "errores.log"
    try:
        with log.open("a", encoding="utf-8") as f:
            f.write(f"\n=== {dt.datetime.now():%Y-%m-%d %H:%M:%S}  v{VERSION_APP} ===\n{texto}")
    except OSError:
        pass
    sys.__stderr__ and sys.__stderr__.write(texto)
    if QtWidgets.QApplication.instance():
        QtWidgets.QMessageBox.critical(
            None, "Evaporadora — error",
            f"Ha ocurrido un error inesperado:\n\n{valor}\n\n"
            f"El detalle se ha guardado en:\n{log}")


def main():
    sys.excepthook = avisar_error
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("Evaporadora")
    app.setApplicationVersion(VERSION_APP)
    icono = carpeta_recursos() / "icono.png"
    if icono.exists():
        app.setWindowIcon(QtGui.QIcon(str(icono)))
    ventana = VentanaPrincipal()
    ventana.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
