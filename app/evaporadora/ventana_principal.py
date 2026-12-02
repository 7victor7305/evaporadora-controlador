"""
Ventana principal: el «controlador» de la evaporadora.

Recrea el programa original de la Raspberry Pi:
    - Sesión con Start / Pause / Restart y cronómetro de sesión.
    - Temperatura en directo, en número y en gráfica de los últimos N puntos
      (solo con la sesión activa).
    - En cada registro se guardan tiempo, temperatura y estado del shutter.
    - Shutter: abrir / cerrar / parar, con cronómetro de tiempo abierto.
    - Save: pausa la sesión, pide un nombre y guarda un .dat en la carpeta de datos.
    - Graficador de sesiones guardadas.
Mejoras:
    - Intervalo de registro y nº de puntos de la gráfica configurables.
    - Alarma visual y sonora (por defecto 65 °C: el Stycast se funde hacia 70 °C).
    - Notas manuales de intensidad (A) y presión (hPa) con su marca de tiempo.
    - Control avanzado y calibración del shutter (ventana aparte).
    - Autoguardado periódico.
"""
import datetime as dt
import math
import os
import sys
import threading
import time
from pathlib import Path

import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from .conexion import ConexionArduino
from .graficador import COLOR_ABIERTO, COLOR_CERRADO, COLOR_OTRO, VentanaGraficador
from .sesion import Nota, Punto, Sesion, guardar_dat, nombre_de_archivo
from .ventana_servo import ESTADOS, VentanaServo, carpeta_app, formato_tiempo

try:                                   # pitido de la alarma (solo Windows)
    import winsound
except ImportError:                    # en otros sistemas se usa el pitido de Qt
    winsound = None

LECTURA_CADUCA_S = 3.0                 # una temperatura más vieja que esto no se registra


def carpeta_datos_por_defecto() -> Path:
    """La carpeta «datos» junto al programa; si ahí no se puede escribir
    (p. ej. instalado en Archivos de programa), en Documentos\\Evaporadora\\datos."""
    candidata = carpeta_app() / "datos"
    try:
        candidata.mkdir(parents=True, exist_ok=True)
        prueba = candidata / ".prueba_escritura"
        prueba.write_text("ok", encoding="utf-8")
        prueba.unlink()
        return candidata
    except OSError:
        return Path.home() / "Documents" / "Evaporadora" / "datos"


