/*
  Firmware de la evaporadora - versión 0.4 (de momento, solo el shutter)
  ======================================================================
  Grupo de Nanofísica - Universidad de Alicante

  El shutter lo mueve un micro servo de 9 g MODIFICADO: sin engranajes y con
  el potenciómetro sustituido por dos resistencias iguales de 10 kOhm. Por eso
  se comporta como un motor de rotación continua con tres estados:
      pulso = neutro               -> parado
      pulso = neutro + velocidad   -> gira en el sentido "+"
      pulso = neutro - velocidad   -> gira en el sentido "-"

  No hay sensor de posición. Hay dos formas de abrir/cerrar:
   1) Por DURACIÓN (órdenes O y C): gira un tiempo fijo (DA / DC).
   2) Por POSICIÓN MARCADA (órdenes GA y GC): el Arduino lleva la cuenta de la
      POSICIÓN ESTIMADA sumando el tiempo que gira en cada sentido, y va a la
      posición marcada como ABIERTO o CERRADO esté donde esté.

  Posición estimada: se mide en "ms de giro en sentido de abrir".
      - Girar t ms en sentido de abrir  -> posición += t
      - Girar t ms en sentido de cerrar -> posición -= t * factorCierre / 1000
    factorCierre (‰) corrige que el motor no gire igual de rápido en los dos
    sentidos (la gravedad ayuda en uno y frena en el otro). 1000 = igual.
    La posición se guarda en la EEPROM tras cada movimiento, porque el UNO se
    reinicia cada vez que el PC abre el puerto serie.

  Conexiones (Arduino UNO):
      Servo rojo -> 5V    Servo negro -> GND    Servo amarillo (señal) -> D9
      ¡Respetar la polaridad: invertir rojo y negro rompe el motor!

  Protocolo serie (115200 baudios, una orden por línea, mayúsculas o minúsculas)
  -----------------------------------------------------------------------------
  PC -> Arduino:
      ?            identificarse  -> ID + CFG + POS + SH
      O[,<ms>]     abrir por duración (con <ms>, esa duración solo esta vez)
      C[,<ms>]     cerrar por duración (ídem)
      GA           ir a la posición marcada como ABIERTO
      GC           ir a la posición marcada como CERRADO
      MA           marcar la posición actual como ABIERTO
      MC           marcar la posición actual como CERRADO
      AA           corregir: "el shutter está ahora en ABIERTO" (posición = marca)
      AC           corregir: "el shutter está ahora en CERRADO"
      S            parar inmediatamente
      J,+<ms>      giro corto en sentido "+" (J,-<ms> en sentido "-")
      Z,<ms>       prueba del neutro: manda el pulso neutro durante <ms>
      N,<us>       pulso neutro (500-2500 us)
      PA,<us> / PC,<us> / P,<us>   velocidad de apertura / cierre / ambas (10-1000)
      DA,<ms> / DC,<ms> / D,<ms>   duración de apertura / cierre / ambas (20-3000)
      F,<‰>        factor de cierre (200-5000; 1000 = igual que al abrir)
      I,<0|1>      invertir: 0 -> abrir = sentido "+", 1 -> abrir = sentido "-"
                   (al cambiarlo se borran las marcas y la posición)
      B,<0|1>      cerrar el shutter al arrancar el Arduino
      G            enviar la configuración actual (CFG)
      W            guardar la configuración en la EEPROM (permanente)
      R            volver a los valores por defecto (sin guardar)
  Arduino -> PC:
      ID,EVAPORADORA,<versión>
      CFG,N=..,PA=..,PC=..,DA=..,DC=..,F=..,MA=<ms|->,MC=<ms|->,I=..,B=..,G=0|1
      POS,<ms|?>    posición estimada ("?" si es desconocida)
      SH,<estado>   DESCONOCIDO | CERRADO | ABIERTO | ABRIENDO | CERRANDO | GIRANDO | NEUTRO
      MOV,<sentido>,<us>,<ms>    inicio de un movimiento (sentido -1, 0 o 1)
      ACK,<orden> / ERR,<motivo> / # comentario
*/

#include <Servo.h>
#include <EEPROM.h>

const char VERSION_FW[] = "0.4";
const byte PIN_SERVO = 9;
const uint16_t MAGIA = 0xE7A4;          // marca de la EEPROM (cambia si cambia la estructura)
const uint16_t MAGIA_POS = 0xB0B1;
const int DIR_CONFIG = 0;               // dirección de la configuración en la EEPROM
const int DIR_POS = 64;                 // dirección de la posición estimada
const unsigned long MAX_GIRO_MS = 3000; // ningún giro dura más que esto (protege el shutter)
const long TOLERANCIA_MS = 5;           // "ya está en la posición" si la diferencia es menor

