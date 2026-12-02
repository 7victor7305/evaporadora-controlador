"""
Conexión serie con el Arduino de la evaporadora.

Todo el trabajo con el puerto se hace en un hilo aparte (QThread) para que la
interfaz nunca se congele. La interfaz se comunica con este hilo así:
    - conexion.enviar("O")         -> manda una orden al Arduino
    - señal linea_recibida(str)    -> cada línea que llega del Arduino
    - señales conectado / desconectado / buscando -> estado de la conexión

Detección automática: se prueban los puertos USB (los Bluetooth se ignoran).
En cada uno se espera el saludo del Arduino o se le pregunta con "?" hasta que
responda "ID,EVAPORADORA,<versión>". Si se pierde la conexión, se vuelve a
buscar sola cada 2 s.
"""
import queue
import time

import serial
from serial.tools import list_ports
from PySide6 import QtCore

BAUDIOS = 115200
ID_ESPERADO = "ID,EVAPORADORA"


class ConexionArduino(QtCore.QThread):
    conectado = QtCore.Signal(str, str)      # puerto, versión del firmware
    desconectado = QtCore.Signal(str)        # motivo
    buscando = QtCore.Signal(str)            # puerto que se está probando
    linea_recibida = QtCore.Signal(str)
    linea_enviada = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cola = queue.Queue()
        self._activo = True
        self._serie = None
        self._buffer = b""
        self._forzar_reconexion = False
        self.puerto = None                   # último puerto que funcionó
        self.version = None                  # versión del firmware conectado

    # ------------------------------------------------------------------
    # Funciones para la interfaz (se pueden llamar desde el hilo principal)
    # ------------------------------------------------------------------
    def esta_conectado(self) -> bool:
        return self._serie is not None

    def enviar(self, orden: str):
        """Pone una orden en la cola. Si no hay conexión, se descarta."""
        orden = orden.strip()
        if orden and self._serie is not None:
            self._cola.put(orden)

    def reconectar(self):
        self._forzar_reconexion = True

    def detener(self):
        """Termina el hilo y cierra el puerto (llamar al cerrar la ventana)."""
        self._activo = False
        self.wait(6000)

    # ------------------------------------------------------------------
    # Bucle del hilo
    # ------------------------------------------------------------------
    def run(self):
        while self._activo:
            if self._serie is None:
                if not self._buscar():
                    self._esperar(2.0)
                continue
            if self._forzar_reconexion:
                self._forzar_reconexion = False
                self._cerrar("Reconexión solicitada")
                continue
            try:
                self._atender()
            except (serial.SerialException, OSError) as e:
                self._cerrar(f"Se perdió la conexión ({e.__class__.__name__})")
        self._cerrar(None)

    def _esperar(self, segundos):
        fin = time.time() + segundos
        while self._activo and time.time() < fin:
            time.sleep(0.1)

    def _atender(self):
        # 1) Enviar las órdenes pendientes
        while not self._cola.empty():
            orden = self._cola.get_nowait()
            self._serie.write((orden + "\n").encode("ascii", "replace"))
            self.linea_enviada.emit(orden)
        # 2) Leer lo que haya llegado (espera como mucho el timeout de 50 ms)
        datos = self._serie.read(self._serie.in_waiting or 1)
        if datos:
            self._buffer += datos
            self._emitir_lineas()

    def _emitir_lineas(self):
        while b"\n" in self._buffer:
            linea, self._buffer = self._buffer.split(b"\n", 1)
            texto = linea.decode("utf-8", "replace").strip()
            if texto:
                self.linea_recibida.emit(texto)

    def _cerrar(self, motivo):
        if self._serie is not None:
            try:
                self._serie.close()
            except (serial.SerialException, OSError):
                pass
            self._serie = None
            if motivo:
                self.desconectado.emit(motivo)
        # Las órdenes que no se llegaron a enviar se descartan: sería peligroso
        # que un "Abrir" antiguo se ejecutara al reconectar.
        self._vaciar_cola()

    def _vaciar_cola(self):
        while not self._cola.empty():
            self._cola.get_nowait()

    # ------------------------------------------------------------------
    # Búsqueda automática del Arduino
    # ------------------------------------------------------------------
    def _candidatos(self):
        # Solo puertos USB (los Bluetooth no tienen VID y tardan en abrirse)
        puertos = [p for p in list_ports.comports() if p.vid is not None]
        puertos.sort(key=lambda p: p.device != self.puerto)  # primero el último que funcionó
        return puertos

    def _buscar(self) -> bool:
        for p in self._candidatos():
            if not self._activo:
                return False
            self.buscando.emit(p.device)
            try:
                s = serial.Serial(p.device, BAUDIOS, timeout=0.05, write_timeout=1)
            except (serial.SerialException, OSError):
                continue  # puerto ocupado por otro programa o inexistente
            try:
                resultado = self._identificar(s)
            except (serial.SerialException, OSError):
                resultado = None
            if resultado:
                version, resto = resultado
                self._serie = s
                self._buffer = resto
                self.puerto = p.device
                self.version = version
                self._vaciar_cola()
                self.conectado.emit(p.device, version)
                self._emitir_lineas()
                return True
            s.close()
        return False

    def _identificar(self, s):
        """Espera el saludo del Arduino o lo pregunta con '?'.
        Devuelve (versión, bytes sobrantes) o None si no es nuestro Arduino."""
        # Al abrir el puerto, el UNO se reinicia y tarda ~1,6 s en arrancar.
        ahora = time.time()
        fin = ahora + 4.0
        proximo_ping = ahora + 1.8
        buf = b""
        while self._activo and time.time() < fin:
            if time.time() >= proximo_ping:
                s.write(b"?\n")
                proximo_ping = time.time() + 0.7
            buf += s.read(s.in_waiting or 1)
            while b"\n" in buf:
                linea, buf = buf.split(b"\n", 1)
                texto = linea.decode("utf-8", "replace").strip()
                if texto.startswith(ID_ESPERADO):
                    partes = texto.split(",")
                    version = partes[2] if len(partes) > 2 else "?"
                    return version, buf
        return None
