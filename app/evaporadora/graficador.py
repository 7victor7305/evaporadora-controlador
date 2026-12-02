"""
Graficador: abre un .dat y pinta la temperatura frente al tiempo, con un
color para shutter ABIERTO y otro para CERRADO. Las notas manuales
(intensidad, presión...) aparecen como líneas verticales.

A la izquierda se listan los .dat de la carpeta de datos (doble clic para
abrir); también se puede abrir cualquier otro con «Abrir archivo…».
"""
import math
from pathlib import Path

import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from .sesion import leer_dat

COLOR_ABIERTO = "#2ca02c"
COLOR_CERRADO = "#d62728"
COLOR_OTRO = "#ff7f0e"     # moviéndose / desconocido


class VentanaGraficador(QtWidgets.QMainWindow):
    def __init__(self, carpeta_datos: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Graficador — Evaporadora")
        self.resize(1000, 620)
        self.carpeta = Path(carpeta_datos)

        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        capa = QtWidgets.QHBoxLayout(central)

        # --- Lista de archivos ---
        izquierda = QtWidgets.QVBoxLayout()
        izquierda.addWidget(QtWidgets.QLabel("Sesiones guardadas:"))
        self.lista = QtWidgets.QListWidget()
        self.lista.itemDoubleClicked.connect(
            lambda item: self.abrir(self.carpeta / item.text()))
        izquierda.addWidget(self.lista, stretch=1)
        btn_actualizar = QtWidgets.QPushButton("Actualizar lista")
        btn_actualizar.clicked.connect(self.actualizar_lista)
        btn_abrir = QtWidgets.QPushButton("Abrir archivo…")
        btn_abrir.clicked.connect(self._elegir_archivo)
        izquierda.addWidget(btn_actualizar)
        izquierda.addWidget(btn_abrir)
        capa.addLayout(izquierda, stretch=1)

        # --- Gráfica ---
        derecha = QtWidgets.QVBoxLayout()
        self.lbl_info = QtWidgets.QLabel("Elige una sesión (doble clic).")
        self.lbl_info.setWordWrap(True)
        derecha.addWidget(self.lbl_info)
        self.grafica = pg.PlotWidget()
        self.grafica.setBackground("w")
        self.grafica.showGrid(x=True, y=True, alpha=0.3)
        self.grafica.setLabel("left", "Temperatura del termopar", units="°C")
        self.grafica.setLabel("bottom", "Tiempo de sesión", units="s")
        self.grafica.addLegend()
        derecha.addWidget(self.grafica, stretch=1)
        capa.addLayout(derecha, stretch=4)

        self.actualizar_lista()

    def actualizar_lista(self):
        self.lista.clear()
        if self.carpeta.is_dir():
            archivos = sorted(self.carpeta.glob("*.dat"), key=lambda p: p.stat().st_mtime,
                              reverse=True)
            for a in archivos:
                self.lista.addItem(a.name)

    def _elegir_archivo(self):
        ruta, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Abrir sesión", str(self.carpeta), "Sesiones (*.dat);;Todos (*)")
        if ruta:
            self.abrir(Path(ruta))

    def abrir(self, ruta: Path):
        try:
            meta, puntos, notas = leer_dat(ruta)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "Graficador", f"No se pudo abrir {ruta}:\n{e}")
            return
        self.mostrar(puntos, notas, meta.get("sesion", ruta.stem), meta)

    def mostrar(self, puntos, notas, titulo, meta=None):
        """Pinta una lista de puntos (también sirve para la sesión en curso)."""
        self.grafica.clear()
        self.grafica.setTitle(titulo)
        grupos = {"ABIERTO": ([], [], COLOR_ABIERTO, "Shutter abierto"),
                  "CERRADO": ([], [], COLOR_CERRADO, "Shutter cerrado"),
                  "OTRO": ([], [], COLOR_OTRO, "Moviéndose / desconocido")}
        validos = [p for p in puntos if not math.isnan(p.termopar)]
        for p in validos:
            clave = p.shutter if p.shutter in ("ABIERTO", "CERRADO") else "OTRO"
            grupos[clave][0].append(p.t)
            grupos[clave][1].append(p.termopar)
        # Línea fina gris con todos los puntos, para ver la evolución
        if validos:
            self.grafica.plot([p.t for p in validos], [p.termopar for p in validos],
                              pen=pg.mkPen("#bbbbbb", width=1))
        for xs, ys, color, nombre in grupos.values():
            if xs:
                self.grafica.plot(xs, ys, pen=None, symbol="o", symbolSize=5,
                                  symbolBrush=color, symbolPen=None, name=nombre)
        # Notas como líneas verticales
        for n in notas:
            if math.isnan(n.t):
                continue
            partes = [x for x in (f"I={n.intensidad} A" if n.intensidad else "",
                                  f"P={n.presion} hPa" if n.presion else "", n.comentario) if x]
            linea = pg.InfiniteLine(pos=n.t, angle=90, pen=pg.mkPen("#1f77b4", style=QtCore.Qt.DashLine),
                                    label=" | ".join(partes), labelOpts={"position": 0.92, "color": "#1f77b4"})
            self.grafica.addItem(linea)

        # Resumen
        if validos:
            tmax = max(validos, key=lambda p: p.termopar)
            n_abiertos = sum(1 for p in puntos if p.abierto)
            intervalo = float((meta or {}).get("intervalo_registro_s", "nan") or "nan")
            abierto = f"≈ {n_abiertos * intervalo:.0f} s" if not math.isnan(intervalo) else f"{n_abiertos} puntos"
            self.lbl_info.setText(
                f"<b>{titulo}</b> — {len(puntos)} puntos, duración {puntos[-1].t:.0f} s, "
                f"T máx = {tmax.termopar:.2f} °C (t = {tmax.t:.0f} s), "
                f"shutter abierto {abierto}, {len(notas)} nota(s).")
        else:
            self.lbl_info.setText(f"<b>{titulo}</b> — sin datos de temperatura.")