// ---------------------------------------------------------------------------
// Configuración (se guarda en la EEPROM con la orden W)
// ---------------------------------------------------------------------------
struct Config {
  uint16_t magia;
  uint16_t neutro;           // us: pulso con el que el motor está parado
  uint16_t velAbrir;         // us que se suman/restan al neutro al abrir
  uint16_t velCerrar;        // us que se suman/restan al neutro al cerrar
  uint16_t durAbrir;         // ms de giro para abrir por duración
  uint16_t durCerrar;        // ms de giro para cerrar por duración
  uint16_t factorCierre;     // ‰: cuánto avanza la posición por ms de cierre
  int32_t  marcaAbierto;     // posición marcada como ABIERTO
  int32_t  marcaCerrado;     // posición marcada como CERRADO
  uint8_t  hayMarcaAbierto;
  uint8_t  hayMarcaCerrado;
  uint8_t  invertir;         // 0: abrir = "+", 1: abrir = "-"
  uint8_t  cerrarAlArrancar; // 1: cerrar el shutter al encender
};

// Sin calibración guardada NO se mueve al arrancar (B=0), para no forzar el shutter.
const Config DEFECTO = {MAGIA, 1500, 300, 300, 1200, 1200, 1000, 0, 0, 0, 0, 0, 0};
Config cfg;
bool cfgGuardada = false;    // true si cfg coincide con lo guardado en la EEPROM

// Posición estimada (se guarda aparte porque cambia en cada movimiento)
struct Posicion {
  uint16_t magia;
  int32_t  ms;
  uint8_t  conocida;
};
Posicion pos = {MAGIA_POS, 0, 0};

// ---------------------------------------------------------------------------
// Estado del shutter y del movimiento en curso
// ---------------------------------------------------------------------------
enum Estado : uint8_t { DESCONOCIDO, CERRADO, ABIERTO, ABRIENDO, CERRANDO, GIRANDO, NEUTRO };
const char *const NOMBRE_ESTADO[] = {
  "DESCONOCIDO", "CERRADO", "ABIERTO", "ABRIENDO", "CERRANDO", "GIRANDO", "NEUTRO"
};
Estado estado = DESCONOCIDO;

Servo servo;
bool moviendo = false;
int8_t sentidoMov = 0;
unsigned long inicioMov = 0;
unsigned long duracionMov = 0;
Estado estadoAlAcabar = DESCONOCIDO;

// Búfer de la orden que se está recibiendo
char orden[24];
byte largoOrden = 0;
bool descartando = false;    // línea demasiado larga: se ignora hasta el salto de línea

// ---------------------------------------------------------------------------
// Mensajes
// ---------------------------------------------------------------------------
void enviarEstado() {
  Serial.print(F("SH,"));
  Serial.println(NOMBRE_ESTADO[estado]);
}

void cambiarEstado(Estado nuevo) {
  if (nuevo != estado) {
    estado = nuevo;
    enviarEstado();
  }
}

void imprimirMarca(bool hay, int32_t valor) {
  if (hay) Serial.print(valor); else Serial.print('-');
}

void enviarConfig() {
  Serial.print(F("CFG,N="));  Serial.print(cfg.neutro);
  Serial.print(F(",PA="));    Serial.print(cfg.velAbrir);
  Serial.print(F(",PC="));    Serial.print(cfg.velCerrar);
  Serial.print(F(",DA="));    Serial.print(cfg.durAbrir);
  Serial.print(F(",DC="));    Serial.print(cfg.durCerrar);
  Serial.print(F(",F="));     Serial.print(cfg.factorCierre);
  Serial.print(F(",MA="));    imprimirMarca(cfg.hayMarcaAbierto, cfg.marcaAbierto);
  Serial.print(F(",MC="));    imprimirMarca(cfg.hayMarcaCerrado, cfg.marcaCerrado);
  Serial.print(F(",I="));     Serial.print(cfg.invertir);
  Serial.print(F(",B="));     Serial.print(cfg.cerrarAlArrancar);
  Serial.print(F(",G="));     Serial.println(cfgGuardada ? 1 : 0);
}

void enviarPosicion() {
  Serial.print(F("POS,"));
  if (pos.conocida) Serial.println(pos.ms); else Serial.println('?');
}

void enviarError(const __FlashStringHelper *motivo) {
  Serial.print(F("ERR,"));
  Serial.println(motivo);
}

