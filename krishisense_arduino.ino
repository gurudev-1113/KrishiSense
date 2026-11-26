#include <string.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <DHT.h>

// =====================================================
// KRISHISENSE SMART SENSOR NODE
// Arduino UNO + Soil Moisture (HW-080) + DHT11 + pH Sensor + 16x2 I2C LCD
// Continuous real-time synchronization with KrishiSense platform
// =====================================================

// LCD Configuration (Address 0x27, 16 columns, 2 rows)
LiquidCrystal_I2C lcd(0x27, 16, 2);

// pH Sensor Configuration
#define PH_PIN A0
const float PH7_VOLTAGE = 3.873;
const float VOLTAGE_PER_PH = 0.18;

// DHT Sensor Configuration
#define DHT_PIN 2
#define DHT_TYPE DHT11
DHT dht(DHT_PIN, DHT_TYPE);

// Soil Moisture Sensor Configuration (HW-080)
#define SOIL_PIN A1
const int SOIL_DRY_RAW = 1023; // Dry air reading
const int SOIL_WET_RAW = 300;  // Fully saturated reading

// 2-second timing interval
unsigned long lastSendTime = 0;
const unsigned long INTERVAL = 2000;
int lcdPage = 0;

// =====================================================
// HELPER: Format and print a 16-character LCD line cleanly
// =====================================================
void printLCDLine(byte row, const char *text) {
  lcd.setCursor(0, row);
  lcd.print(text);
  int len = strlen(text);
  while (len < 16) {
    lcd.print(" ");
    len++;
  }
}

// =====================================================
// SETUP
// =====================================================
void setup() {
  Serial.begin(9600);

  lcd.init();
  lcd.backlight();
  dht.begin();

  lcd.clear();
  printLCDLine(0, "KrishiSense Node");
  printLCDLine(1, "Starting up...");
  delay(1500);
  lcd.clear();
}

// =====================================================
// MAIN LOOP
// =====================================================
void loop() {
  unsigned long currentMillis = millis();

  // Run reading and transmission cycle every 2000ms (2 seconds)
  if (currentMillis - lastSendTime >= INTERVAL || lastSendTime == 0) {
    lastSendTime = currentMillis;

    // 1. Read pH Sensor with averaging (15 fast samples)
    long totalPH = 0;
    for (int i = 0; i < 15; i++) {
      totalPH += analogRead(PH_PIN);
      delay(3);
    }
    float rawPH = totalPH / 15.0;
    float voltage = rawPH * 5.0 / 1023.0;
    float pH = 7.00 + ((PH7_VOLTAGE - voltage) / VOLTAGE_PER_PH);
    pH = constrain(pH, 0.0, 14.0);

    // 2. Read DHT11 Temperature & Humidity
    float humidity = dht.readHumidity();
    float temperature = dht.readTemperature();
    bool dhtValid = !isnan(temperature) && !isnan(humidity);

    // 3. Read Soil Moisture (HW-080) & compute percentage (0 - 100%)
    int soilValue = analogRead(SOIL_PIN);
    float moisturePct = (float)(SOIL_DRY_RAW - soilValue) / (float)(SOIL_DRY_RAW - SOIL_WET_RAW) * 100.0;
    moisturePct = constrain(moisturePct, 0.0, 100.0);

    // 4. Send Structured JSON over Serial to Python Backend
    Serial.print("{\"temperature\":");
    if (dhtValid) {
      Serial.print(temperature, 1);
    } else {
      Serial.print("null");
    }

    Serial.print(",\"humidity\":");
    if (dhtValid) {
      Serial.print(humidity, 1);
    } else {
      Serial.print("null");
    }

    Serial.print(",\"moisture_pct\":");
    Serial.print(moisturePct, 1);

    Serial.print(",\"ph\":");
    Serial.print(pH, 2);

    Serial.print(",\"soil_raw\":");
    Serial.print(soilValue);

    Serial.println("}");

    // 5. Update 16x2 LCD Display (Cycles between Page 0 and Page 1 every 2s)
    char line1[17];
    char line2[17];

    if (lcdPage == 0) {
      // Page 1: Temperature & Humidity
      if (dhtValid) {
        snprintf(line1, sizeof(line1), "Temp:  %.1f C", temperature);
        snprintf(line2, sizeof(line2), "Humid: %.1f %%", humidity);
      } else {
        snprintf(line1, sizeof(line1), "Temp:  Error");
        snprintf(line2, sizeof(line2), "Humid: Error");
      }
      lcdPage = 1;
    } else {
      // Page 2: Soil Moisture & Soil pH
      snprintf(line1, sizeof(line1), "Moist: %.1f %%", moisturePct);
      snprintf(line2, sizeof(line2), "Soil pH: %.2f", pH);
      lcdPage = 0;
    }

    printLCDLine(0, line1);
    printLCDLine(1, line2);
  }
}
