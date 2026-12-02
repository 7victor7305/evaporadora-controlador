"""
Panel "Posición de parada": ajusta dónde se queda el shutter al abrir y al cerrar.

El motor no tiene sensor de posición: el punto donde se para depende de
cuánto tiempo gira (duración) y a qué velocidad (pulso sobre el neutro).
Apertura y cierre se ajustan por separado porque la gravedad ayuda en un
sentido y frena en el otro.

Los cambios se envían solos al Arduino 0,4 s después de tocar un valor
(así, si se pulsa +10 varias veces seguidas, solo se envía el valor final).
Se aplican al momento pero NO se guardan en la EEPROM hasta pulsar
«Guardar en el Arduino».

La ventana usa este panel dos veces (pestañas Manual y Automático); las dos
copias se mantienen iguales porque ambas se actualizan con cada CFG del Arduino.
"""
from PySide6 import QtCore, QtWidgets


class PanelPosicion(QtWidgets.QGroupBox):
    orden = QtCore.Signal(str)          # orden para el Arduino, p. ej. "DA,1250"

    # (clave del protocolo, rango, paso)
    DURACION = (20, 3000, 5)
    VELOCIDAD = (10, 1000, 10)

    def __init__(self, parent=None):
        super().__init__("Posición de parada — dónde cae al pulsar Abrir / Cerrar", parent)
        self._pendientes = set()
        self._spins = {}

        rejilla = QtWidgets.QGridLayout(self)
        rejilla.addWidget(QtWidgets.QLabel("<b>Duración del giro</b>"), 0, 1, 1, 3, QtCore.Qt.AlignCenter)
        rejilla.addWidget(QtWidgets.QLabel("<b>Velocidad</b>"), 0, 4, QtCore.Qt.AlignCenter)

        self._fila(rejilla, 1, "Apertura:", "DA", "PA", "Probar abrir", "O")
        self._fila(rejilla, 2, "Cierre:", "DC", "PC", "Probar cerrar", "C")

        nota = QtWidgets.QLabel(
            "Más duración → el shutter gira más antes de pararse. La velocidad es cuánto se "
            "aparta el pulso del neutro (más µs = más rápido). Los cambios se aplican al "
            "momento; pulsa «Guardar en el Arduino» (pestaña Calibración) para que sean permanentes.")
        nota.setWordWrap(True)
        nota.setStyleSheet("color:#555;")
        rejilla.addWidget(nota, 3, 0, 1, 6)

        # Temporizador para agrupar cambios rápidos antes de enviarlos
        self._temporizador = QtCore.QTimer(self)
        self._temporizador.setSingleShot(True)
        self._temporizador.setInterval(400)
        self._temporizador.timeout.connect(self.enviar_pendientes)

    def _fila(self, rejilla, fila, texto, clave_dur, clave_vel, texto_probar, orden_probar):
        rejilla.addWidget(QtWidgets.QLabel(texto), fila, 0)

        dur = QtWidgets.QSpinBox()
        dur.setRange(*self.DURACION[:2])
        dur.setSingleStep(self.DURACION[2])
        dur.setSuffix(" ms")
        dur.setMinimumWidth(95)
        menos = QtWidgets.QPushButton("−10")
        mas = QtWidgets.QPushButton("+10")
        for b in (menos, mas):
            b.setMaximumWidth(48)
        menos.clicked.connect(lambda: dur.setValue(dur.value() - 10))
        mas.clicked.connect(lambda: dur.setValue(dur.value() + 10))

        vel = QtWidgets.QSpinBox()
        vel.setRange(*self.VELOCIDAD[:2])
        vel.setSingleStep(self.VELOCIDAD[2])
        vel.setSuffix(" µs")
        vel.setMinimumWidth(90)

        probar = QtWidgets.QPushButton(texto_probar)
        probar.clicked.connect(lambda: self._probar(orden_probar))

        rejilla.addWidget(menos, fila, 1)
        rejilla.addWidget(dur, fila, 2)
        rejilla.addWidget(mas, fila, 3)
        rejilla.addWidget(vel, fila, 4)
        rejilla.addWidget(probar, fila, 5)

        for clave, spin in ((clave_dur, dur), (clave_vel, vel)):
            self._spins[clave] = spin
            spin.valueChanged.connect(lambda _v, c=clave: self._cambiado(c))

    # ------------------------------------------------------------------
    def _cambiado(self, clave):
        self._pendientes.add(clave)
        self._temporizador.start()

    def enviar_pendientes(self):
        self._temporizador.stop()
        for clave in sorted(self._pendientes):
            self.orden.emit(f"{clave},{self._spins[clave].value()}")
        self._pendientes.clear()

    def _probar(self, orden):
        self.enviar_pendientes()          # primero, los cambios que falten por enviar
        self.orden.emit(orden)

    def actualizar(self, valores: dict):
        """Pone en los campos los valores recibidos del Arduino (CFG)."""
        for clave, spin in self._spins.items():
            if clave in valores and clave not in self._pendientes:
                spin.blockSignals(True)
                spin.setValue(int(valores[clave]))
                spin.blockSignals(False)

    def valores(self) -> dict:
        return {clave: spin.value() for clave, spin in self._spins.items()}