void guardarPosicion() {
  EEPROM.put(DIR_POS, pos);   // put solo escribe los bytes que cambian
}

// Si la posición coincide con una marca, el estado es ABIERTO o CERRADO
Estado estadoSegunPosicion() {
  if (!pos.conocida) return DESCONOCIDO;
  if (cfg.hayMarcaAbierto && labs(pos.ms - cfg.marcaAbierto) <= TOLERANCIA_MS) return ABIERTO;
  if (cfg.hayMarcaCerrado && labs(pos.ms - cfg.marcaCerrado) <= TOLERANCIA_MS) return CERRADO;
  return DESCONOCIDO;
}

// ---------------------------------------------------------------------------
// Movimiento del servo (sin bloquear: loop() comprueba cuándo hay que parar)
// ---------------------------------------------------------------------------
int8_t sentidoAbrir() { return cfg.invertir ? -1 : 1; }

// Pulso para girar en un sentido. Cada sentido usa la velocidad de la
// maniobra que hace (abrir o cerrar), también en los giros cortos.
uint16_t pulsoParaSentido(int8_t sentido) {
  if (sentido == 0) return cfg.neutro;
  uint16_t vel = (sentido == sentidoAbrir()) ? cfg.velAbrir : cfg.velCerrar;
  long us = (long)cfg.neutro + (long)sentido * vel;
  return constrain(us, 500, 2500);
}

void iniciarGiro(int8_t sentido, unsigned long ms, Estado durante, Estado alAcabar) {
  ms = constrain(ms, 1UL, MAX_GIRO_MS);
  uint16_t us = pulsoParaSentido(sentido);
  if (!servo.attached()) servo.attach(PIN_SERVO);
  servo.writeMicroseconds(us);
  moviendo = true;
  sentidoMov = sentido;
  inicioMov = millis();
  duracionMov = ms;
  estadoAlAcabar = alAcabar;

  Serial.print(F("MOV,"));
  Serial.print(sentido); Serial.print(',');
  Serial.print(us);      Serial.print(',');
  Serial.println(ms);
  cambiarEstado(durante);
}

// Para el motor, deja de mandar pulsos (detach) y actualiza la posición
// estimada con el tiempo que ha girado DE VERDAD (también si se paró antes).
void pararServo(Estado nuevo) {
  servo.writeMicroseconds(cfg.neutro);
  servo.detach();
  unsigned long girado = millis() - inicioMov;
  if (girado > duracionMov) girado = duracionMov;
  moviendo = false;

  if (sentidoMov != 0) {
    if (sentidoMov == sentidoAbrir()) pos.ms += (long)girado;
    else pos.ms -= (long)((girado * cfg.factorCierre + 500) / 1000);
    guardarPosicion();
    enviarPosicion();
  }
  cambiarEstado(nuevo);
}

void abrirPorDuracion(unsigned long ms)  { iniciarGiro( sentidoAbrir(), ms, ABRIENDO, ABIERTO); }
void cerrarPorDuracion(unsigned long ms) { iniciarGiro(-sentidoAbrir(), ms, CERRANDO, CERRADO); }

// Ir a una posición marcada. Devuelve false (y avisa) si no se puede.
bool irAPosicion(bool aAbierto) {
  bool hayMarca = aAbierto ? cfg.hayMarcaAbierto : cfg.hayMarcaCerrado;
  if (!hayMarca) { enviarError(F("esa posicion no esta marcada")); return false; }
  if (!pos.conocida) { enviarError(F("posicion actual desconocida: usa AA o AC")); return false; }

  long objetivo = aAbierto ? cfg.marcaAbierto : cfg.marcaCerrado;
  long falta = objetivo - pos.ms;
  Estado durante = aAbierto ? ABRIENDO : CERRANDO;
  Estado final = aAbierto ? ABIERTO : CERRADO;

  if (labs(falta) <= TOLERANCIA_MS) {      // ya está ahí: se confirma igualmente
    estado = final;
    enviarEstado();
    return true;
  }
  unsigned long ms;
  int8_t sentido;
  if (falta > 0) {                         // hay que girar en sentido de abrir
    sentido = sentidoAbrir();
    ms = falta;
  } else {                                 // hay que girar en sentido de cerrar
    sentido = -sentidoAbrir();
    ms = ((unsigned long)(-falta) * 1000UL + cfg.factorCierre / 2) / cfg.factorCierre;
  }
  if (ms > MAX_GIRO_MS) {
    Serial.println(F("# aviso: recorrido mayor que 3000 ms, se limita (repite la orden)"));
    iniciarGiro(sentido, MAX_GIRO_MS, durante, DESCONOCIDO);
  } else {
    iniciarGiro(sentido, ms, durante, final);
  }
  return true;
}

