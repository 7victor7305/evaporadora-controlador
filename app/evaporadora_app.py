"""
Controlador de la evaporadora (aplicación principal).

Uso:
    app\\.venv\\Scripts\\python app\\evaporadora_app.py

Busca automáticamente el Arduino con el firmware "evaporadora" en los puertos USB.
"""
import sys

from PySide6 import QtWidgets

from evaporadora.ventana_principal import VentanaPrincipal


def main():
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("Evaporadora")
    ventana = VentanaPrincipal()
    ventana.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
