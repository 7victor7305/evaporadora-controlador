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

## Notas del hardware real (Fase 1)

- **Amplificador:** módulo **Seeed Grove MCP9600**, con dirección I2C **0x60** serigrafiada en la placa.
  No tiene LED de encendido. Cable Grove: negro → GND, rojo → 5V, blanco → SDA (A4), amarillo → SCL (A5).
  Funciona a 100 kHz con la librería de Adafruit.
- **Termopar:** tipo K (supuesto; las lecturas a temperatura ambiente son coherentes). La punta va pegada con kapton
  al cristal de la bombilla.
- **Avería encontrada (2/12/2026):** el cable intermedio entre el BNC del blank y la Grove tenía un **cortocircuito**
  entre sus hilos. La lectura se quedaba siempre cerca de la temperatura de la placa Grove, aunque se calentara la bombilla.
  Se soluciona conectando los hilos del termopar **directamente** a los bornes de la Grove.
- **Para la próxima vez que se monte en vacío:** cualquier tramo de **cobre** (BNC, coaxial…) entre el termopar y la Grove
  traslada allí la unión fría. Si ese punto se calienta, la lectura sale de menos. Lo ideal es usar un pasamuros y un cable
  de **extensión tipo K**, o, como mínimo, revisar con el multímetro que los dos hilos no estén en cortocircuito entre sí.
- **No calentar el tubo con la placa calefactora:** calienta el blank, cuyo stycast se funde hacia los 70 °C.

## Estructura

```
firmware/   Sketches de Arduino (pruebas de cada fase y firmware definitivo)
app/        Aplicación de escritorio en Python (PySide6 + pyqtgraph + pyserial)
empaquetado/ Generación del .exe (PyInstaller); ver empaquetado/LEEME.md
web/        Página de descarga (GitHub Pages)
docs/       Guía de uso y de conexiones
```

## Plan de trabajo

Cada fase se valida con el hardware real antes de pasar a la siguiente.

- [x] **Fase 0 – Entorno**: arduino-cli, entorno de Python, estructura y git.
- [x] **Fase 1 – Termopar**: escáner I2C (MCP9600 en **0x60**) y lectura mínima de la temperatura.
- [x] **Fase 2 – Servo**: firmware del shutter (`firmware/evaporadora`) e interfaz `app/control_servo.py`
      (manual, automático, calibración, duración fija y posiciones marcadas).
      ⚠️ Pendiente de probar con el motor girando: el GND del servo se desoldó antes de la prueba.
- [x] **Fase 3 – Firmware definitivo** (v1.0): temperatura + shutter en `firmware/evaporadora`,
      protocolo en [`docs/protocolo.md`](docs/protocolo.md) y prueba por consola `app/prueba_consola.py`.
      Temperatura comprobada con el hardware; el shutter, pendiente (ver Fase 2).
- [x] **Fase 4 – App de escritorio** (`app/evaporadora_app.py`): sesión Start/Pause/Restart, temperatura
      en directo, registro cada X s configurable, Save a `.dat` (carpeta `datos`), autoguardado, graficador,
      alarma de temperatura, notas de intensidad/presión y pestaña de control avanzado del shutter.
      Probada con el termopar; el shutter, pendiente (ver Fase 2).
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

## Modificar el programa y regenerar el .exe

El `.exe` se genera siempre desde este código: no se edita el `.exe`, sino el código.
Después se vuelve a generar con:

```powershell
powershell -ExecutionPolicy Bypass -File empaquetado\generar_exe.ps1
```

Los pasos completos (versión, estructura del código y cómo publicar una Release) están en
[`empaquetado/LEEME.md`](empaquetado/LEEME.md).