// ---------------------------------------------------------------------------
// Órdenes recibidas por serie
// ---------------------------------------------------------------------------

// Comprueba que hay valor y que está en [minimo, maximo]
bool valorValido(bool hayValor, long valor, long minimo, long maximo) {
  if (!hayValor || valor < minimo || valor > maximo) {
    enviarError(F("valor fuera de rango"));
    return false;
  }
  return true;
}

void procesarOrden(char *linea) {
  while (*linea == ' ') linea++;
  if (*linea == '\0') return;

  // Nombre de la orden: lo que hay antes de la coma, en mayúsculas (máx. 3 letras)
  char nombre[4] = {0};
  byte i = 0;
  while (linea[i] != '\0' && linea[i] != ',' && i < 3) {
    nombre[i] = toupper(linea[i]);
    i++;
  }
  char *coma = strchr(linea, ',');
  bool hayValor = (coma != NULL);
  long valor = hayValor ? atol(coma + 1) : 0;   // atol admite "+150" y "-150"
  bool cambiaConfig = false;

  if (!strcmp(nombre, "?")) {
    Serial.print(F("ID,EVAPORADORA,"));
    Serial.println(VERSION_FW);
    enviarConfig();
    enviarPosicion();
    enviarEstado();
    return;

  } else if (!strcmp(nombre, "O") || !strcmp(nombre, "C")) {
    bool esAbrir = (nombre[0] == 'O');
    unsigned long ms = esAbrir ? cfg.durAbrir : cfg.durCerrar;
    if (hayValor) {
      if (!valorValido(true, valor, 20, MAX_GIRO_MS)) return;
      ms = valor;
    }
    if (esAbrir) abrirPorDuracion(ms); else cerrarPorDuracion(ms);

  } else if (!strcmp(nombre, "GA") || !strcmp(nombre, "GC")) {
    if (!irAPosicion(nombre[1] == 'A')) return;

  } else if (!strcmp(nombre, "MA") || !strcmp(nombre, "MC")) {
    if (moviendo) { enviarError(F("ocupado: espera a que termine el movimiento")); return; }
    if (!pos.conocida) {                   // primera marca: aquí empieza la cuenta
      pos.ms = 0;
      pos.conocida = 1;
      guardarPosicion();
    }
    if (nombre[1] == 'A') { cfg.marcaAbierto = pos.ms; cfg.hayMarcaAbierto = 1; }
    else                  { cfg.marcaCerrado = pos.ms; cfg.hayMarcaCerrado = 1; }
    cambiaConfig = true;
    enviarPosicion();
    cambiarEstado(nombre[1] == 'A' ? ABIERTO : CERRADO);

  } else if (!strcmp(nombre, "AA") || !strcmp(nombre, "AC")) {
    bool abierto = (nombre[1] == 'A');
    if (moviendo) { enviarError(F("ocupado: espera a que termine el movimiento")); return; }
    if (abierto ? !cfg.hayMarcaAbierto : !cfg.hayMarcaCerrado) {
      enviarError(F("esa posicion no esta marcada"));
      return;
    }
    pos.ms = abierto ? cfg.marcaAbierto : cfg.marcaCerrado;
    pos.conocida = 1;
    guardarPosicion();
    enviarPosicion();
    cambiarEstado(abierto ? ABIERTO : CERRADO);

  } else if (!strcmp(nombre, "S")) {
    if (moviendo) pararServo(DESCONOCIDO);
    else servo.detach();

  } else if (!strcmp(nombre, "J")) {
    if (!hayValor || valor == 0 || labs(valor) > (long)MAX_GIRO_MS) {
      enviarError(F("uso: J,+ms o J,-ms (1-3000)"));
      return;
    }
    iniciarGiro(valor > 0 ? 1 : -1, labs(valor), GIRANDO, DESCONOCIDO);

  } else if (!strcmp(nombre, "Z")) {
    if (moviendo) { enviarError(F("ocupado: espera a que termine el movimiento")); return; }
    if (!hayValor) valor = 2000;
    if (!valorValido(true, valor, 1, MAX_GIRO_MS)) return;
    iniciarGiro(0, valor, NEUTRO, estado);   // al acabar vuelve al estado que tenía

  } else if (!strcmp(nombre, "N")) {
    if (!valorValido(hayValor, valor, 500, 2500)) return;
    cfg.neutro = valor; cambiaConfig = true;
  } else if (!strcmp(nombre, "PA")) {
    if (!valorValido(hayValor, valor, 10, 1000)) return;
    cfg.velAbrir = valor; cambiaConfig = true;
  } else if (!strcmp(nombre, "PC")) {
    if (!valorValido(hayValor, valor, 10, 1000)) return;
    cfg.velCerrar = valor; cambiaConfig = true;
  } else if (!strcmp(nombre, "P")) {
    if (!valorValido(hayValor, valor, 10, 1000)) return;
    cfg.velAbrir = cfg.velCerrar = valor; cambiaConfig = true;
  } else if (!strcmp(nombre, "DA")) {
    if (!valorValido(hayValor, valor, 20, MAX_GIRO_MS)) return;
    cfg.durAbrir = valor; cambiaConfig = true;
  } else if (!strcmp(nombre, "DC")) {
    if (!valorValido(hayValor, valor, 20, MAX_GIRO_MS)) return;
    cfg.durCerrar = valor; cambiaConfig = true;
  } else if (!strcmp(nombre, "D")) {
    if (!valorValido(hayValor, valor, 20, MAX_GIRO_MS)) return;
    cfg.durAbrir = cfg.durCerrar = valor; cambiaConfig = true;
  } else if (!strcmp(nombre, "F")) {
    if (!valorValido(hayValor, valor, 200, 5000)) return;
    cfg.factorCierre = valor; cambiaConfig = true;
  } else if (!strcmp(nombre, "I")) {
    if (!valorValido(hayValor, valor, 0, 1)) return;
    if (valor != cfg.invertir) {
      // Cambia el significado de "abrir": las marcas y la posición ya no valen
      cfg.invertir = valor;
      cfg.hayMarcaAbierto = cfg.hayMarcaCerrado = 0;
      pos.conocida = 0;
      guardarPosicion();
      Serial.println(F("# sentido invertido: marcas y posicion borradas"));
      enviarPosicion();
    }
    cambiaConfig = true;
  } else if (!strcmp(nombre, "B")) {
    if (!valorValido(hayValor, valor, 0, 1)) return;
    cfg.cerrarAlArrancar = valor; cambiaConfig = true;

  } else if (!strcmp(nombre, "G")) {
    enviarConfig();
    return;

  } else if (!strcmp(nombre, "W")) {
    cfg.magia = MAGIA;
    EEPROM.put(DIR_CONFIG, cfg);
    Serial.print(F("ACK,"));
    Serial.println(linea);
    cfgGuardada = true;
    enviarConfig();
    return;

  } else if (!strcmp(nombre, "R")) {
    cfg = DEFECTO;
    cambiaConfig = true;

  } else {
    enviarError(F("orden desconocida"));
    return;
  }

  if (cambiaConfig) cfgGuardada = false;
  Serial.print(F("ACK,"));
  Serial.println(linea);
  if (cambiaConfig) enviarConfig();
}

