# Protocolo serie del firmware de la evaporadora (v1.0)

Comunicación entre el Arduino UNO y el PC por USB: **115200 baudios**, texto plano y
**una orden o un mensaje por línea**. Las órdenes se pueden escribir en mayúsculas o
minúsculas, también a mano desde el monitor serie del IDE de Arduino (con el ajuste
"Nueva línea").

> Al abrir el puerto serie, el Arduino UNO se **reinicia** y tarda ~1,6 s en arrancar.
> Si tiene activado «cerrar al arrancar» (`B=1`), el shutter se cierra en ese momento.

## Mensajes del Arduino al PC

| Mensaje | Significado |
|---|---|
| `ID,EVAPORADORA,<versión>` | Identificación (al arrancar y en respuesta a `?`) |
| `T,<termopar_C>,<placa_C>` | Temperatura del termopar y de la placa del MCP9600 (cada `TP` ms) |
| `SH,<estado>` | Estado del shutter: `DESCONOCIDO`, `CERRADO`, `ABIERTO`, `ABRIENDO`, `CERRANDO`, `GIRANDO`, `NEUTRO` |
| `POS,<ms>` / `POS,?` | Posición estimada del shutter (ms de giro en sentido de abrir) o desconocida |
| `MOV,<sentido>,<us>,<ms>` | Empieza un movimiento: sentido (−1, 0, 1), pulso enviado y duración |
| `CFG,N=..,PA=..,PC=..,DA=..,DC=..,F=..,MA=..,MC=..,I=..,B=..,TP=..,G=..` | Configuración actual (ver tabla de abajo) |
| `ACK,<orden>` | Orden aceptada |
| `ERR,<motivo>` | Orden rechazada o error (p. ej. `ERR,MCP9600 no responde`) |
| `# ...` | Comentario informativo (se puede ignorar) |

## Órdenes del PC al Arduino

### Generales
| Orden | Qué hace |
|---|---|
| `?` | Identificarse: responde `ID`, `CFG`, `POS` y `SH` |
| `G` | Enviar la configuración (`CFG`) |
| `W` | Guardar la configuración en la EEPROM (permanente) |
| `R` | Volver a los valores por defecto (sin guardar) |
| `TP,<ms>` | Periodo de envío de la temperatura: 100-10000 ms, o `0` para no enviarla |

### Shutter: movimiento
| Orden | Qué hace |
|---|---|
| `O` / `C` | Abrir / cerrar **por duración** (`DA` / `DC` ms) |
| `O,<ms>` / `C,<ms>` | Abrir / cerrar con esa duración, solo esta vez |
| `GA` / `GC` | Ir a la **posición marcada** como ABIERTO / CERRADO, esté donde esté |
| `S` | Parar inmediatamente |
| `J,+<ms>` / `J,-<ms>` | Giro corto en sentido + / − |
| `Z,<ms>` | Prueba del neutro: manda el pulso neutro durante `<ms>` (el motor no debe moverse) |

Ningún giro dura más de **3000 ms**. Al terminar cada movimiento se deja de mandar
pulsos al servo (*detach*) para que no vibre.

### Shutter: posiciones marcadas
| Orden | Qué hace |
|---|---|
| `MA` / `MC` | Marcar la posición actual como ABIERTO / CERRADO |
| `AA` / `AC` | Corregir la cuenta: «el shutter está ahora en ABIERTO / CERRADO» |

### Shutter: configuración (campos de `CFG`)
| Orden | Campo | Rango | Significado |
|---|---|---|---|
| `N,<us>` | `N` | 500-2500 | Pulso neutro (motor parado) |
| `PA,<us>` / `PC,<us>` / `P,<us>` | `PA`, `PC` | 10-1000 | Velocidad de apertura / cierre / ambas (µs sobre el neutro) |
| `DA,<ms>` / `DC,<ms>` / `D,<ms>` | `DA`, `DC` | 20-3000 | Duración de apertura / cierre / ambas |
| `F,<‰>` | `F` | 200-5000 | Factor de cierre para la posición estimada (1000 = igual que al abrir) |
| — | `MA`, `MC` | — | Posiciones marcadas (`-` si no hay) |
| `I,<0/1>` | `I` | 0-1 | Invertir: `1` = «abrir» gira en sentido −. **Borra las marcas y la posición** |
| `B,<0/1>` | `B` | 0-1 | Cerrar el shutter al arrancar el Arduino |
| `TP,<ms>` | `TP` | 0, 100-10000 | Periodo de la temperatura (no se guarda en la EEPROM) |
| — | `G` | 0-1 | `1` si la configuración actual está guardada en la EEPROM |

## Ejemplo de sesión

```
← ID,EVAPORADORA,1.0
← CFG,N=1500,PA=300,PC=300,DA=1200,DC=1200,F=1000,MA=-,MC=-,I=0,B=0,TP=250,G=0
← POS,?
← SH,DESCONOCIDO
← # MCP9600 conectado (termopar tipo K)
← T,21.06,20.75
→ O
← MOV,1,1800,1200
← SH,ABRIENDO
← ACK,O
← POS,1200
← SH,ABIERTO
```
