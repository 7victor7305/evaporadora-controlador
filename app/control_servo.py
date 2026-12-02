"""
Control del shutter de la evaporadora (Fase 2).

Uso:
    app\\.venv\\Scripts\\python app\\control_servo.py

Busca automáticamente el Arduino con el firmware "evaporadora" en los puertos USB.
"""
import sys

from PySide6 import QtWidgets

from evaporadora.ventana_servo import VentanaServo


def main():
    app = QtWidgets.QApplication(sys.argv)
    ventana = VentanaServo()
    ventana.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
