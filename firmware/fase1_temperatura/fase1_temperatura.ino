/*
  Fase 1b - Lectura mínima de temperatura con el MCP9600
  ------------------------------------------------------
  1) Prueba a qué velocidades del bus I2C responde el MCP9600 (leyendo su
     registro de identificación, que debe empezar por 0x40).
  2) Configura termopar tipo K y envía por serie varias veces por segundo:
        T,<temp_termopar_C>,<temp_placa_C>
     o, si el sensor no responde:
        ERR,<descripcion>

  Si el chip responde a 100 kHz se usa la librería de Adafruit. Si no, se lee
  directamente de los registros a la velocidad más rápida que funcione
  (la librería siempre fuerza 100 kHz al arrancar y no se puede bajar).

  Conexiones (Arduino UNO): VIN->5V, GND->GND, SDA->A4, SCL->A5.
  Dirección I2C: 0x60 (pin ADDR del módulo a GND / sin conectar).
*/

#include <Wire.h>
#include <Adafruit_MCP9600.h>

const uint8_t DIRECCION_MCP = 0x60;
const unsigned long PERIODO_MS = 250;      // 4 lecturas por segundo

// Registros del MCP9600 (hoja de datos de Microchip, DS20005426)
const uint8_t REG_TEMP_TERMOPAR = 0x00;    // "hot junction", 0,0625 °C/bit
const uint8_t REG_TEMP_PLACA    = 0x02;    // "cold junction", 0,0625 °C/bit
const uint8_t REG_CONFIG_SENSOR = 0x05;    // tipo de termopar y filtro
const uint8_t REG_CONFIG_DISP   = 0x06;    // resolución y modo
const uint8_t REG_ID            = 0x20;    // identificación: 0x40 = MCP9600

Adafruit_MCP9600 mcp;
bool usarLibreria = false;
long velocidadI2C = 0;                     // 0 = no responde a ninguna

// Fija la velocidad del bus. Para 10 kHz hace falta el preescalador del
// hardware TWI del ATmega328P (Wire.setClock no baja de ~31 kHz).
void fijarVelocidad(long hz) {
  if (hz >= 31000) {
    TWSR &= ~(_BV(TWPS0) | _BV(TWPS1));    // preescalador = 1
    Wire.setClock(hz);
  } else {
    TWSR = (TWSR & ~_BV(TWPS1)) | _BV(TWPS0); // preescalador = 4
    TWBR = ((F_CPU / hz) - 16) / (2 * 4);
  }
}

// Lee un registro de 16 bits. Devuelve false si el chip no contesta.
bool leerRegistro16(uint8_t reg, uint16_t &valor) {
  Wire.beginTransmission(DIRECCION_MCP);
  Wire.write(reg);
  if (Wire.endTransmission() != 0) return false;
  if (Wire.requestFrom(DIRECCION_MCP, (uint8_t)2) != 2) return false;
  valor = ((uint16_t)Wire.read() << 8) | Wire.read();
  return true;
}

bool escribirRegistro8(uint8_t reg, uint8_t valor) {
  Wire.beginTransmission(DIRECCION_MCP);
  Wire.write(reg);
  Wire.write(valor);
  return Wire.endTransmission() == 0;
}

// Prueba una velocidad: ¿contesta y su identificación es 0x40?
bool probarVelocidad(long hz) {
  Wire.begin();
  Wire.setWireTimeout(25000, true);
  fijarVelocidad(hz);
  uint16_t id;
  bool ok = leerRegistro16(REG_ID, id);
  Serial.print(F("# Prueba a ")); Serial.print(hz / 1000); Serial.print(F(" kHz: "));
  if (!ok)                   Serial.println(F("sin respuesta"));
  else if ((id >> 8) != 0x40) { Serial.print(F("responde pero ID=0x")); Serial.println(id, HEX); }
  else                       Serial.println(F("OK (MCP9600)"));
  return ok && (id >> 8) == 0x40;
}

void setup() {
  Serial.begin(115200);
  Serial.println(F("# Fase 1b - temperatura MCP9600, termopar tipo K"));

  // 1) Buscar la velocidad más rápida que funcione
  const long velocidades[] = {100000, 50000, 31000, 10000};
  for (byte i = 0; i < 4; i++) {
    if (probarVelocidad(velocidades[i]) && velocidadI2C == 0) velocidadI2C = velocidades[i];
  }
  if (velocidadI2C == 0) {
    Serial.println(F("ERR,MCP9600 no responde a ninguna velocidad"));
    return;
  }

  // 2) Configurar el sensor
  if (velocidadI2C == 100000 && mcp.begin(DIRECCION_MCP, &Wire)) {
    usarLibreria = true;
    mcp.setThermocoupleType(MCP9600_TYPE_K);
    mcp.setADCresolution(MCP9600_ADCRESOLUTION_18);
    mcp.setFilterCoefficient(3);           // filtro suave (0 = sin filtro, 7 = máximo)
    mcp.enable(true);
    Serial.println(F("# Usando la libreria de Adafruit a 100 kHz"));
  } else {
    fijarVelocidad(velocidadI2C);
    // Tipo K = 000 en bits 6..4; filtro = 3 en bits 2..0
    bool ok = escribirRegistro8(REG_CONFIG_SENSOR, (0 << 4) | 3);
    // Placa a 0,0625 °C, ADC 18 bits, modo normal (conversión continua)
    ok = ok && escribirRegistro8(REG_CONFIG_DISP, 0x00);
    Serial.print(F("# Lectura directa de registros a "));
    Serial.print(velocidadI2C / 1000); Serial.println(F(" kHz"));
    if (!ok) Serial.println(F("ERR,no se pudo configurar el MCP9600"));
  }
}

void loop() {
  static unsigned long ultima = 0;
  if (velocidadI2C == 0 || millis() - ultima < PERIODO_MS) return;
  ultima = millis();

  float tTermopar, tPlaca;
  if (usarLibreria) {
    tTermopar = mcp.readThermocouple();
    tPlaca = mcp.readAmbient();
  } else {
    uint16_t a, b;
    if (!leerRegistro16(REG_TEMP_TERMOPAR, a) || !leerRegistro16(REG_TEMP_PLACA, b)) {
      Serial.println(F("ERR,sin respuesta del MCP9600"));
      return;
    }
    tTermopar = (int16_t)a * 0.0625;       // valor con signo, 0,0625 °C por bit
    tPlaca    = (int16_t)b * 0.0625;
  }

  if (isnan(tTermopar)) { Serial.println(F("ERR,lectura no valida")); return; }
  Serial.print(F("T,"));
  Serial.print(tTermopar, 2);
  Serial.print(',');
  Serial.println(tPlaca, 2);
}
