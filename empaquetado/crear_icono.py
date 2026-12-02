r"""
Dibuja el icono del programa (un matraz con el termómetro en rojo) y lo guarda
en app/recursos/icono.ico y icono.png. Solo hace falta ejecutarlo si se quiere
cambiar el icono:   app\.venv\Scripts\python empaquetado\crear_icono.py
"""
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

DESTINO = Path(__file__).resolve().parent.parent / "app" / "recursos"


def dibujar(lado: int) -> QtGui.QImage:
    img = QtGui.QImage(lado, lado, QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.scale(lado / 256, lado / 256)
    # Fondo redondeado azul oscuro
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QColor("#1f3a5f"))
    p.drawRoundedRect(8, 8, 240, 240, 48, 48)
    # Bombilla (círculo amarillo) con rayos
    p.setBrush(QtGui.QColor("#ffcc33"))
    p.drawEllipse(QtCore.QPointF(110, 110), 58, 58)
    p.setBrush(QtGui.QColor("#e0e0e0"))
    p.drawRect(88, 160, 44, 30)
    # Termómetro rojo a la derecha
    p.setBrush(QtGui.QColor("white"))
    p.drawRoundedRect(176, 40, 36, 150, 18, 18)
    p.drawEllipse(QtCore.QPointF(194, 196), 30, 30)
    p.setBrush(QtGui.QColor("#d62728"))
    p.drawRoundedRect(186, 90, 16, 100, 8, 8)
    p.drawEllipse(QtCore.QPointF(194, 196), 21, 21)
    p.end()
    return img


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    DESTINO.mkdir(parents=True, exist_ok=True)
    dibujar(256).save(str(DESTINO / "icono.png"))
    dibujar(256).save(str(DESTINO / "icono.ico"))
    print("Icono guardado en", DESTINO)