class VentanaPrincipal(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Evaporadora — Controlador")
        pantalla = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(1250, pantalla.width() - 40), min(820, pantalla.height() - 60))

        self.ajustes = QtCore.QSettings("NanofisicaUA", "Evaporadora")

        # --- Datos de la sesión ---
        self.sesion = Sesion()
        self.activa = False             # sesión en marcha (no en pausa)
        self.acumulado = 0.0            # s de sesión acumulados antes de la última reanudación
        self.t_reanudacion = 0.0        # time.monotonic() de la última reanudación
        self.proximo_registro = 0.0     # t de sesión en que toca el siguiente punto
        self.puntos_guardados = 0       # nº de puntos en el último Save (para avisar de pérdidas)
        self.puntos_autoguardados = -1

        # --- Últimas lecturas del Arduino ---
        self.termopar = float("nan")
        self.placa = float("nan")
        self.t_lectura = 0.0
        self.estado_shutter = "DESCONOCIDO"
        self.t_apertura = None
        self.total_abierto = 0.0

        # --- Alarma ---
        self.alarma_activa = False
        self.alarma_silenciada = False
        self._parpadeo = False
        self._ultimo_pitido = 0.0

        self._construir_interfaz()
        self._actualizar_botones_sesion()

        # Ventanas secundarias (se crean al pedirlas)
        self.ventana_shutter = None
        self.ventana_graficador = None

        # Conexión con el Arduino (hilo aparte)
        self.conexion = ConexionArduino(self)
        self.conexion.conectado.connect(self._al_conectar)
        self.conexion.desconectado.connect(self._al_desconectar)
        self.conexion.buscando.connect(
            lambda p: self._mostrar_conexion(f"Buscando Arduino… (probando {p})", "#ff7f0e"))
        self.conexion.linea_recibida.connect(self._al_recibir)
        self._anadir_pestana_shutter()
        self.conexion.start()

        # Reloj de la interfaz: cronómetros, registro y alarma (10 veces por segundo)
        self.reloj = QtCore.QTimer(self)
        self.reloj.timeout.connect(self._tic)
        self.reloj.start(100)

        # Autoguardado: se comprueba cada 10 s si toca
        self.reloj_autoguardado = QtCore.QTimer(self)
        self.reloj_autoguardado.timeout.connect(self._quizas_autoguardar)
        self.reloj_autoguardado.start(10_000)
        self._t_autoguardado = time.monotonic()

    # ==================================================================
    # Ajustes persistentes (se recuerdan entre ejecuciones)
    # ==================================================================
    def _ajuste(self, clave, defecto, tipo=float):
        try:
            return tipo(self.ajustes.value(clave, defecto))
        except (TypeError, ValueError):
            return defecto

    @property
    def carpeta_datos(self) -> Path:
        guardada = self.ajustes.value("carpeta_datos", "")
        return Path(guardada) if guardada else carpeta_datos_por_defecto()

    @property
    def umbral(self) -> float:
        return self._ajuste("umbral_alarma", 65.0)

    # ==================================================================
    # Construcción de la interfaz
    # ==================================================================
    def _construir_interfaz(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        capa = QtWidgets.QVBoxLayout(central)

        # --- Barra de conexión ---
        barra = QtWidgets.QHBoxLayout()
        self.lbl_conexion = QtWidgets.QLabel()
        self.lbl_conexion.setTextFormat(QtCore.Qt.RichText)
        btn_reconectar = QtWidgets.QPushButton("Reconectar")
        btn_reconectar.clicked.connect(lambda: self.conexion.reconectar())
        barra.addWidget(self.lbl_conexion, stretch=1)
        barra.addWidget(btn_reconectar)
        capa.addLayout(barra)
        self._mostrar_conexion("Buscando Arduino…", "#ff7f0e")

        # --- Banda de alarma (oculta salvo si salta) ---
        self.banda_alarma = QtWidgets.QFrame()
        ba = QtWidgets.QHBoxLayout(self.banda_alarma)
        self.lbl_alarma = QtWidgets.QLabel()
        f = self.lbl_alarma.font()
        f.setPointSize(16)
        f.setBold(True)
        self.lbl_alarma.setFont(f)
        self.btn_silenciar = QtWidgets.QPushButton("Silenciar")
        self.btn_silenciar.clicked.connect(self._silenciar_alarma)
        ba.addWidget(self.lbl_alarma, stretch=1)
        ba.addWidget(self.btn_silenciar)
        self.banda_alarma.hide()
        capa.addWidget(self.banda_alarma)

        # --- Pestañas: el controlador y (se añade después) el shutter avanzado ---
        self.pestanas = QtWidgets.QTabWidget()
        capa.addWidget(self.pestanas, stretch=1)
        pagina = QtWidgets.QWidget()
        self.pestanas.addTab(pagina, "Controlador")

        cuerpo = QtWidgets.QHBoxLayout(pagina)
        cuerpo.setContentsMargins(0, 0, 0, 0)
        izquierda = QtWidgets.QVBoxLayout()
        derecha = QtWidgets.QVBoxLayout()
        cuerpo.addLayout(izquierda, stretch=3)
        cuerpo.addLayout(derecha, stretch=2)

        izquierda.addWidget(self._grupo_sesion())
        izquierda.addWidget(self._grupo_grafica(), stretch=1)
        derecha.addWidget(self._grupo_shutter())
        derecha.addWidget(self._grupo_notas(), stretch=1)
        derecha.addWidget(self._grupo_datos())

    def _boton(self, texto, color, alto=40):
        b = QtWidgets.QPushButton(texto)
        b.setMinimumHeight(alto)
        f = b.font()
        f.setPointSize(12)
        f.setBold(True)
        b.setFont(f)
        b.setStyleSheet(f"QPushButton {{ background:{color}; color:white; border-radius:6px; }}"
                        "QPushButton:disabled { background:#bbbbbb; }")
        return b

    def _grupo_sesion(self):
        grupo = QtWidgets.QGroupBox("Sesión")
        g = QtWidgets.QGridLayout(grupo)

        self.lbl_crono = QtWidgets.QLabel("00:00.0")
        f = self.lbl_crono.font()
        f.setPointSize(30)
        f.setBold(True)
        self.lbl_crono.setFont(f)
        self.lbl_estado_sesion = QtWidgets.QLabel("Sin iniciar")
        self.lbl_n_puntos = QtWidgets.QLabel("0 puntos registrados")

        self.lbl_temp = QtWidgets.QLabel("— °C")
        f2 = self.lbl_temp.font()
        f2.setPointSize(30)
        f2.setBold(True)
        self.lbl_temp.setFont(f2)
        self.lbl_temp.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.lbl_placa = QtWidgets.QLabel("Placa (unión fría): — °C")
        self.lbl_placa.setAlignment(QtCore.Qt.AlignRight)

        g.addWidget(self.lbl_crono, 0, 0)
        g.addWidget(self.lbl_temp, 0, 1, 1, 2)
        g.addWidget(self.lbl_estado_sesion, 1, 0)
        g.addWidget(self.lbl_placa, 1, 1, 1, 2)
        g.addWidget(self.lbl_n_puntos, 2, 0)

        fila = QtWidgets.QHBoxLayout()
        self.btn_start = self._boton("Start", "#2ca02c")
        self.btn_pause = self._boton("Pause", "#ff7f0e")
        self.btn_restart = self._boton("Restart", "#7f7f7f")
        self.btn_start.clicked.connect(self._start)
        self.btn_pause.clicked.connect(self._pause)
        self.btn_restart.clicked.connect(self._restart)
        for b in (self.btn_start, self.btn_pause, self.btn_restart):
            fila.addWidget(b)
        g.addLayout(fila, 3, 0, 1, 3)

        # Lo que pidió el usuario: cada cuánto se registra y cuántos puntos se ven
        ajustes = QtWidgets.QHBoxLayout()
        ajustes.addWidget(QtWidgets.QLabel("Registrar un punto cada"))
        self.spin_intervalo = QtWidgets.QDoubleSpinBox()
        self.spin_intervalo.setRange(0.1, 3600)
        self.spin_intervalo.setDecimals(2)
        self.spin_intervalo.setSingleStep(0.5)
        self.spin_intervalo.setSuffix(" s")
        self.spin_intervalo.setValue(self._ajuste("intervalo_registro", 1.0))
        self.spin_intervalo.valueChanged.connect(self._cambio_intervalo)
        ajustes.addWidget(self.spin_intervalo)
        ajustes.addSpacing(20)
        ajustes.addWidget(QtWidgets.QLabel("Mostrar los últimos"))
        self.spin_puntos = QtWidgets.QSpinBox()
        self.spin_puntos.setRange(0, 1_000_000)
        self.spin_puntos.setSpecialValueText("todos")
        self.spin_puntos.setValue(self._ajuste("puntos_grafica", 50, int))
        self.spin_puntos.valueChanged.connect(self._cambio_puntos)
        ajustes.addWidget(self.spin_puntos)
        ajustes.addWidget(QtWidgets.QLabel("puntos"))
        ajustes.addStretch()
        g.addLayout(ajustes, 4, 0, 1, 3)
        return grupo

    def _grupo_grafica(self):
        self.grafica = pg.PlotWidget()
        self.grafica.setBackground("w")
        self.grafica.showGrid(x=True, y=True, alpha=0.3)
        self.grafica.setLabel("left", "Temperatura", units="°C")
        self.grafica.setLabel("bottom", "Tiempo de sesión", units="s")
        self.curva = self.grafica.plot(pen=pg.mkPen("#999999", width=1))
        self.puntos_graf = pg.ScatterPlotItem(size=6, pen=None)
        self.grafica.addItem(self.puntos_graf)
        self.linea_umbral = pg.InfiniteLine(
            pos=self.umbral, angle=0, pen=pg.mkPen("#d62728", style=QtCore.Qt.DashLine),
            label="alarma", labelOpts={"position": 0.05, "color": "#d62728"})
        self.grafica.addItem(self.linea_umbral)
        return self.grafica

    def _grupo_shutter(self):
        grupo = QtWidgets.QGroupBox("Shutter")
        g = QtWidgets.QGridLayout(grupo)
        self.lbl_shutter = QtWidgets.QLabel()
        f = self.lbl_shutter.font()
        f.setPointSize(18)
        f.setBold(True)
        self.lbl_shutter.setFont(f)
        g.addWidget(self.lbl_shutter, 0, 0, 1, 3)
        self.lbl_abierto_ahora = QtWidgets.QLabel("Abierto ahora: 00:00.0")
        self.lbl_total_abierto = QtWidgets.QLabel("Total abierto: 00:00.0")
        g.addWidget(self.lbl_abierto_ahora, 1, 0, 1, 2)
        g.addWidget(self.lbl_total_abierto, 1, 2)

        self.btn_abrir = self._boton("Abrir", "#2ca02c")
        self.btn_cerrar = self._boton("Cerrar", "#d62728")
        self.btn_parar = self._boton("Parar", "#333333")
        self.btn_abrir.clicked.connect(lambda: self._abrir_cerrar("O"))
        self.btn_cerrar.clicked.connect(lambda: self._abrir_cerrar("C"))
        self.btn_parar.clicked.connect(lambda: self.conexion.enviar("S"))
        g.addWidget(self.btn_abrir, 2, 0)
        g.addWidget(self.btn_cerrar, 2, 1)
        g.addWidget(self.btn_parar, 2, 2)

        g.addWidget(QtWidgets.QLabel("Abrir/Cerrar usan:"), 3, 0)
        self.cmb_modo = QtWidgets.QComboBox()
        self.cmb_modo.addItem("duración fija", "duracion")
        self.cmb_modo.addItem("posiciones marcadas", "posicion")
        self._sincronizar_modo()
        self.cmb_modo.currentIndexChanged.connect(
            lambda: self.ajustes.setValue("modo_abrir_cerrar", self.cmb_modo.currentData()))
        g.addWidget(self.cmb_modo, 3, 1)
        btn_avanzado = QtWidgets.QPushButton("Control avanzado y calibración →")
        btn_avanzado.clicked.connect(self._abrir_ventana_shutter)
        g.addWidget(btn_avanzado, 3, 2)
        self._mostrar_shutter("DESCONOCIDO")
        self.controles_shutter = [self.btn_abrir, self.btn_cerrar, self.btn_parar]
        return grupo

    def _grupo_notas(self):
        grupo = QtWidgets.QGroupBox("Anotaciones (intensidad y presión, a mano)")
        g = QtWidgets.QGridLayout(grupo)
        self.spin_intensidad = QtWidgets.QDoubleSpinBox()
        self.spin_intensidad.setRange(0, 20)
        self.spin_intensidad.setDecimals(3)
        self.spin_intensidad.setSingleStep(0.05)
        self.spin_intensidad.setSuffix(" A")
        self.txt_presion = QtWidgets.QLineEdit()
        self.txt_presion.setPlaceholderText("p. ej. 4.6e-5")
        validador = QtGui.QRegularExpressionValidator(
            QtCore.QRegularExpression(r"^$|^[0-9]*[.,]?[0-9]+([eE][-+]?[0-9]+)?$"))
        self.txt_presion.setValidator(validador)
        self.txt_comentario = QtWidgets.QLineEdit()
        self.txt_comentario.setPlaceholderText("comentario (opcional)")
        self.txt_comentario.returnPressed.connect(self._anotar)
        btn_anotar = QtWidgets.QPushButton("Anotar ahora")
        btn_anotar.clicked.connect(self._anotar)
        g.addWidget(QtWidgets.QLabel("Intensidad:"), 0, 0)
        g.addWidget(self.spin_intensidad, 0, 1)
        g.addWidget(QtWidgets.QLabel("Presión (hPa):"), 0, 2)
        g.addWidget(self.txt_presion, 0, 3)
        g.addWidget(self.txt_comentario, 1, 0, 1, 3)
        g.addWidget(btn_anotar, 1, 3)
        self.lista_notas = QtWidgets.QListWidget()
        g.addWidget(self.lista_notas, 2, 0, 1, 4)
        return grupo

    def _grupo_datos(self):
        grupo = QtWidgets.QGroupBox("Datos")
        g = QtWidgets.QGridLayout(grupo)
        btn_save = self._boton("Save", "#1f77b4")
        btn_save.clicked.connect(self._save)
        btn_graf = QtWidgets.QPushButton("Graficador…")
        btn_graf.clicked.connect(self._abrir_graficador)
        btn_ajustes = QtWidgets.QPushButton("Ajustes…")
        btn_ajustes.clicked.connect(self._abrir_ajustes)
        btn_carpeta = QtWidgets.QPushButton("Abrir carpeta de datos")
        btn_carpeta.clicked.connect(self._abrir_carpeta)
        g.addWidget(btn_save, 0, 0, 1, 2)
        g.addWidget(btn_graf, 1, 0)
        g.addWidget(btn_ajustes, 1, 1)
        g.addWidget(btn_carpeta, 2, 0, 1, 2)
        self.lbl_autoguardado = QtWidgets.QLabel("Autoguardado: —")
        self.lbl_autoguardado.setStyleSheet("color:#555;")
        g.addWidget(self.lbl_autoguardado, 3, 0, 1, 2)
        return grupo

    # ==================================================================
    # Utilidades de la interfaz
    # ==================================================================
    def _mostrar_conexion(self, texto, color):
        self.lbl_conexion.setText(
            f'<span style="color:{color}; font-size:18px;">●</span> <b>{texto}</b>')

    def _mostrar_shutter(self, estado):
        texto, color = ESTADOS.get(estado, (estado, "#7f7f7f"))
        self.lbl_shutter.setText(f"Shutter: {texto}")
        self.lbl_shutter.setStyleSheet(f"color:{color};")

    def _sincronizar_modo(self):
        indice = self.cmb_modo.findData(self.ajustes.value("modo_abrir_cerrar", "duracion"))
        self.cmb_modo.blockSignals(True)
        self.cmb_modo.setCurrentIndex(max(0, indice))
        self.cmb_modo.blockSignals(False)

    def changeEvent(self, evento):
        # Al volver a esta ventana, el modo puede haber cambiado en la del shutter
        if evento.type() == QtCore.QEvent.ActivationChange and self.isActiveWindow():
            self._sincronizar_modo()
        super().changeEvent(evento)

    def _abrir_cerrar(self, orden):
        if self.ajustes.value("modo_abrir_cerrar", "duracion") == "posicion":
            orden = "GA" if orden == "O" else "GC"
        self.conexion.enviar(orden)

    # ==================================================================
    # Conexión y mensajes del Arduino
    # ==================================================================
    def _al_conectar(self, puerto, version):
        self._mostrar_conexion(f"Conectado — {puerto} — firmware {version}", "#2ca02c")
        for b in self.controles_shutter:
            b.setEnabled(True)
        self._enviar_periodo_temperatura()

    def _al_desconectar(self, motivo):
        self._mostrar_conexion(f"Desconectado — {motivo}. Reintentando…", "#d62728")
        for b in self.controles_shutter:
            b.setEnabled(False)
        self._cambiar_shutter("DESCONOCIDO")

    def _enviar_periodo_temperatura(self):
        # El Arduino envía la temperatura al menos tan a menudo como registramos
        periodo_ms = int(min(250, max(100, self.spin_intervalo.value() * 1000)))
        self.conexion.enviar(f"TP,{periodo_ms}")

    def _al_recibir(self, linea):
        partes = linea.split(",")
        tipo = partes[0]
        if tipo == "T" and len(partes) >= 3:
            try:
                self.termopar, self.placa = float(partes[1]), float(partes[2])
            except ValueError:
                return
            self.t_lectura = time.monotonic()
            self.lbl_temp.setText(f"{self.termopar:.2f} °C")
            self.lbl_placa.setText(f"Placa (unión fría): {self.placa:.2f} °C")
            self._comprobar_alarma()
        elif tipo == "SH" and len(partes) > 1:
            self._cambiar_shutter(partes[1])
        elif tipo == "ERR":
            texto = ",".join(partes[1:])
            self.statusBar().showMessage(f"Arduino: {texto}", 8000)
            if "MCP9600" in texto:
                self.lbl_temp.setText("sin sensor")

    def _cambiar_shutter(self, nuevo):
        ahora = time.monotonic()
        if nuevo == "ABIERTO" and self.t_apertura is None:
            self.t_apertura = ahora
        if self.estado_shutter == "ABIERTO" and nuevo != "ABIERTO" and self.t_apertura is not None:
            self.total_abierto += ahora - self.t_apertura
            self.t_apertura = None
        self.estado_shutter = nuevo
        self._mostrar_shutter(nuevo)

    # ==================================================================
    # Sesión
    # ==================================================================
    def _tiempo_sesion(self) -> float:
        if self.activa:
            return self.acumulado + (time.monotonic() - self.t_reanudacion)
        return self.acumulado

    def _start(self):
        if self.activa:
            return
        if self.sesion.inicio is None:
            self.sesion.inicio = dt.datetime.now()
            self.proximo_registro = 0.0
        self.activa = True
        self.t_reanudacion = time.monotonic()
        self._actualizar_botones_sesion()

    def _pause(self):
        if not self.activa:
            return
        self.acumulado = self._tiempo_sesion()
        self.activa = False
        self._actualizar_botones_sesion()

    def _restart(self):
        sin_guardar = len(self.sesion.puntos) - self.puntos_guardados
        if sin_guardar > 0:
            r = QtWidgets.QMessageBox.question(
                self, "Restart",
                f"Se borrarán {len(self.sesion.puntos)} puntos ({sin_guardar} sin guardar) "
                "y se cerrará el shutter.\n¿Continuar?")
            if r != QtWidgets.QMessageBox.Yes:
                return
        self._autoguardar()                 # por si acaso, queda una copia
        self.sesion.vaciar()
        self.activa = False
        self.acumulado = 0.0
        self.proximo_registro = 0.0
        self.puntos_guardados = 0
        self.puntos_autoguardados = -1
        self.total_abierto = 0.0
        if self.t_apertura is not None:
            self.t_apertura = time.monotonic()
        self.lista_notas.clear()
        self._actualizar_grafica()
        self._actualizar_botones_sesion()
        if self.conexion.esta_conectado():
            self._abrir_cerrar("C")         # como el original: Restart cierra el shutter

    def _actualizar_botones_sesion(self):
        self.btn_start.setEnabled(not self.activa)
        self.btn_pause.setEnabled(self.activa)
        if self.activa:
            self.lbl_estado_sesion.setText("● Grabando")
            self.lbl_estado_sesion.setStyleSheet("color:#2ca02c; font-weight:bold;")
        elif self.sesion.inicio is not None:
            self.lbl_estado_sesion.setText("❚❚ En pausa")
            self.lbl_estado_sesion.setStyleSheet("color:#ff7f0e; font-weight:bold;")
        else:
            self.lbl_estado_sesion.setText("Sin iniciar")
            self.lbl_estado_sesion.setStyleSheet("color:#555;")
        self.lbl_n_puntos.setText(f"{len(self.sesion.puntos)} puntos registrados")

    def _cambio_intervalo(self, valor):
        self.ajustes.setValue("intervalo_registro", valor)
        # El siguiente punto, a un intervalo del momento actual
        self.proximo_registro = min(self.proximo_registro, self._tiempo_sesion() + valor)
        if self.conexion.esta_conectado():
            self._enviar_periodo_temperatura()

    def _cambio_puntos(self, valor):
        self.ajustes.setValue("puntos_grafica", valor)
        self._actualizar_grafica()

    def _tic(self):
        ahora = time.monotonic()
        t = self._tiempo_sesion()
        self.lbl_crono.setText(formato_tiempo(t))

        abierto = (ahora - self.t_apertura) if self.t_apertura is not None else 0.0
        self.lbl_abierto_ahora.setText(f"Abierto ahora: {formato_tiempo(abierto)}")
        self.lbl_total_abierto.setText(f"Total abierto: {formato_tiempo(self.total_abierto + abierto)}")

        # Registro de puntos (solo con la sesión en marcha)
        if self.activa and t >= self.proximo_registro:
            self._registrar_punto(t)
            intervalo = self.spin_intervalo.value()
            self.proximo_registro += intervalo
            if self.proximo_registro <= t:          # si nos hemos retrasado, no recuperar de golpe
                self.proximo_registro = t + intervalo

        # Lectura caducada: el sensor o la conexión han dejado de enviar
        if self.t_lectura and ahora - self.t_lectura > LECTURA_CADUCA_S:
            self.lbl_temp.setText("— °C")

        self._animar_alarma(ahora)

    def _registrar_punto(self, t):
        reciente = time.monotonic() - self.t_lectura <= LECTURA_CADUCA_S
        nan = float("nan")
        self.sesion.puntos.append(Punto(
            t=round(t, 2),
            termopar=self.termopar if reciente else nan,
            placa=self.placa if reciente else nan,
            shutter=self.estado_shutter,
            hora=dt.datetime.now().strftime("%H:%M:%S")))
        self.lbl_n_puntos.setText(f"{len(self.sesion.puntos)} puntos registrados")
        self._actualizar_grafica()

    def _actualizar_grafica(self):
        n = self.spin_puntos.value()
        puntos = self.sesion.puntos[-n:] if n else self.sesion.puntos
        puntos = [p for p in puntos if not math.isnan(p.termopar)]
        xs = [p.t for p in puntos]
        ys = [p.termopar for p in puntos]
        self.curva.setData(xs, ys)
        colores = [pg.mkBrush(COLOR_ABIERTO if p.shutter == "ABIERTO" else
                              COLOR_CERRADO if p.shutter == "CERRADO" else COLOR_OTRO)
                   for p in puntos]
        self.puntos_graf.setData(xs, ys, brush=colores)

    # ==================================================================
    # Notas manuales
    # ==================================================================
    def _anotar(self):
        intensidad = f"{self.spin_intensidad.value():g}" if self.spin_intensidad.value() else ""
        presion = self.txt_presion.text().replace(",", ".").strip()
        comentario = self.txt_comentario.text().strip()
        if not (intensidad or presion or comentario):
            self.statusBar().showMessage("Escribe la intensidad, la presión o un comentario.", 5000)
            return
        nota = Nota(t=round(self._tiempo_sesion(), 2), hora=dt.datetime.now().strftime("%H:%M:%S"),
                    intensidad=intensidad, presion=presion, comentario=comentario)
        self.sesion.notas.append(nota)
        partes = [f"I = {intensidad} A" if intensidad else "",
                  f"P = {presion} hPa" if presion else "", comentario]
        self.lista_notas.addItem(f"{nota.hora}  (t = {nota.t:.0f} s)   " +
                                 "   ".join(x for x in partes if x))
        self.lista_notas.scrollToBottom()
        self.txt_comentario.clear()
        if self.sesion.inicio is None:
            self.statusBar().showMessage(
                "Nota guardada. Ojo: la sesión no está iniciada (t = 0).", 6000)

    # ==================================================================
    # Alarma de temperatura
    # ==================================================================
    def _comprobar_alarma(self):
        umbral = self.umbral
        if self.termopar >= umbral:
            if not self.alarma_activa:
                self.alarma_activa = True
                self.statusBar().showMessage(
                    f"¡ALARMA! {self.termopar:.1f} °C ≥ {umbral:.1f} °C", 15000)
            self.lbl_alarma.setText(
                f"⚠  ALARMA: {self.termopar:.1f} °C  (umbral {umbral:.1f} °C) — "
                "el Stycast se funde hacia 70 °C: baja la intensidad")
            self.banda_alarma.show()
        elif self.alarma_activa and self.termopar < umbral - 1.0:   # 1 °C de histéresis
            self.alarma_activa = False
            self.alarma_silenciada = False
            self.banda_alarma.hide()
            self.lbl_temp.setStyleSheet("")

    def _animar_alarma(self, ahora):
        if not self.alarma_activa:
            return
        # Parpadeo dos veces por segundo
        self._parpadeo = (int(ahora * 2) % 2 == 0)
        fondo = "#d62728" if self._parpadeo else "#8b0000"
        self.banda_alarma.setStyleSheet(f"background:{fondo}; border-radius:6px;")
        self.lbl_alarma.setStyleSheet("color:white;")
        self.lbl_temp.setStyleSheet("color:#d62728;")
        # Pitido cada 1,5 s si el sonido está activado y no se ha silenciado
        if (self._ajuste("alarma_sonido", 1, int) and not self.alarma_silenciada
                and ahora - self._ultimo_pitido >= 1.5):
            self._ultimo_pitido = ahora
            self._pitido()

    def _pitido(self):
        if winsound is not None:
            # En un hilo aparte: winsound.Beep bloquea mientras suena
            threading.Thread(target=winsound.Beep, args=(1200, 350), daemon=True).start()
        else:
            QtWidgets.QApplication.beep()

    def _silenciar_alarma(self):
        self.alarma_silenciada = True
        self.statusBar().showMessage(
            "Sonido silenciado hasta que la temperatura baje del umbral.", 6000)

    # ==================================================================
    # Guardado
    # ==================================================================
    def _metadatos(self) -> dict:
        return {
            "intervalo_registro_s": self.spin_intervalo.value(),
            "umbral_alarma_C": self.umbral,
            "termopar": "tipo K (MCP9600)",
            "firmware": self.conexion.version or "-",
        }

    def _save(self):
        self._pause()
        if not self.sesion.puntos and not self.sesion.notas:
            QtWidgets.QMessageBox.information(self, "Save", "La sesión no tiene datos todavía.")
            return
        sugerido = f"sesion_{(self.sesion.inicio or dt.datetime.now()):%Y%m%d_%H%M}"
        nombre, ok = QtWidgets.QInputDialog.getText(
            self, "Guardar sesión",
            "Nombre de la sesión\n(p. ej. sustrato + tiempo de evaporación + intensidad final):",
            text=sugerido)
        if not ok:
            return
        archivo = nombre_de_archivo(nombre)
        ruta = self.carpeta_datos / f"{archivo}.dat"
        if ruta.exists():
            r = QtWidgets.QMessageBox.question(
                self, "Guardar sesión", f"Ya existe «{ruta.name}». ¿Sobrescribirlo?")
            if r != QtWidgets.QMessageBox.Yes:
                return
        try:
            guardar_dat(ruta, self.sesion, nombre, self._metadatos())
        except OSError as e:
            QtWidgets.QMessageBox.critical(self, "Guardar sesión", f"No se pudo guardar:\n{e}")
            return
        self.puntos_guardados = len(self.sesion.puntos)
        self.statusBar().showMessage(f"Sesión guardada en {ruta}", 10000)

    def _ruta_autoguardado(self) -> Path:
        inicio = self.sesion.inicio or dt.datetime.now()
        return self.carpeta_datos / "autoguardado" / f"autoguardado_{inicio:%Y%m%d_%H%M%S}.dat"

    def _autoguardar(self):
        n = len(self.sesion.puntos)
        if n == 0 or n == self.puntos_autoguardados:
            return
        ruta = self._ruta_autoguardado()
        try:
            guardar_dat(ruta, self.sesion, f"autoguardado {ruta.stem}", self._metadatos())
        except OSError as e:
            self.lbl_autoguardado.setText(f"Autoguardado: ERROR ({e})")
            return
        self.puntos_autoguardados = n
        self.lbl_autoguardado.setText(
            f"Autoguardado: {dt.datetime.now():%H:%M:%S} → datos/autoguardado/{ruta.name}")

    def _quizas_autoguardar(self):
        minutos = self._ajuste("autoguardado_min", 2.0)
        if minutos > 0 and time.monotonic() - self._t_autoguardado >= minutos * 60:
            self._t_autoguardado = time.monotonic()
            self._autoguardar()

    # ==================================================================
    # Ventanas secundarias y ajustes
    # ==================================================================
    def _anadir_pestana_shutter(self):
        """Mete la ventana del shutter (manual, automático, calibración) como
        una pestaña más, compartiendo la conexión con el Arduino."""
        self.ventana_shutter = VentanaServo(self.conexion, self)
        self.ventana_shutter.setWindowFlags(QtCore.Qt.Widget)   # incrustada, no ventana aparte
        # Su barra de conexión sobra: ya está la de arriba
        self.ventana_shutter.lbl_conexion.hide()
        self.ventana_shutter.btn_reconectar.hide()
        self.indice_shutter = self.pestanas.addTab(
            self.ventana_shutter, "Shutter: avanzado y calibración")
        # Al volver al controlador, el modo abrir/cerrar puede haber cambiado
        self.pestanas.currentChanged.connect(lambda _: self._sincronizar_modo())

    def _abrir_ventana_shutter(self):
        self.pestanas.setCurrentIndex(self.indice_shutter)

    def _abrir_graficador(self):
        if self.ventana_graficador is None:
            self.ventana_graficador = VentanaGraficador(self.carpeta_datos, self)
            self.ventana_graficador.setWindowFlag(QtCore.Qt.Window)
        self.ventana_graficador.carpeta = self.carpeta_datos
        self.ventana_graficador.actualizar_lista()
        self.ventana_graficador.show()
        self.ventana_graficador.raise_()

    def _abrir_carpeta(self):
        self.carpeta_datos.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.carpeta_datos)))

    def _abrir_ajustes(self):
        dialogo = QtWidgets.QDialog(self)
        dialogo.setWindowTitle("Ajustes")
        form = QtWidgets.QFormLayout(dialogo)

        umbral = QtWidgets.QDoubleSpinBox()
        umbral.setRange(20, 1000)
        umbral.setDecimals(1)
        umbral.setSuffix(" °C")
        umbral.setValue(self.umbral)
        sonido = QtWidgets.QCheckBox("Pitar mientras dure la alarma")
        sonido.setChecked(bool(self._ajuste("alarma_sonido", 1, int)))
        autog = QtWidgets.QDoubleSpinBox()
        autog.setRange(0, 120)
        autog.setDecimals(1)
        autog.setSuffix(" min")
        autog.setSpecialValueText("desactivado")
        autog.setValue(self._ajuste("autoguardado_min", 2.0))
        carpeta = QtWidgets.QLineEdit(str(self.carpeta_datos))
        examinar = QtWidgets.QPushButton("Examinar…")
        examinar.clicked.connect(lambda: carpeta.setText(
            QtWidgets.QFileDialog.getExistingDirectory(dialogo, "Carpeta de datos", carpeta.text())
            or carpeta.text()))
        fila_carpeta = QtWidgets.QHBoxLayout()
        fila_carpeta.addWidget(carpeta)
        fila_carpeta.addWidget(examinar)

        form.addRow("Umbral de alarma (termopar):", umbral)
        form.addRow("", sonido)
        form.addRow("Autoguardado cada:", autog)
        form.addRow("Carpeta de datos:", fila_carpeta)
        botones = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok |
                                             QtWidgets.QDialogButtonBox.Cancel)
        botones.accepted.connect(dialogo.accept)
        botones.rejected.connect(dialogo.reject)
        form.addRow(botones)

        if dialogo.exec() == QtWidgets.QDialog.Accepted:
            self.ajustes.setValue("umbral_alarma", umbral.value())
            self.ajustes.setValue("alarma_sonido", int(sonido.isChecked()))
            self.ajustes.setValue("autoguardado_min", autog.value())
            self.ajustes.setValue("carpeta_datos", carpeta.text().strip())
            self.linea_umbral.setValue(umbral.value())
            if not math.isnan(self.termopar):
                self._comprobar_alarma()

    # ==================================================================
    def closeEvent(self, evento):
        sin_guardar = len(self.sesion.puntos) - self.puntos_guardados
        if sin_guardar > 0:
            r = QtWidgets.QMessageBox.question(
                self, "Salir",
                f"Hay {sin_guardar} puntos sin guardar con «Save».\n"
                "Se guardará una copia en la carpeta de autoguardado. ¿Salir?")
            if r != QtWidgets.QMessageBox.Yes:
                evento.ignore()
                return
        self._autoguardar()
        self.reloj.stop()
        self.conexion.detener()
        super().closeEvent(evento)
