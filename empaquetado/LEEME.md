# Cómo modificar el programa y volver a generar el .exe

El `.exe` se genera a partir del código de `app/`. **Nunca se modifica el .exe:
se cambia el código y se vuelve a generar.**

## 1. Preparar el entorno (solo la primera vez)
Hace falta **Python 3.12 oficial** (python.org). El de Anaconda da problemas con PySide6.
```powershell
cd "ruta\del\proyecto"
py -3.12 -m venv app\.venv
app\.venv\Scripts\python -m pip install -r app\requirements.txt
```

## 2. Modificar y probar sin generar el .exe
```powershell
cd app
.venv\Scripts\python evaporadora_app.py
```
Estructura del código (todo comentado en español):

| Archivo | Qué hace |
|---|---|
| `app/evaporadora_app.py` | Arranque del programa |
| `app/evaporadora/ventana_principal.py` | Ventana principal (sesión, gráfica, alarma, notas, guardado) |
| `app/evaporadora/ventana_servo.py` | Pestaña del shutter: manual, automático, calibración |
| `app/evaporadora/conexion.py` | Comunicación serie con el Arduino (hilo aparte) |
| `app/evaporadora/sesion.py` | Formato de los archivos `.dat` |
| `app/evaporadora/graficador.py` | Graficador de sesiones guardadas |
| `app/evaporadora/rutas.py` | Dónde se guardan los datos, y **número de versión** |
| `firmware/evaporadora/evaporadora.ino` | Programa del Arduino (protocolo en `docs/protocolo.md`) |

## 3. Generar el .exe
1. Sube el número de versión en `app/evaporadora/rutas.py` (`VERSION_APP`).
2. Ejecuta:
   ```powershell
   powershell -ExecutionPolicy Bypass -File empaquetado\generar_exe.ps1
   ```
3. Resultado en `dist\`:
   - `dist\Evaporadora\Evaporadora.exe`: el programa. Necesita la carpeta `_internal` que tiene al lado.
   - `dist\Evaporadora-<versión>-portable.zip`: la misma carpeta comprimida, para repartirla.

## 4. Publicar la versión nueva
1. Haz commit de los cambios y ponle una etiqueta, por ejemplo: `git tag v1.1.0`, y luego `git push --tags`.
2. En GitHub, crea una *Release* con esa etiqueta y adjunta el `.zip` (y el instalador, si lo hay).
   GitHub añade solo el **código fuente de esa versión** en .zip, así que cada `.exe`
   queda ligado al código exacto con el que se generó.

## Notas
- **¿Dónde guarda los datos el .exe?** Junto al `.exe` si se puede escribir ahí (versión portable).
  Si no, por ejemplo instalado en "Archivos de programa", en `Documentos\Evaporadora`.
  Ahí van la carpeta `datos`, `config_shutter.json` y `errores.log`.
- **Si el programa se cierra con un error**, se muestra un aviso y el detalle queda en `errores.log`.
- **El icono** se cambia editando y ejecutando `empaquetado\crear_icono.py`.
- **Aviso de Windows SmartScreen** ("Windows protegió su PC"): el `.exe` no está firmado digitalmente.
  Pulsa "Más información" → "Ejecutar de todas formas".
