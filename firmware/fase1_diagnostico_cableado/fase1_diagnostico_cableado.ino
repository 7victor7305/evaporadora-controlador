/*
  Fase 1 - Diagnóstico del cableado I2C
  -------------------------------------
  NO usa el bus I2C: solo LEE el nivel eléctrico de A4 (SDA) y A5 (SCL).

  Idea: la placa MCP9600 lleva resistencias pull-up que mantienen SDA y SCL
  en ALTO (5 V) cuando está alimentada y bien conectada. Si desactivamos las
  pull-up internas del Arduino, una línea sin nada conectado queda "flotando"
  y da lecturas aleatorias o bajas.

  Para cada pin se toman 200 muestras con la pull-up interna DESACTIVADA
  y se imprime qué porcentaje ha salido en ALTO:
    ~100 %  -> hay una pull-up externa: la placa está alimentada y conectada
    ~0 %    -> línea a GND o sin conexión
    intermedio -> línea flotando (cable suelto / pin no soldado)
*/

const byte PINES[] = {A4, A5};
const char *NOMBRES[] = {"A4 (SDA)", "A5 (SCL)"};

// Devuelve el porcentaje de muestras en ALTO para un pin
int porcentajeAlto(byte pin) {
  int altos = 0;
  for (int i = 0; i < 200; i++) {
    // 1) Descargamos el pin poniéndolo a BAJO un instante. Así un pin que
    //    flota no puede "recordar" un nivel alto anterior (falso positivo).
    //    Con una pull-up de 10 kOhm a 5 V la corriente es solo 0,5 mA.
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
    delayMicroseconds(50);
    // 2) Lo dejamos como entrada SIN pull-up interna y esperamos 200 us.
    //    Una pull-up externa lo sube en unos pocos microsegundos;
    //    un pin al aire se queda abajo.
    pinMode(pin, INPUT);
    delayMicroseconds(200);
    if (digitalRead(pin) == HIGH) altos++;
  }
  return altos / 2;             // 200 muestras -> porcentaje
}

void setup() {
  Serial.begin(115200);
  Serial.println(F("# Diagnostico de cableado I2C - Fase 1"));
}

void loop() {
  for (byte i = 0; i < 2; i++) {
    int p = porcentajeAlto(PINES[i]);
    Serial.print(F("PIN,"));
    Serial.print(NOMBRES[i]);
    Serial.print(F(","));
    Serial.print(p);
    Serial.print(F("% alto  -> "));
    if (p >= 95)      Serial.println(F("pull-up externa presente (placa conectada y alimentada)"));
    else if (p <= 5)  Serial.println(F("a nivel BAJO (sin pull-up: placa sin alimentar, cable a GND o suelto)"));
    else              Serial.println(F("FLOTANDO (cable suelto o pin sin soldar)"));
  }
  Serial.println(F("#"));
  delay(2000);
}
