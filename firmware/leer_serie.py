"""
Utilidad de desarrollo: abre el puerto serie, espera a que el Arduino se
reinicie y muestra lo que llega durante unos segundos.

Uso:
    app\\.venv\\Scripts\\python firmware\\leer_serie.py COM8 [segundos] [comando ...]

Los comandos opcionales se envían (uno por línea) después de esperar el reinicio.
"""
import sys
import time

import serial

puerto = sys.argv[1] if len(sys.argv) > 1 else "COM8"
segundos = float(sys.argv[2]) if len(sys.argv) > 2 else 8
comandos = sys.argv[3:]

with serial.Serial(puerto, 115200, timeout=0.2) as s:
    time.sleep(2.0)  # al abrir el puerto, el UNO se reinicia
    for c in comandos:
        s.write((c + "\n").encode())
        time.sleep(0.3)
    fin = time.time() + segundos
    while time.time() < fin:
        linea = s.readline().decode(errors="replace").rstrip()
        if linea:
            print(f"{time.time() % 1000:8.2f}  {linea}")
