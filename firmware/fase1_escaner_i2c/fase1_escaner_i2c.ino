/*
  Fase 1a - Escáner I2C
  ---------------------
  Recorre todas las direcciones I2C (1..126) y lista las que responden.
  Sirve para comprobar que el amplificador de termopar MCP9600 está bien
  conectado. Normalmente aparece en la dirección 0x67 (puede ser 0x60-0x67
  según cómo esté configurado el pin ADDR de la placa).

  Conexiones en el Arduino UNO:
    MCP9600 VIN -> 5V     MCP9600 GND -> GND
    MCP9600 SDA -> A4     MCP9600 SCL -> A5

  Uso: abrir el monitor serie a 115200 baudios. Repite el escaneo cada 3 s.
*/

#include <Wire.h>

void setup() {
  Serial.begin(115200);
  Wire.begin();
  // Si algo bloquea el bus I2C, no queremos que el Arduino se cuelgue:
  // tiempo máximo de espera de 25 ms y reinicio automático del bus.
  Wire.setWireTimeout(25000, true);
  Serial.println(F("# Escaner I2C - Fase 1"));
}

void loop() {
  byte encontrados = 0;
  Serial.println(F("# Escaneando..."));

  for (byte direccion = 1; direccion < 127; direccion++) {
    Wire.beginTransmission(direccion);
    byte error = Wire.endTransmission();   // 0 = el dispositivo ha respondido

    if (error == 0) {
      Serial.print(F("I2C,0x"));
      if (direccion < 16) Serial.print('0');
      Serial.print(direccion, HEX);
      if (direccion >= 0x60 && direccion <= 0x67) Serial.print(F("  <- posible MCP9600"));
      Serial.println();
      encontrados++;
    } else if (error == 5) {
      Serial.println(F("# ERROR: tiempo de espera agotado en el bus I2C (revisa SDA/SCL)"));
      break;
    }
  }

  if (encontrados == 0) {
    Serial.println(F("# No se ha encontrado ningun dispositivo. Revisa VIN, GND, SDA (A4) y SCL (A5)."));
  } else {
    Serial.print(F("# Dispositivos encontrados: "));
    Serial.println(encontrados);
  }
  delay(3000);
}
