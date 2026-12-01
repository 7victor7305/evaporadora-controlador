# Controlador de la evaporadora de moléculas orgánicas

Grupo de Nanofísica — Universidad de Alicante.

Este proyecto vuelve a poner en marcha el sistema de control de la evaporadora en vacío
que se describe en la memoria de prácticas de Andrés Martínez García (tutor: Dr. Carlos Sabater).
La Raspberry Pi 3 original se sustituye por un **Arduino UNO** y una **aplicación de escritorio en Python**.

## Arquitectura

```
[Termopar] → [MCP9600] --I2C--> [Arduino UNO] <--USB serie--> [App de escritorio (Python)]
[Servo del shutter] <--PWM------ [Arduino UNO]
```

- La fuente de corriente de la bombilla de tántalo y la bomba de vacío son **manuales**:
  no se conectan al Arduino. La intensidad (A) y la presión (hPa) se anotan a mano en la app.
- El servo de 9 g está **modificado**: no tiene engranajes y el potenciómetro se ha sustituido por dos
  resistencias de 10 kΩ. Por eso funciona como un motor de rotación continua con tres estados:
  parado, giro en un sentido y giro en el otro. Para abrir o cerrar se gira algo más de 1 s y se para.

## Conexiones (Arduino UNO)

| Componente | Cable / pin del componente | Pin del Arduino |
|---|---|---|
| MCP9600 | SDA | A4 (o el pin SDA junto a AREF) |
| MCP9600 | SCL | A5 (o el pin SCL junto a AREF) |
| MCP9600 | VIN / VCC | 5V |
| MCP9600 | GND | GND |
| Servo | Rojo | 5V |
| Servo | Negro / marrón | GND |
| Servo | Amarillo / naranja (señal) | **D9** |

> ⚠️ **Respeta la polaridad del servo: si inviertes rojo y negro, el motor se rompe.**
> ⚠️ La fuente de alimentación de la bombilla **no** se conecta al Arduino.

## Estructura

```
firmware/   Sketches de Arduino (pruebas de cada fase y firmware definitivo)
app/        Aplicación de escritorio en Python (PySide6 + pyqtgraph + pyserial)
web/        Página de descarga (GitHub Pages)
docs/       Guía de uso y de conexiones
```

## Plan de trabajo

Cada fase se valida con el hardware real antes de pasar a la siguiente.

- [x] **Fase 0 – Entorno**: arduino-cli, entorno de Python, estructura y git.
- [ ] **Fase 1 – Termopar**: escáner I2C (MCP9600 en 0x67) y lectura mínima de la temperatura.
- [ ] **Fase 2 – Servo**: sketch de calibración por serie (pulso neutro, duración del giro y sentido de apertura).
- [ ] **Fase 3 – Firmware definitivo**: protocolo serie y script de prueba en Python.
- [ ] **Fase 4 – App de escritorio**: conexión y lectura en directo → sesión y guardado → graficador → mejoras
      (alarma de temperatura, notas de intensidad y presión, calibración del shutter, autoguardado).
- [ ] **Fase 5 – Empaquetado y web**: .exe con PyInstaller (opcionalmente, instalador con Inno Setup),
      GitHub Releases y página de descarga.
- [ ] **Fase 6 – Documentación**: guía de uso y de conexiones en `docs/`.

## Entorno de desarrollo

- Placa: Arduino UNO (`arduino:avr:uno`). En este PC aparece en COM8.
- `arduino-cli` 1.6 con las librerías *Adafruit MCP9600 Library* y *Servo*.
- Python 3.12 oficial (python.org), en un entorno virtual en `app/.venv` que no se sube a git.
  No uses el Python de Anaconda: trae un runtime de C++ antiguo (msvcp140 14.27) con el que PySide6 no arranca.

```powershell
py -3.12 -m venv app\.venv
app\.venv\Scripts\python -m pip install -r app\requirements.txt
```
