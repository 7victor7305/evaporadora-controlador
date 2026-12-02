/*
  Fase 1 - Escáner I2C "por software" en las dos orientaciones
  ------------------------------------------------------------
  Genera las señales I2C a mano (bit-banging), muy despacio (~5 kHz), y
  escanea todas las direcciones dos veces:
    - Orientación NORMAL:     SDA = A4, SCL = A5
    - Orientación INVERTIDA:  SDA = A5, SCL = A4  (por si los cables están cruzados)

  Las líneas se manejan como "drenador abierto", igual que el I2C real:
    - poner a 0  -> pinMode(OUTPUT) + LOW
    - soltar (1) -> pinMode(INPUT) y la resistencia pull-up de la placa la sube
  Así nunca forzamos 5 V sobre la placa del sensor.

  Solo pregunta "¿hay alguien en esta dirección?" (escritura vacía): no
  modifica ninguna configuración del MCP9600.
*/

byte pinSDA, pinSCL;
const unsigned int MEDIO_PERIODO_US = 100;   // ~5 kHz, muy lento a propósito

void bajar(byte pin)  { digitalWrite(pin, LOW); pinMode(pin, OUTPUT); }
void soltar(byte pin) { pinMode(pin, INPUT); }

// Suelta SCL y espera a que suba (el esclavo puede retenerlo: "clock stretching")
bool soltarSCL() {
  soltar(pinSCL);
  unsigned long t0 = micros();
  while (digitalRead(pinSCL) == LOW) {
    if (micros() - t0 > 5000) return false;   // 5 ms máximo
  }
  delayMicroseconds(MEDIO_PERIODO_US);
  return true;
}

void condicionStart() {
  soltar(pinSDA); soltarSCL();
  bajar(pinSDA);  delayMicroseconds(MEDIO_PERIODO_US);
  bajar(pinSCL);  delayMicroseconds(MEDIO_PERIODO_US);
}

void condicionStop() {
  bajar(pinSDA); delayMicroseconds(MEDIO_PERIODO_US);
  soltarSCL();
  soltar(pinSDA); delayMicroseconds(MEDIO_PERIODO_US);
}

// Envía un byte y devuelve true si el esclavo responde con ACK (SDA a 0)
bool escribirByte(byte dato) {
  for (int8_t bit = 7; bit >= 0; bit--) {
    if (dato & (1 << bit)) soltar(pinSDA); else bajar(pinSDA);
    delayMicroseconds(MEDIO_PERIODO_US);
    if (!soltarSCL()) return false;
    bajar(pinSCL);
  }
  soltar(pinSDA);                          // liberamos SDA para leer el ACK
  delayMicroseconds(MEDIO_PERIODO_US);
  if (!soltarSCL()) return false;
  bool ack = (digitalRead(pinSDA) == LOW);
  bajar(pinSCL);
  delayMicroseconds(MEDIO_PERIODO_US);
  return ack;
}

byte escanear(byte sda, byte scl, const __FlashStringHelper *nombre) {
  pinSDA = sda; pinSCL = scl;
  soltar(pinSDA); soltar(pinSCL);
  delay(2);
  Serial.print(F("# Orientacion ")); Serial.println(nombre);

  if (digitalRead(pinSDA) == LOW || digitalRead(pinSCL) == LOW) {
    Serial.println(F("#   bus bloqueado (alguna linea en bajo)"));
    return 0;
  }

  byte encontrados = 0;
  for (byte dir = 1; dir < 127; dir++) {
    condicionStart();
    bool ack = escribirByte(dir << 1);       // dirección + bit de escritura
    condicionStop();
    if (ack) {
      Serial.print(F("I2C,")); Serial.print(nombre);
      Serial.print(F(",0x")); if (dir < 16) Serial.print('0');
      Serial.println(dir, HEX);
      encontrados++;
    }
  }
  Serial.print(F("#   encontrados: ")); Serial.println(encontrados);
  return encontrados;
}

void setup() {
  Serial.begin(115200);
  Serial.println(F("# Escaner I2C por software (dos orientaciones) - Fase 1"));
}

void loop() {
  escanear(A4, A5, F("NORMAL (SDA=A4,SCL=A5)"));
  escanear(A5, A4, F("INVERTIDA (SDA=A5,SCL=A4)"));
  Serial.println(F("#"));
  delay(3000);
}
