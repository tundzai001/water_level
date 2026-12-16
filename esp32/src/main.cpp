#include <Arduino.h>
#include <ModbusMaster.h>
#include <math.h>
#include "Net_Config.h"
#include "Mqtt_Publisher.h"
#include "Water_OTA.h"
#include "hardware/Connection_type.h"
#include "hardware/Sim_handler.h"
#include "hardware/Wifi_handler.h"

Preferences &appPrefs() {
  static Preferences store;
  return store;
}

String getDeviceId() {
  static String id;
  if (id.isEmpty()) {
    uint64_t mac = ESP.getEfuseMac();
    char buf[24];
    snprintf(buf, sizeof(buf), "water_esp32_%04X", (uint16_t)(mac >> 32));
    id = String(buf);
  }
  return id;
}

String getMqttTopic() {
  return "water_level/" + getDeviceId() + "/telemetry";
}

ModbusMaster node;
WiFiClient wifiClient;
TinyGsmClient gsmClient(getModem());
bool networkReady = false;
bool sensorDetected = false;
uint32_t activeBaud = 9600;
uint8_t activeSlave = 1;

void preTransmission() {
  digitalWrite(RS485_RE_PIN, HIGH);
  digitalWrite(RS485_DE_PIN, HIGH);
}

void postTransmission() {
  digitalWrite(RS485_RE_PIN, LOW);
  digitalWrite(RS485_DE_PIN, LOW);
}

Client *getNetworkClient() {
  if (!networkReady) return nullptr;
  return isWifiConnection() ? static_cast<Client *>(&wifiClient)
                            : static_cast<Client *>(&gsmClient);
}

bool isNetworkUp() {
  if (!networkReady) return false;
  if (isWifiConnection()) return WiFi.status() == WL_CONNECTED;
  return getModem().isGprsConnected();
}

bool connectPreferredNetwork() {
  appPrefs().begin("myPrefs", true);
  String mode = appPrefs().getString("CONNECTION_TYPE", CONNECTION_PREFERENCE);
  appPrefs().end();

  if (mode.equalsIgnoreCase("WIFI") || mode.equalsIgnoreCase("auto")) {
    Serial.println("[NET] Dang thu ket noi WIFI...");
    if (setupWiFi()) {
      activeConnectionType() = ConnectionType::WIFI;
      return true;
    }
    if (mode.equalsIgnoreCase("WIFI")) {
      Serial.println("[NET] WIFI that bai, fallback sang 4G...");
    }
  }

  Serial.println("[NET] Dang thu ket noi 4G...");
  SerialAT.begin(115200, SERIAL_8N1, RX_TO_MODEM_TX, TX_TO_MODEM_RX);
  delay(300);
  if (startSIM() && connectGSM(2)) {
    activeConnectionType() = ConnectionType::GSM;
    return true;
  }

  if (mode.equalsIgnoreCase("4G")) {
    Serial.println("[NET] 4G that bai, fallback sang WIFI...");
    if (setupWiFi()) {
      activeConnectionType() = ConnectionType::WIFI;
      return true;
    }
  }
  return false;
}

bool readWaterSensor(double &levelM, double &pressureKpa) {
  uint8_t res = node.readHoldingRegisters(0x0010, 6);
  if (res != node.ku8MBSuccess) {
    return false;
  }
  int32_t rawPress = (int32_t)(((uint32_t)node.getResponseBuffer(0) << 16) | node.getResponseBuffer(1));
  uint16_t decPress = node.getResponseBuffer(2);
  int32_t rawLevel = (int32_t)(((uint32_t)node.getResponseBuffer(3) << 16) | node.getResponseBuffer(4));
  uint16_t decLevel = node.getResponseBuffer(5);

  pressureKpa = (decPress <= 6) ? (rawPress / pow(10.0, decPress)) : rawPress;
  levelM = (decLevel <= 6) ? (rawLevel / pow(10.0, decLevel)) : rawLevel;
  return true;
}

bool autoDetectSensor() {
  const uint32_t bauds[] = {9600, 19200, 4800};
  const uint8_t slaves[] = {1, 2, 3};
  double lv = 0, pr = 0;

  for (uint32_t baud : bauds) {
    Serial1.updateBaudRate(baud);
    for (uint8_t slave : slaves) {
      node.begin(slave, Serial1);
      node.preTransmission(preTransmission);
      node.postTransmission(postTransmission);
      if (readWaterSensor(lv, pr)) {
        activeBaud = baud;
        activeSlave = slave;
        sensorDetected = true;
        Serial.printf("[SENSOR] Da nhan dien cam bien: baud=%lu, slave=%u\n",
                      (unsigned long)activeBaud, activeSlave);
        return true;
      }
    }
  }
  sensorDetected = false;
  return false;
}

