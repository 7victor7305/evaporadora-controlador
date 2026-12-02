"""
Ventana de control del shutter (servo modificado de rotación continua).

Pestañas:
    - Manual:      abrir, cerrar, parar, giros cortos, «aprender posición»
                   y ajuste de la posición de parada.
    - Automático:  exposición temporizada (abrir -> esperar -> cerrar), con
                   retardo inicial, repeticiones y pausa; también con el
                   ajuste de la posición de parada.
    - Calibración: neutro, invertir sentido, cerrar al arrancar y guardar.
                   La configuración se guarda en el Arduino (EEPROM) y en
                   config_shutter.json.

Abajo hay un registro con todo lo que se envía (→) y se recibe (←), y una
línea para mandar órdenes a mano (por ejemplo "?" o "J,+100").
"""
import html
import json
import sys
import time
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from .conexion import ConexionArduino
from .panel_posicion import PanelPosicion


def carpeta_app() -> Path:
    """Carpeta de la aplicación (junto al .exe cuando esté empaquetada)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


ARCHIVO_CONFIG = carpeta_app() / "config_shutter.json"

# Texto y color con que se muestra cada estado del shutter
ESTADOS = {
    "ABIERTO":     ("ABIERTO", "#2ca02c"),
    "CERRADO":     ("CERRADO", "#d62728"),
    "ABRIENDO":    ("Abriendo…", "#ff7f0e"),
    "CERRANDO":    ("Cerrando…", "#ff7f0e"),
    "GIRANDO":     ("Girando…", "#ff7f0e"),
    "NEUTRO":      ("Probando neutro…", "#1f77b4"),
    "DESCONOCIDO": ("Posición desconocida", "#7f7f7f"),
}


def formato_tiempo(segundos: float) -> str:
    minutos, seg = divmod(max(0.0, segundos), 60)
    horas, minutos = divmod(int(minutos), 60)
    if horas:
        return f"{horas}:{minutos:02d}:{seg:04.1f}"
    return f"{minutos:02d}:{seg:04.1f}"


class VentanaServo(QtWidgets.QMainWindow):
    def __init__(self, conexion: ConexionArduino | None = None, parent=None):
        """Si se pasa una conexión (la de la ventana principal), se comparte;
        si no, la ventana abre la suya propia (uso independiente)."""
        super().__init__(parent)
        self.setWindowTitle("Evaporadora — Control del shutter")
        # Tamaño inicial: 900x900 o menos si la pantalla es más pequeña
        pantalla = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(900, pantalla.width() - 40), min(900, pantalla.height() - 60))

        # Estado del shutter y cronómetro de tiempo abierto
        self.estado = "DESCONOCIDO"
        self.t_apertura = None          # instante en que se completó la apertura
        self.total_abierto = 0.0        # segundos acumulados con el shutter abierto

        # Última configuración recibida del Arduino (CFG)
        self.cfg = {"DA": 1200, "DC": 1200, "I": "0"}

        # «Aprender posición»: ms netos girados en sentido de ABRIR desde el punto de partida
        self.recorrido_ms = 0

        # Modo automático
        self.auto_fase = None           # None = inactivo
        self.auto_fin_fase = 0.0
        self.auto_ciclo = 0

        self._construir_interfaz()
        self._activar_controles(False)

        # Conexión con el Arduino (hilo aparte): propia o compartida
        self._conexion_propia = conexion is None
        self.conexion = conexion if conexion is not None else ConexionArduino(self)
        self.conexion.conectado.connect(self._al_conectar)
        self.conexion.desconectado.connect(self._al_desconectar)
        self.conexion.buscando.connect(self._al_buscar)
        self.conexion.linea_recibida.connect(self._al_recibir)
        self.conexion.linea_enviada.connect(lambda l: self._registrar(f"→ {l}", "#1f4e9c"))
        if self._conexion_propia:
            self.conexion.start()
        elif self.conexion.esta_conectado():
            self._al_conectar(self.conexion.puerto, self.conexion.version or "?")

        # Temporizador de la interfaz: cronómetros y modo automático (10 veces/s)
        self.reloj = QtCore.QTimer(self)
        self.reloj.timeout.connect(self._tic)
        self.reloj.start(100)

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
        self.btn_reconectar = QtWidgets.QPushButton("Reconectar")
        self.btn_reconectar.clicked.connect(lambda: self.conexion.reconectar())
        barra.addWidget(self.lbl_conexion, stretch=1)
        barra.addWidget(self.btn_reconectar)
        capa.addLayout(barra)
        self._mostrar_conexion("Buscando Arduino…", "#ff7f0e")

        # --- Estado del shutter y cronómetros ---
        grupo_estado = QtWidgets.QGroupBox("Shutter")
        ge = QtWidgets.QHBoxLayout(grupo_estado)
        self.lbl_estado = QtWidgets.QLabel()
        fuente = QtGui.QFont()
        fuente.setPointSize(24)
        fuente.setBold(True)
        self.lbl_estado.setFont(fuente)
        crono = QtWidgets.QFormLayout()
        self.lbl_abierto_ahora = QtWidgets.QLabel("00:00.0")
        self.lbl_total = QtWidgets.QLabel("00:00.0")
        fuente_crono = QtGui.QFont()
        fuente_crono.setPointSize(15)
        for lbl in (self.lbl_abierto_ahora, self.lbl_total):
            lbl.setFont(fuente_crono)
        self.btn_cero = QtWidgets.QPushButton("Poner a cero")
        self.btn_cero.clicked.connect(self._poner_crono_a_cero)
        crono.addRow("Abierto ahora:", self.lbl_abierto_ahora)
        crono.addRow("Total abierto:", self.lbl_total)
        crono.addRow("", self.btn_cero)
        # Cómo van a abrir/cerrar los botones Abrir/Cerrar y el modo automático
        izquierda = QtWidgets.QVBoxLayout()
        izquierda.addWidget(self.lbl_estado)
        fila_modo = QtWidgets.QHBoxLayout()
        fila_modo.addWidget(QtWidgets.QLabel("Abrir / Cerrar usan:"))
        self.cmb_modo = QtWidgets.QComboBox()
        self.cmb_modo.addItem("duración fija (DA / DC)", "duracion")
        self.cmb_modo.addItem("posiciones marcadas (ir a ABIERTO / CERRADO)", "posicion")
        self.ajustes = QtCore.QSettings("NanofisicaUA", "Evaporadora")
        indice = self.cmb_modo.findData(self.ajustes.value("modo_abrir_cerrar", "duracion"))
        self.cmb_modo.setCurrentIndex(max(0, indice))
        self.cmb_modo.currentIndexChanged.connect(
            lambda: self.ajustes.setValue("modo_abrir_cerrar", self.cmb_modo.currentData()))
        fila_modo.addWidget(self.cmb_modo)
        fila_modo.addStretch()
        izquierda.addLayout(fila_modo)
        self.lbl_posicion = QtWidgets.QLabel("Posición estimada: —")
        izquierda.addWidget(self.lbl_posicion)
        self.lbl_temp = QtWidgets.QLabel("Temperatura: —")
        f_temp = self.lbl_temp.font()
        f_temp.setPointSize(12)
        f_temp.setBold(True)
        self.lbl_temp.setFont(f_temp)
        izquierda.addWidget(self.lbl_temp)
        ge.addLayout(izquierda, stretch=1)
        ge.addLayout(crono)
        capa.addWidget(grupo_estado)
        self._mostrar_estado("DESCONOCIDO")

        # --- Pestañas (arriba) y registro (abajo), con separador ajustable ---
        self.pestanas = QtWidgets.QTabWidget()
        self.panel_manual = PanelPosicion()
        self.panel_auto = PanelPosicion()
        self.paneles = [self.panel_manual, self.panel_auto]
        for panel in self.paneles:
            panel.orden.connect(self._enviar)
        self.pestanas.addTab(self._con_desplazamiento(self._pestana_manual()), "Manual")
        self.pestanas.addTab(self._pestana_auto(), "Automático")
        self.pestanas.addTab(self._pestana_calibracion(), "Calibración")

        grupo_log = QtWidgets.QGroupBox("Comunicación con el Arduino")
        gl = QtWidgets.QVBoxLayout(grupo_log)
        self.registro = QtWidgets.QPlainTextEdit()
        self.registro.setReadOnly(True)
        self.registro.setMaximumBlockCount(1000)
        self.registro.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        linea = QtWidgets.QHBoxLayout()
        self.txt_orden = QtWidgets.QLineEdit()
        self.txt_orden.setPlaceholderText('Orden manual, p. ej. "?" o "J,+100"')
        self.txt_orden.returnPressed.connect(self._enviar_orden_manual)
        self.btn_orden = QtWidgets.QPushButton("Enviar")
        self.btn_orden.clicked.connect(self._enviar_orden_manual)
        self.chk_log_temp = QtWidgets.QCheckBox("Mostrar temperaturas")
        linea.addWidget(self.txt_orden)
        linea.addWidget(self.btn_orden)
        linea.addWidget(self.chk_log_temp)
        gl.addWidget(self.registro)
        gl.addLayout(linea)

        separador = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        separador.addWidget(self.pestanas)
        separador.addWidget(grupo_log)
        separador.setStretchFactor(0, 3)
        separador.setStretchFactor(1, 1)
        capa.addWidget(separador, stretch=1)

    def _boton(self, texto, color=None, alto=44):
        b = QtWidgets.QPushButton(texto)
        b.setMinimumHeight(alto)
        f = b.font()
        f.setPointSize(12)
        f.setBold(True)
        b.setFont(f)
        if color:
            b.setStyleSheet(f"QPushButton {{ background:{color}; color:white; border-radius:6px; }}"
                            "QPushButton:disabled { background:#bbbbbb; }")
        return b

    def _con_desplazamiento(self, widget):
        """Mete una pestaña en un área con barra de desplazamiento (por si no cabe)."""
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QtWidgets.QFrame.NoFrame)
        area.setWidget(widget)
        return area

    def _nota(self, texto):
        lbl = QtWidgets.QLabel(texto)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color:#555;")
        return lbl

    def _pestana_manual(self):
        w = QtWidgets.QWidget()
        capa = QtWidgets.QVBoxLayout(w)

        # Botones principales
        fila = QtWidgets.QHBoxLayout()
        self.btn_abrir = self._boton("Abrir", "#2ca02c")
        self.btn_cerrar = self._boton("Cerrar", "#d62728")
        self.btn_parar = self._boton("PARAR", "#333333")
        self.btn_abrir.clicked.connect(lambda: self._abrir_cerrar("O"))
        self.btn_cerrar.clicked.connect(lambda: self._abrir_cerrar("C"))
        self.btn_parar.clicked.connect(self._parar)
        for b in (self.btn_abrir, self.btn_cerrar, self.btn_parar):
            fila.addWidget(b)
        capa.addLayout(fila)

        # Giros cortos y «aprender posición»
        grupo = QtWidgets.QGroupBox("Giros cortos y «aprender posición»")
        g = QtWidgets.QGridLayout(grupo)
        self.btn_jog_menos = self._boton("◀  Paso −", None, 34)
        self.btn_jog_mas = self._boton("Paso +  ▶", None, 34)
        self.spin_jog = QtWidgets.QSpinBox()
        self.spin_jog.setRange(10, 1000)
        self.spin_jog.setSingleStep(10)
        self.spin_jog.setValue(50)
        self.spin_jog.setSuffix(" ms")
        self.btn_jog_menos.clicked.connect(lambda: self._enviar(f"J,-{self.spin_jog.value()}"))
        self.btn_jog_mas.clicked.connect(lambda: self._enviar(f"J,+{self.spin_jog.value()}"))
        g.addWidget(self.btn_jog_menos, 0, 0)
        g.addWidget(QtWidgets.QLabel("Tamaño del paso:"), 0, 1, QtCore.Qt.AlignRight)
        g.addWidget(self.spin_jog, 0, 2)
        g.addWidget(self.btn_jog_mas, 0, 3)

        self.lbl_recorrido = QtWidgets.QLabel()
        f = self.lbl_recorrido.font()
        f.setPointSize(12)
        self.lbl_recorrido.setFont(f)
        self.btn_partida = QtWidgets.QPushButton("Empezar aquí (contador a 0)")
        self.btn_fijar_abierto = QtWidgets.QPushButton("Fijar aquí como ABIERTO")
        self.btn_fijar_cerrado = QtWidgets.QPushButton("Fijar aquí como CERRADO")
        self.btn_partida.clicked.connect(self._recorrido_a_cero)
        self.btn_fijar_abierto.clicked.connect(lambda: self._fijar_posicion("ABIERTO"))
        self.btn_fijar_cerrado.clicked.connect(lambda: self._fijar_posicion("CERRADO"))
        g.addWidget(self.lbl_recorrido, 1, 0, 1, 4)
        g.addWidget(self.btn_partida, 2, 0, 1, 2)
        g.addWidget(self.btn_fijar_abierto, 2, 2)
        g.addWidget(self.btn_fijar_cerrado, 2, 3)
        g.addWidget(self._nota(
            "Para enseñar la posición ABIERTA: con el shutter CERRADO pulsa «Empezar aquí», avanza "
            "con pasos hasta donde quieras que se pare y pulsa «Fijar aquí como ABIERTO». "
            "Para la CERRADA, igual pero partiendo de ABIERTO. Los pasos arrancan y paran el motor "
            "muchas veces, así que luego comprueba con «Probar» y corrige con −10/+10."), 3, 0, 1, 4)
        capa.addWidget(grupo)
        self._recorrido_a_cero()

        capa.addWidget(self._grupo_marcas())
        capa.addWidget(self.panel_manual)
        capa.addStretch()
        self.controles_manual = [self.btn_abrir, self.btn_cerrar, self.btn_jog_menos,
                                 self.btn_jog_mas, self.spin_jog, self.btn_partida,
                                 self.btn_fijar_abierto, self.btn_fijar_cerrado, self.panel_manual,
                                 self.grupo_marcas]
        return w

    def _grupo_marcas(self):
        """Posiciones marcadas: el Arduino lleva la cuenta de la posición y va
        a la marca ABIERTO o CERRADO esté donde esté."""
        grupo = QtWidgets.QGroupBox("Posiciones marcadas — ir a ABIERTO / CERRADO desde cualquier punto")
        self.grupo_marcas = grupo
        g = QtWidgets.QGridLayout(grupo)

        self.lbl_marcas = QtWidgets.QLabel("Marcas: ABIERTO = —   ·   CERRADO = —")
        f = self.lbl_marcas.font()
        f.setPointSize(11)
        self.lbl_marcas.setFont(f)
        g.addWidget(self.lbl_marcas, 0, 0, 1, 4)

        def boton(texto, orden, fila, col, ancho=1, color=None):
            b = self._boton(texto, color, 34) if color else QtWidgets.QPushButton(texto)
            b.clicked.connect(lambda: self._enviar(orden))
            g.addWidget(b, fila, col, 1, ancho)
            return b

        boton("Marcar aquí: ABIERTO", "MA", 1, 0, 2)
        boton("Marcar aquí: CERRADO", "MC", 1, 2, 2)
        boton("Ir a ABIERTO", "GA", 2, 0, 2, "#2ca02c")
        boton("Ir a CERRADO", "GC", 2, 2, 2, "#d62728")
        boton("Corregir: está ahora en ABIERTO", "AA", 3, 0, 2)
        boton("Corregir: está ahora en CERRADO", "AC", 3, 2, 2)

        g.addWidget(QtWidgets.QLabel("Factor de cierre:"), 4, 0)
        self.spin_factor = QtWidgets.QDoubleSpinBox()
        self.spin_factor.setRange(0.20, 5.00)
        self.spin_factor.setSingleStep(0.01)
        self.spin_factor.setDecimals(2)
        self.spin_factor.setValue(1.00)
        g.addWidget(self.spin_factor, 4, 1)
        # Se envía 0,4 s después del último cambio
        self._temporizador_factor = QtCore.QTimer(self)
        self._temporizador_factor.setSingleShot(True)
        self._temporizador_factor.setInterval(400)
        self._temporizador_factor.timeout.connect(
            lambda: self._enviar(f"F,{round(self.spin_factor.value() * 1000)}"))
        self.spin_factor.valueChanged.connect(lambda _v: self._temporizador_factor.start())
        boton("Guardar en el Arduino", "W", 4, 2, 2)

        g.addWidget(self._nota(
            "1) Lleva el shutter (con pasos) a la posición abierta y pulsa «Marcar aquí: ABIERTO»; "
            "haz lo mismo con la cerrada. 2) «Ir a…» gira lo justo desde donde esté. "
            "3) Elige «posiciones marcadas» arriba para que Abrir/Cerrar y el modo automático las usen. "
            "Si al ir a CERRADO se queda corto, sube el factor de cierre; si se pasa, bájalo. "
            "Si la cuenta se desvía, deja el shutter en una posición marcada y pulsa «Corregir». "
            "Guarda en el Arduino para no perder las marcas."), 5, 0, 1, 4)
        return grupo

    def _pestana_auto(self):
        w = QtWidgets.QWidget()
        capa = QtWidgets.QVBoxLayout(w)
        form = QtWidgets.QFormLayout()

        def spin(minimo, maximo, valor):
            s = QtWidgets.QDoubleSpinBox()
            s.setRange(minimo, maximo)
            s.setDecimals(1)
            s.setValue(valor)
            s.setSuffix(" s")
            return s

        self.spin_retardo = spin(0, 3600, 0)
        self.spin_expo = spin(0.5, 36000, 10)
        self.spin_rep = QtWidgets.QSpinBox()
        self.spin_rep.setRange(1, 1000)
        self.spin_rep.setValue(1)
        self.spin_pausa = spin(0, 3600, 5)
        form.addRow("Retardo antes de abrir:", self.spin_retardo)
        form.addRow("Tiempo de exposición (abierto):", self.spin_expo)
        form.addRow("Repeticiones:", self.spin_rep)
        form.addRow("Pausa entre repeticiones (cerrado):", self.spin_pausa)
        capa.addLayout(form)

        fila = QtWidgets.QHBoxLayout()
        self.btn_auto_iniciar = self._boton("Iniciar", "#1f77b4", 40)
        self.btn_auto_cancelar = self._boton("Cancelar y cerrar", "#7f7f7f", 40)
        self.btn_auto_iniciar.clicked.connect(self._auto_iniciar)
        self.btn_auto_cancelar.clicked.connect(lambda: self._auto_cancelar(cerrar=True))
        fila.addWidget(self.btn_auto_iniciar)
        fila.addWidget(self.btn_auto_cancelar)
        capa.addLayout(fila)

        self.lbl_auto = QtWidgets.QLabel("Inactivo")
        f = self.lbl_auto.font()
        f.setPointSize(14)
        self.lbl_auto.setFont(f)
        capa.addWidget(self.lbl_auto)
        capa.addWidget(self._nota(
            "La exposición se cuenta desde que el shutter termina de abrirse. "
            "«Cancelar y cerrar» detiene la secuencia y cierra el shutter. "
            "PARAR (pestaña Manual) detiene el motor al instante sin cerrarlo."))

        capa.addWidget(self.panel_auto)
        capa.addStretch()
        self.controles_auto = [self.spin_retardo, self.spin_expo, self.spin_rep,
                               self.spin_pausa, self.panel_auto]
        return w

    def _pestana_calibracion(self):
        w = QtWidgets.QWidget()
        capa = QtWidgets.QHBoxLayout(w)

        izquierda = QtWidgets.QVBoxLayout()
        form = QtWidgets.QFormLayout()
        self.spin_neutro = QtWidgets.QSpinBox()
        self.spin_neutro.setRange(500, 2500)
        self.spin_neutro.setSingleStep(5)
        self.spin_neutro.setSuffix(" µs")
        self.chk_invertir = QtWidgets.QCheckBox("«Abrir» gira en sentido − (invertir)")
        self.chk_arranque = QtWidgets.QCheckBox("Cerrar el shutter al arrancar el Arduino")
        form.addRow("Pulso neutro (parado):", self.spin_neutro)
        form.addRow("", self.chk_invertir)
        form.addRow("", self.chk_arranque)
        izquierda.addLayout(form)
        izquierda.addWidget(self._nota(
            "Duraciones y velocidades de apertura y cierre: en el panel «Posición de parada» "
            "de las pestañas Manual y Automático."))
        self.lbl_guardada = QtWidgets.QLabel("")
        izquierda.addWidget(self.lbl_guardada)

        botones = QtWidgets.QGridLayout()
        self.btn_aplicar = QtWidgets.QPushButton("Enviar al Arduino (probar)")
        self.btn_guardar = QtWidgets.QPushButton("Guardar en el Arduino (permanente)")
        self.btn_leer = QtWidgets.QPushButton("Leer del Arduino")
        self.btn_defecto = QtWidgets.QPushButton("Valores por defecto")
        self.btn_neutro = QtWidgets.QPushButton("Probar neutro (2 s)")
        self.btn_cargar = QtWidgets.QPushButton("Cargar del archivo")
        self.btn_aplicar.clicked.connect(self._aplicar_config)
        self.btn_guardar.clicked.connect(self._guardar_config)
        self.btn_leer.clicked.connect(lambda: self._enviar("G"))
        self.btn_defecto.clicked.connect(lambda: self._enviar("R"))
        self.btn_neutro.clicked.connect(lambda: self._enviar("Z,2000"))
        self.btn_cargar.clicked.connect(self._cargar_archivo)
        botones.addWidget(self.btn_aplicar, 0, 0)
        botones.addWidget(self.btn_guardar, 0, 1)
        botones.addWidget(self.btn_leer, 1, 0)
        botones.addWidget(self.btn_defecto, 1, 1)
        botones.addWidget(self.btn_neutro, 2, 0)
        botones.addWidget(self.btn_cargar, 2, 1)
        izquierda.addLayout(botones)
        izquierda.addStretch()
        capa.addLayout(izquierda, stretch=3)

        ayuda = QtWidgets.QLabel(
            "<b>Cómo calibrar</b><ol>"
            "<li><b>Neutro:</b> pulsa «Probar neutro». El motor NO debe moverse. "
            "Si se arrastra, cambia el neutro de 5 en 5 µs y vuelve a probar.</li>"
            "<li><b>Sentido:</b> en «Manual», da pasos cortos. "
            "Si «Abrir» cierra, marca «invertir».</li>"
            "<li><b>Posiciones:</b> en «Manual», usa «aprender posición» o ajusta las "
            "duraciones con −10/+10 hasta que abra y cierre donde quieres.</li>"
            "<li><b>Guardar:</b> cuando funcione, marca «Cerrar al arrancar» y pulsa "
            "«Guardar en el Arduino».</li></ol>"
            "Sin guardar, los cambios se pierden si el Arduino se reinicia.")
        ayuda.setWordWrap(True)
        ayuda.setTextFormat(QtCore.Qt.RichText)
        ayuda.setStyleSheet("color:#333; background:#f4f4f4; padding:8px; border-radius:6px;")
        capa.addWidget(ayuda, stretch=2)

        self.controles_calibracion = [
            self.spin_neutro, self.chk_invertir, self.chk_arranque, self.btn_aplicar,
            self.btn_guardar, self.btn_leer, self.btn_defecto, self.btn_neutro, self.btn_cargar]
        return w

    # ==================================================================
    # Utilidades de la interfaz
    # ==================================================================
    def _mostrar_conexion(self, texto, color):
        self.lbl_conexion.setText(
            f'<span style="color:{color}; font-size:18px;">●</span> <b>{html.escape(texto)}</b>')

    def _mostrar_estado(self, estado):
        texto, color = ESTADOS.get(estado, (estado, "#7f7f7f"))
        self.lbl_estado.setText(texto)
        self.lbl_estado.setStyleSheet(f"color:{color};")

    def _registrar(self, texto, color="#222"):
        hora = time.strftime("%H:%M:%S")
        self.registro.appendHtml(
            f'<span style="color:#888;">{hora}</span> '
            f'<span style="color:{color};">{html.escape(texto)}</span>')

    def _activar_controles(self, conectado):
        auto = self.auto_fase is not None
        for c in self.controles_manual + self.controles_calibracion:
            c.setEnabled(conectado and not auto)
        for c in self.controles_auto:
            c.setEnabled(not auto)
        # Durante el automático se puede seguir afinando la posición de parada
        self.panel_auto.setEnabled(conectado)
        self.btn_parar.setEnabled(conectado)
        self.btn_auto_iniciar.setEnabled(conectado and not auto)
        self.btn_auto_cancelar.setEnabled(auto)
        self.txt_orden.setEnabled(conectado)
        self.btn_orden.setEnabled(conectado)

    def _enviar(self, orden):
        # Los giros cortos (J,+ms / J,-ms) cuentan para «aprender posición»
        if orden.upper().startswith("J,"):
            try:
                ms = int(orden.split(",", 1)[1])
            except ValueError:
                ms = 0
            if ms:
                sentido_abrir = -1 if self.cfg.get("I") == "1" else 1
                sentido = 1 if ms > 0 else -1
                self.recorrido_ms += abs(ms) if sentido == sentido_abrir else -abs(ms)
                self._mostrar_recorrido()
        self.conexion.enviar(orden)

    def _enviar_orden_manual(self):
        orden = self.txt_orden.text().strip()
        if orden:
            self._enviar(orden)
            self.txt_orden.clear()

    def _usa_marcas(self):
        # Se lee de los ajustes (los comparte con la ventana principal)
        return self.ajustes.value("modo_abrir_cerrar", "duracion") == "posicion"

    def showEvent(self, evento):
        # Al mostrarse: sincronizar el modo y pedir al Arduino su estado actual
        indice = self.cmb_modo.findData(self.ajustes.value("modo_abrir_cerrar", "duracion"))
        self.cmb_modo.blockSignals(True)
        self.cmb_modo.setCurrentIndex(max(0, indice))
        self.cmb_modo.blockSignals(False)
        if self.conexion.esta_conectado():
            self.conexion.enviar("?")
        super().showEvent(evento)

    def _abrir_cerrar(self, orden):
        """Abrir ("O") o cerrar ("C") según el modo elegido: por duración fija
        o yendo a la posición marcada (GA / GC)."""
        # Antes de mover, enviar cualquier ajuste de posición que esté pendiente
        for panel in self.paneles:
            panel.enviar_pendientes()
        if self._usa_marcas():
            orden = "GA" if orden == "O" else "GC"
        self._enviar(orden)

    # ==================================================================
    # «Aprender posición»
    # ==================================================================
    def _recorrido_a_cero(self):
        self.recorrido_ms = 0
        self._mostrar_recorrido()

    def _mostrar_recorrido(self):
        r = self.recorrido_ms
        if r > 0:
            texto = f"Recorrido desde el punto de partida: <b>{r} ms</b> en sentido de ABRIR"
        elif r < 0:
            texto = f"Recorrido desde el punto de partida: <b>{-r} ms</b> en sentido de CERRAR"
        else:
            texto = "Recorrido desde el punto de partida: <b>0 ms</b>"
        self.lbl_recorrido.setText(texto)

    def _fijar_posicion(self, cual):
        r = self.recorrido_ms
        if cual == "ABIERTO":
            if r <= 0:
                self._aviso("Para fijar ABIERTO, el recorrido tiene que ir en sentido de ABRIR "
                            "(parte de CERRADO y avanza hacia la apertura).")
                return
            clave, valor, estado = "DA", r, "ABIERTO"
        else:
            if r >= 0:
                self._aviso("Para fijar CERRADO, el recorrido tiene que ir en sentido de CERRAR "
                            "(parte de ABIERTO y avanza hacia el cierre).")
                return
            clave, valor, estado = "DC", -r, "CERRADO"
        valor = max(20, min(3000, valor))
        self._enviar(f"{clave},{valor}")
        self._registrar(f"Posición {estado} aprendida: {valor} ms", "#6a1b9a")
        self.statusBar().showMessage(
            f"Duración de {'apertura' if clave == 'DA' else 'cierre'} = {valor} ms. "
            "Compruébalo con «Probar» y guarda en Calibración cuando esté bien.", 8000)
        self._recorrido_a_cero()

    def _aviso(self, texto):
        QtWidgets.QMessageBox.information(self, "Aprender posición", texto)

    # ==================================================================
    # Eventos de la conexión
    # ==================================================================
    def _al_buscar(self, puerto):
        self._mostrar_conexion(f"Buscando Arduino… (probando {puerto})", "#ff7f0e")

    def _al_conectar(self, puerto, version):
        self._mostrar_conexion(f"Conectado — {puerto} — firmware {version}", "#2ca02c")
        self._registrar(f"Conectado a {puerto} (firmware {version})", "#2ca02c")
        self._activar_controles(True)

    def _al_desconectar(self, motivo):
        self._mostrar_conexion(f"Desconectado — {motivo}. Reintentando…", "#d62728")
        self._registrar(f"Desconectado: {motivo}", "#d62728")
        if self.auto_fase is not None:
            self._auto_cancelar(cerrar=False, motivo="se perdió la conexión")
        self._cambiar_estado("DESCONOCIDO")
        self._activar_controles(False)

    def _al_recibir(self, linea):
        partes = linea.split(",")
        tipo = partes[0]
        # Las temperaturas llegan varias veces por segundo: al registro solo si se pide
        if tipo != "T" or self.chk_log_temp.isChecked():
            color = "#b00020" if tipo == "ERR" else "#222"
            self._registrar(f"← {linea}", color)

        if tipo == "T" and len(partes) >= 3:
            try:
                termopar, placa = float(partes[1]), float(partes[2])
            except ValueError:
                return
            self.lbl_temp.setText(f"Temperatura: {termopar:.2f} °C   (placa {placa:.2f} °C)")
            self.lbl_temp.setStyleSheet("")
            return
        if tipo == "ERR" and "MCP9600" in linea:
            self.lbl_temp.setText("Temperatura: ⚠ el MCP9600 no responde")
            self.lbl_temp.setStyleSheet("color:#b00020;")
        if tipo == "SH" and len(partes) > 1:
            self._cambiar_estado(partes[1])
        elif tipo == "POS" and len(partes) > 1:
            if partes[1] == "?":
                self.lbl_posicion.setText("Posición estimada: desconocida (marca una posición o usa «Corregir»)")
            else:
                self.lbl_posicion.setText(f"Posición estimada: {partes[1]} ms (en sentido de abrir)")
        elif tipo == "ERR" and self.auto_fase in ("abriendo", "cerrando"):
            # p. ej. «posición desconocida» al usar posiciones marcadas
            self._auto_cancelar(cerrar=False, motivo=",".join(partes[1:]))
        elif tipo == "CFG":
            self._leer_cfg(partes[1:])
        elif tipo == "ERR":
            self.statusBar().showMessage(f"Error del Arduino: {','.join(partes[1:])}", 8000)

    # ==================================================================
    # Estado del shutter y cronómetro
    # ==================================================================
    def _cambiar_estado(self, nuevo):
        anterior = self.estado
        ahora = time.monotonic()
        if nuevo == "ABIERTO" and self.t_apertura is None:
            self.t_apertura = ahora
        if anterior == "ABIERTO" and nuevo != "ABIERTO" and self.t_apertura is not None:
            self.total_abierto += ahora - self.t_apertura
            self.t_apertura = None
        self.estado = nuevo
        self._mostrar_estado(nuevo)
        self._auto_evento_estado(nuevo)

    def _poner_crono_a_cero(self):
        self.total_abierto = 0.0
        if self.t_apertura is not None:
            self.t_apertura = time.monotonic()

    def _tic(self):
        ahora = time.monotonic()
        abierto = (ahora - self.t_apertura) if self.t_apertura is not None else 0.0
        self.lbl_abierto_ahora.setText(formato_tiempo(abierto))
        self.lbl_total.setText(formato_tiempo(self.total_abierto + abierto))
        self._auto_tic(ahora)

    def _parar(self):
        if self.auto_fase is not None:
            self._auto_cancelar(cerrar=False, motivo="PARAR pulsado")
        self._enviar("S")

    # ==================================================================
    # Modo automático (máquina de estados sencilla)
    #   espera -> abriendo -> abierto -> cerrando -> pausa -> abriendo ...
    # ==================================================================
    def _auto_iniciar(self):
        if not self.conexion.esta_conectado():
            return
        self.panel_auto.enviar_pendientes()
        self.auto_ciclo = 1
        self._registrar(
            f"Automático: retardo {self.spin_retardo.value():.1f} s, exposición "
            f"{self.spin_expo.value():.1f} s, {self.spin_rep.value()} repetición(es)", "#6a1b9a")
        if self.spin_retardo.value() > 0:
            self._auto_fase("espera", self.spin_retardo.value())
        else:
            self._auto_abrir()
        self._activar_controles(True)

    def _auto_fase(self, fase, segundos=0.0):
        self.auto_fase = fase
        self.auto_fin_fase = time.monotonic() + segundos

    def _margen_movimiento(self, clave):
        # Duración del giro + 3 s para recibir la confirmación del Arduino.
        # Con posiciones marcadas el giro puede durar hasta 3 s.
        if self._usa_marcas():
            return 3.0 + 3
        return int(self.cfg.get(clave, 3000)) / 1000 + 3

    def _auto_abrir(self):
        self._abrir_cerrar("O")
        self._auto_fase("abriendo", self._margen_movimiento("DA"))

    def _auto_cerrar(self):
        self._abrir_cerrar("C")
        self._auto_fase("cerrando", self._margen_movimiento("DC"))

    def _auto_evento_estado(self, estado):
        if self.auto_fase == "abriendo" and estado == "ABIERTO":
            self._auto_fase("abierto", self.spin_expo.value())
        elif self.auto_fase == "cerrando" and estado == "CERRADO":
            if self.auto_ciclo < self.spin_rep.value():
                self.auto_ciclo += 1
                self._auto_fase("pausa", self.spin_pausa.value())
            else:
                self._auto_terminar("Secuencia completada")
        elif self.auto_fase in ("abierto", "espera", "pausa") and estado == "DESCONOCIDO":
            self._auto_cancelar(cerrar=False, motivo="el shutter se paró")

    def _auto_tic(self, ahora):
        fase = self.auto_fase
        if fase is None:
            return
        resta = self.auto_fin_fase - ahora
        ciclo = f"[{self.auto_ciclo}/{self.spin_rep.value()}]"
        if fase == "espera":
            self.lbl_auto.setText(f"{ciclo} Abriendo dentro de {formato_tiempo(resta)}")
            if resta <= 0:
                self._auto_abrir()
        elif fase == "abierto":
            self.lbl_auto.setText(f"{ciclo} ABIERTO — cierra dentro de {formato_tiempo(resta)}")
            if resta <= 0:
                self._auto_cerrar()
        elif fase == "pausa":
            self.lbl_auto.setText(f"{ciclo} Pausa — abre dentro de {formato_tiempo(resta)}")
            if resta <= 0:
                self._auto_abrir()
        elif fase in ("abriendo", "cerrando"):
            self.lbl_auto.setText(f"{ciclo} {'Abriendo' if fase == 'abriendo' else 'Cerrando'}…")
            if resta <= 0:
                self._auto_cancelar(cerrar=False, motivo="el Arduino no confirmó el movimiento")
                self._enviar("S")

    def _auto_terminar(self, texto):
        self.auto_fase = None
        self.lbl_auto.setText(texto)
        self._registrar(f"Automático: {texto}", "#6a1b9a")
        self._activar_controles(self.conexion.esta_conectado())

    def _auto_cancelar(self, cerrar, motivo="cancelado por el usuario"):
        if self.auto_fase is None:
            return
        self._auto_terminar(f"Cancelado ({motivo})")
        if cerrar and self.estado != "CERRADO":
            self._abrir_cerrar("C")

    # ==================================================================
    # Configuración
    # ==================================================================
    def _leer_cfg(self, campos):
        valores = {}
        for campo in campos:
            if "=" in campo:
                clave, valor = campo.split("=", 1)
                valores[clave] = valor
        self.cfg.update(valores)
        try:
            self.spin_neutro.setValue(int(valores["N"]))
            self.chk_invertir.setChecked(valores["I"] == "1")
            self.chk_arranque.setChecked(valores["B"] == "1")
        except (KeyError, ValueError):
            return
        for panel in self.paneles:
            panel.actualizar(valores)
        if "F" in valores and not self._temporizador_factor.isActive():
            self.spin_factor.blockSignals(True)
            self.spin_factor.setValue(int(valores["F"]) / 1000)
            self.spin_factor.blockSignals(False)
        ma, mc = valores.get("MA", "-"), valores.get("MC", "-")
        self.lbl_marcas.setText(
            f"Marcas: ABIERTO = {'—' if ma == '-' else ma + ' ms'}   ·   "
            f"CERRADO = {'—' if mc == '-' else mc + ' ms'}")
        if valores.get("G") == "1":
            self.lbl_guardada.setText("✔ Esta configuración está guardada en el Arduino.")
            self.lbl_guardada.setStyleSheet("color:#2ca02c;")
        else:
            self.lbl_guardada.setText("⚠ Sin guardar: se perderá si el Arduino se reinicia.")
            self.lbl_guardada.setStyleSheet("color:#ff7f0e;")

    def _config_actual(self):
        posicion = self.panel_manual.valores()
        return {
            "neutro_us": self.spin_neutro.value(),
            "velocidad_abrir_us": posicion["PA"],
            "velocidad_cerrar_us": posicion["PC"],
            "duracion_abrir_ms": posicion["DA"],
            "duracion_cerrar_ms": posicion["DC"],
            "invertir": self.chk_invertir.isChecked(),
            "cerrar_al_arrancar": self.chk_arranque.isChecked(),
        }

    def _aplicar_config(self):
        for panel in self.paneles:
            panel.enviar_pendientes()
        c = self._config_actual()
        for orden in (f"N,{c['neutro_us']}",
                      f"I,{int(c['invertir'])}", f"B,{int(c['cerrar_al_arrancar'])}"):
            self._enviar(orden)
        self._guardar_archivo(c)

    def _guardar_config(self):
        self._aplicar_config()
        self._enviar("W")

    def _guardar_archivo(self, c):
        try:
            ARCHIVO_CONFIG.write_text(json.dumps(c, indent=2, ensure_ascii=False), encoding="utf-8")
            self.statusBar().showMessage(f"Configuración guardada en {ARCHIVO_CONFIG}", 5000)
        except OSError as e:
            self.statusBar().showMessage(f"No se pudo guardar {ARCHIVO_CONFIG}: {e}", 8000)

    def _cargar_archivo(self):
        try:
            c = json.loads(ARCHIVO_CONFIG.read_text(encoding="utf-8"))
            self.spin_neutro.setValue(int(c["neutro_us"]))
            self.chk_invertir.setChecked(bool(c["invertir"]))
            self.chk_arranque.setChecked(bool(c["cerrar_al_arrancar"]))
            ordenes = [f"PA,{int(c['velocidad_abrir_us'])}", f"PC,{int(c['velocidad_cerrar_us'])}",
                       f"DA,{int(c['duracion_abrir_ms'])}", f"DC,{int(c['duracion_cerrar_ms'])}"]
        except (OSError, ValueError, KeyError) as e:
            self.statusBar().showMessage(f"No se pudo leer {ARCHIVO_CONFIG}: {e}", 8000)
            return
        for orden in ordenes:
            self._enviar(orden)
        self.statusBar().showMessage(
            "Posiciones cargadas del archivo y enviadas. Pulsa «Enviar al Arduino» para el "
            "neutro y las casillas, y «Guardar» para hacerlo permanente.", 8000)

    # ==================================================================
    def closeEvent(self, evento):
        # Con conexión compartida, la ventana solo se oculta (la principal sigue usándola)
        if self._conexion_propia:
            self.reloj.stop()
            self.conexion.detener()
        super().closeEvent(evento)