void leerSerie() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (!descartando && largoOrden > 0) {
        orden[largoOrden] = '\0';
        procesarOrden(orden);
      }
      largoOrden = 0;
      descartando = false;
    } else if (!descartando) {
      if (largoOrden < sizeof(orden) - 1) {
        orden[largoOrden++] = c;
      } else {
        descartando = true;
        enviarError(F("orden demasiado larga"));
      }
    }
  }
}

// ---------------------------------------------------------------------------
void setup() {
  Serial.begin(115200);

  // Cargar la configuración guardada (o la de defecto si la EEPROM está vacía)
  EEPROM.get(DIR_CONFIG, cfg);
  if (cfg.magia == MAGIA) {
    cfgGuardada = true;
  } else {
    cfg = DEFECTO;
    cfgGuardada = false;
  }
  // Cargar la última posición estimada
  EEPROM.get(DIR_POS, pos);
  if (pos.magia != MAGIA_POS) {
    pos.magia = MAGIA_POS;
    pos.ms = 0;
    pos.conocida = 0;
  }
  estado = estadoSegunPosicion();

  Serial.println(F("# Evaporadora - firmware del shutter"));
  Serial.print(F("ID,EVAPORADORA,"));
  Serial.println(VERSION_FW);
  enviarConfig();
  enviarPosicion();

  if (cfg.cerrarAlArrancar) {
    // Si se sabe dónde está y hay marca de CERRADO, va a ella; si no, cierra por duración
    if (pos.conocida && cfg.hayMarcaCerrado) irAPosicion(false);
    else cerrarPorDuracion(cfg.durCerrar);
  }
  enviarEstado();
}

void loop() {
  leerSerie();
  if (moviendo && millis() - inicioMov >= duracionMov) {
    pararServo(estadoAlAcabar);
  }
}