void handleSerialCommand() {
  if (!Serial.available()) return;
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd.isEmpty()) return;

  if (cmd.equalsIgnoreCase("STATUS")) {
    Serial.printf("[STATUS] ID: %s | Che do: %s | Mang: %s | Sensor: %s (%lu bps, ID %u)\n",
                  getDeviceId().c_str(),
                  isWifiConnection() ? "WIFI" : "4G",
                  isNetworkUp() ? "ONLINE" : "OFFLINE",
                  sensorDetected ? "OK" : "NONE",
                  (unsigned long)activeBaud, activeSlave);
    if (isWifiConnection() && WiFi.status() == WL_CONNECTED) {
      Serial.println("[STATUS] WiFi IP: " + WiFi.localIP().toString());
    } else if (isGsmConnection() && getModem().isGprsConnected()) {
      Serial.println("[STATUS] 4G IP: " + getModem().localIP().toString() + " | CSQ: " + String(getModem().getSignalQuality()));
    }
  } else if (cmd.startsWith("OTA KEY ")) {
    const bool saved = setWaterOtaKey(cmd.substring(8));
    Serial.println(saved ? "[OTA] Da luu khoa thiet bi." : "[OTA] Khoa khong hop le hoac khong luu duoc.");
  } else if (cmd.equalsIgnoreCase("MODE AUTO") || cmd.equalsIgnoreCase("MODE 4G") || cmd.equalsIgnoreCase("MODE WIFI")) {
    String mode = cmd.substring(5);
    mode.toUpperCase();
    appPrefs().begin("myPrefs", false);
    appPrefs().putString("CONNECTION_TYPE", mode);
    appPrefs().end();
    Serial.println("[CMD] Da luu MODE=" + mode + ". Dang ket noi lai...");
    networkReady = connectPreferredNetwork();
    if (networkReady) setupMqtt(getNetworkClient());
  } else if (cmd.startsWith("WIFI ")) {
    String rest = cmd.substring(5);
    int sp = rest.indexOf(' ');
    String ssid = (sp > 0) ? rest.substring(0, sp) : rest;
    String pass = (sp > 0) ? rest.substring(sp + 1) : "";
    if (saveWifiCredentials(ssid, pass)) {
      Serial.println("[CMD] Da luu WiFi SSID=" + ssid);
    } else {
      Serial.println("[CMD][ERR] SSID hoac password khong hop le.");
    }
  } else if (cmd.startsWith("APN ")) {
    String apn = cmd.substring(4);
    apn.trim();
    appPrefs().begin("myPrefs", false);
    appPrefs().putString("APN", apn);
    appPrefs().end();
    Serial.println("[CMD] Da luu APN=" + apn);
  } else if (cmd.startsWith("MQTT ")) {
    String rest = cmd.substring(5);
    int sp = rest.indexOf(' ');
    String host = (sp > 0) ? rest.substring(0, sp) : rest;
    uint16_t port = (sp > 0) ? rest.substring(sp + 1).toInt() : MQTT_PORT;
    appPrefs().begin("myPrefs", false);
    appPrefs().putString("MQTT_HOST", host);
    appPrefs().putUShort("MQTT_PORT", port);
    appPrefs().end();
    Serial.printf("[CMD] Da luu MQTT=%s:%u (khoi dong lai de ap dung)\n", host.c_str(), port);
  } else if (cmd.equalsIgnoreCase("PUB") || cmd.equalsIgnoreCase("READ")) {
    double lv = 0, pr = 0;
    if (readWaterSensor(lv, pr)) {
      Serial.printf("[SENSOR] Muc nuoc: %.3f m | Ap suat: %.2f kPa\n", lv, pr);
      if (cmd.equalsIgnoreCase("PUB") && isNetworkUp()) {
        publishWaterLevel(getNetworkClient(), lv, pr, isWifiConnection() ? "WIFI" : "4G");
      }
    } else {
      Serial.println("[SENSOR][ERR] Khong doc duoc cam bien.");
    }
  } else {
    Serial.println("[CMD] STATUS | READ | PUB | MODE AUTO|4G|WIFI | WIFI <ssid> <pass> | APN <apn> | MQTT <host> <port>");
  }
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n=== WATER SENSOR MONITOR (ESP32 + AUTO RS485 + WIFI/4G + MQTT) ===");
  Serial.println("[SYS] Device ID: " + getDeviceId());

  pinMode(RS485_RE_PIN, OUTPUT);
  pinMode(RS485_DE_PIN, OUTPUT);
  digitalWrite(RS485_RE_PIN, LOW);
  digitalWrite(RS485_DE_PIN, LOW);
  Serial1.begin(9600, SERIAL_8N1, RS485_RX_PIN, RS485_TX_PIN);
  autoDetectSensor();

  networkReady = connectPreferredNetwork();
  Serial.printf("[NET] Trang thai mang: %s (%s)\n",
                networkReady ? "OK" : "CHUA KET NOI",
                isWifiConnection() ? "WIFI" : "4G");
  if (networkReady) {
    setupMqtt(getNetworkClient());
  }
}

void loop() {
  handleSerialCommand();
  if (isNetworkUp()) {
    loopMqtt(getNetworkClient());
  }

  static uint32_t lastReadMs = 0;
  static uint32_t lastPubMs = 0;
  if (millis() - lastReadMs >= 2000) {
    lastReadMs = millis();
    if (!sensorDetected && !autoDetectSensor()) {
      Serial.println("[SENSOR][WAIT] Chua tim thay cam bien RS485...");
      if (isNetworkUp() && millis() - lastPubMs >= PUBLISH_INTERVAL_MS) {
        lastPubMs = millis();
        publishWaterHeartbeat(isWifiConnection() ? "WIFI" : "4G");
      }
      return;
    }

    double levelM = 0.0, pressureKpa = 0.0;
    if (readWaterSensor(levelM, pressureKpa)) {
      const char *transport = isWifiConnection() ? "WIFI" : "4G";
      Serial.printf("[SENSOR] Muc nuoc: %.3f m | Ap suat: %.2f kPa | Net: %s (%s)\n",
                    levelM, pressureKpa, transport, isNetworkUp() ? "ONLINE" : "OFFLINE");
      if (isNetworkUp() && millis() - lastPubMs >= PUBLISH_INTERVAL_MS) {
        lastPubMs = millis();
        publishWaterLevel(getNetworkClient(), levelM, pressureKpa, transport);
      }
    } else {
      Serial.println("[SENSOR][ERR] Mat phan hoi RS485, se quet lai...");
      sensorDetected = false;
    }
  }
}
