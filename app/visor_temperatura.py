"""
Visor rápido de temperatura (herramienta de pruebas de la Fase 1).

Abre el puerto serie del Arduino, lee las líneas "T,<termopar>,<placa>" y
muestra la temperatura en grande y en una gráfica en directo.
Opcionalmente guarda las lecturas en un CSV para analizarlas después.

Uso:
    app\\.venv\\Scripts\\python app\\visor_temperatura.py COM8 [archivo.csv]

No es la aplicación final (eso es la Fase 4): solo sirve para probar el sensor.
"""
import sys
import time

import pyqtgraph as pg
import serial
from PySide6 import QtCore, QtGui, QtWidgets

PUERTO = sys.argv[1] if len(sys.argv) > 1 else "COM8"
ARCHIVO_CSV = sys.argv[2] if len(sys.argv) > 2 else None
PUNTOS_GRAFICA = 240          # 60 s a 4 lecturas por segundo


class Visor(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Temperatura del termopar — {PUERTO}")
        self.resize(720, 460)

        # Número grande de la temperatura del termopar
        self.etiqueta = QtWidgets.QLabel("-- °C")
        self.etiqueta.setAlignment(QtCore.Qt.AlignCenter)
        fuente = QtGui.QFont()
        fuente.setPointSize(48)
        fuente.setBold(True)
        self.etiqueta.setFont(fuente)

        # Línea secundaria: temperatura de la placa y estado
        self.estado = QtWidgets.QLabel("Conectando…")
        self.estado.setAlignment(QtCore.Qt.AlignCenter)

        # Gráfica en directo
        self.grafica = pg.PlotWidget()
        self.grafica.setBackground("w")
        self.grafica.showGrid(x=True, y=True, alpha=0.3)
        self.grafica.setLabel("left", "Temperatura", units="°C")
        self.grafica.setLabel("bottom", "Tiempo", units="s")
        self.curva = self.grafica.plot(pen=pg.mkPen("#d62728", width=2))

        capa = QtWidgets.QVBoxLayout(self)
        capa.addWidget(self.etiqueta)
        capa.addWidget(self.estado)
        capa.addWidget(self.grafica, stretch=1)

        self.tiempos, self.temps = [], []
        self.t0 = time.time()
        self.csv = open(ARCHIVO_CSV, "w", encoding="utf-8") if ARCHIVO_CSV else None
        if self.csv:
            self.csv.write("t_s,termopar_C,placa_C\n")

        # Abrimos el puerto (el UNO se reinicia al abrirlo y tarda ~2 s)
        try:
            self.puerto = serial.Serial(PUERTO, 115200, timeout=0)
        except serial.SerialException as e:
            self.puerto = None
            self.estado.setText(f"No se pudo abrir {PUERTO}: {e}")
        self.buffer = b""

        # Leemos el puerto cada 50 ms sin bloquear la interfaz
        self.temporizador = QtCore.QTimer(self)
        self.temporizador.timeout.connect(self.leer_puerto)
        self.temporizador.start(50)

    def leer_puerto(self):
        if not self.puerto:
            return
        try:
            self.buffer += self.puerto.read(self.puerto.in_waiting or 1)
        except serial.SerialException as e:
            self.estado.setText(f"Error de puerto: {e}")
            return
        while b"\n" in self.buffer:
            linea, self.buffer = self.buffer.split(b"\n", 1)
            self.procesar(linea.decode(errors="replace").strip())

    def procesar(self, linea):
        if linea.startswith("ERR"):
            self.estado.setText(f"⚠ {linea}")
            return
        if not linea.startswith("T,"):
            return  # comentarios "# ..." u otras líneas
        try:
            _, termopar, placa = linea.split(",")
            termopar, placa = float(termopar), float(placa)
        except ValueError:
            return
        t = time.time() - self.t0
        self.etiqueta.setText(f"{termopar:.2f} °C")
        self.estado.setText(f"Placa (unión fría): {placa:.2f} °C   ·   t = {t:.0f} s")
        self.tiempos.append(t)
        self.temps.append(termopar)
        self.curva.setData(self.tiempos[-PUNTOS_GRAFICA:], self.temps[-PUNTOS_GRAFICA:])
        if self.csv:
            self.csv.write(f"{t:.2f},{termopar:.2f},{placa:.2f}\n")
            self.csv.flush()

    def closeEvent(self, evento):
        if self.puerto:
            self.puerto.close()
        if self.csv:
            self.csv.close()
        super().closeEvent(evento)


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    ventana = Visor()
    ventana.show()
    sys.exit(app.exec())
