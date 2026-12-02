"""
Prueba del firmware de la evaporadora por consola (sin interfaz gráfica).

Busca el Arduino (o usa el puerto indicado), muestra todo lo que envía y deja
escribir órdenes a mano. Sirve para comprobar el firmware sin abrir la app.

Uso:
    app\\.venv\\Scripts\\python app\\prueba_consola.py              (detecta el puerto)
    app\\.venv\\Scripts\\python app\\prueba_consola.py COM8         (puerto fijo)
    app\\.venv\\Scripts\\python app\\prueba_consola.py --segundos 10   (solo escucha 10 s y sale)

Órdenes útiles (ver docs/protocolo.md):
    ?   identificarse        G   ver configuración     TP,1000   temperatura cada 1 s
    O / C   abrir / cerrar   S   parar                 J,+100    giro corto
Para salir: escribe "salir" o pulsa Ctrl+C.
"""
import argparse
import sys
import threading
import time

import serial
from serial.tools import list_ports

BAUDIOS = 115200


def identificar(puerto):
    """Abre el puerto y comprueba que es nuestro Arduino. Devuelve el Serial o None."""
    try:
        s = serial.Serial(puerto, BAUDIOS, timeout=0.1)
    except serial.SerialException:
        return None
    fin = time.time() + 4
    proximo_ping = time.time() + 1.8          # el UNO se reinicia al abrir el puerto
    while time.time() < fin:
        if time.time() >= proximo_ping:
            s.write(b"?\n")
            proximo_ping = time.time() + 0.7
        linea = s.readline().decode(errors="replace").strip()
        if linea.startswith("ID,EVAPORADORA"):
            print(f"Conectado a {puerto}: {linea}")
            return s
    s.close()
    return None


def buscar():
    for p in list_ports.comports():
        if p.vid is None:                     # ignorar puertos Bluetooth
            continue
        print(f"Probando {p.device} ({p.description})…")
        s = identificar(p.device)
        if s:
            return s
    return None


def escuchar(s, parar):
    """Hilo que imprime todo lo que llega del Arduino."""
    t0 = time.time()
    while not parar.is_set():
        try:
            linea = s.readline().decode(errors="replace").strip()
        except serial.SerialException as e:
            print(f"\n*** Se perdió la conexión: {e}")
            parar.set()
            return
        if linea:
            print(f"{time.time() - t0:8.2f}  ← {linea}")


def main():
    ap = argparse.ArgumentParser(description="Prueba del firmware de la evaporadora")
    ap.add_argument("puerto", nargs="?", help="puerto serie (p. ej. COM8); si no, se busca")
    ap.add_argument("--segundos", type=float, help="solo escuchar N segundos y salir")
    args = ap.parse_args()

    s = identificar(args.puerto) if args.puerto else buscar()
    if not s:
        print("No se encontró el Arduino con el firmware de la evaporadora.")
        sys.exit(1)

    parar = threading.Event()
    hilo = threading.Thread(target=escuchar, args=(s, parar), daemon=True)
    hilo.start()
    s.write(b"?\n")

    try:
        if args.segundos:
            time.sleep(args.segundos)
        else:
            print('Escribe órdenes y pulsa Intro ("salir" para terminar).')
            while not parar.is_set():
                orden = input().strip()
                if orden.lower() in ("salir", "exit", "q"):
                    break
                if orden:
                    s.write((orden + "\n").encode())
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        parar.set()
        s.close()


if __name__ == "__main__":
    main()
