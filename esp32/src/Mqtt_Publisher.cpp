#include "Mqtt_Publisher.h"
#include "Net_Config.h"
#include "Water_OTA.h"
#include <PubSubClient.h>
#include <ArduinoJson.h>

static PubSubClient mqttClient;
static Client *boundClient = nullptr;
static String mqttHost;
static String otaTopic;
#ifndef WATER_LEVEL_VERSION
#define WATER_LEVEL_VERSION "dev"
#endif
static uint16_t mqttPort = MQTT_PORT;
static uint32_t lastReconnectAttemptMs = 0;

static void ensureClient(Client *netClient) {
  if (netClient && netClient != boundClient) {
    boundClient = netClient;
    mqttClient.setClient(*boundClient);
    appPrefs().begin("myPrefs", true);
    mqttHost = appPrefs().getString("MQTT_HOST", MQTT_SERVER);
    mqttPort = appPrefs().getUShort("MQTT_PORT", MQTT_PORT);
    appPrefs().end();
    mqttClient.setServer(mqttHost.c_str(), mqttPort);
  }
}

void setupMqtt(Client *netClient) {
  otaTopic = "pi/devices/" + getDeviceId() + "/commands";
  mqttClient.setBufferSize(4352);
  mqttClient.setCallback([](char *topic, uint8_t *data, unsigned int length) {
    if (otaTopic == topic) handleWaterOta(mqttClient, data, length);
  });
  mqttClient.setSocketTimeout(10);
  ensureClient(netClient);
}

static bool reconnectMqtt() {
  if (!boundClient) return false;
  String clientId = getDeviceId() + "_" + String(millis() & 0xFFFF, HEX);
  Serial.printf("[MQTT] Dang ket noi broker %s:%u...\n", mqttHost.c_str(), mqttPort);
  if (mqttClient.connect(clientId.c_str(), MQTT_USER, MQTT_PASS)) {
    if (!mqttClient.subscribe(otaTopic.c_str(), 1)) {
      mqttClient.disconnect();
      return false;
    }
    Serial.println("[MQTT] Ket noi thanh cong!");
    return true;
  }
  Serial.printf("[MQTT][ERR] That bai, state=%d\n", mqttClient.state());
  return false;
}

void loopMqtt(Client *netClient) {
  serviceWaterOta();
  if (!netClient) return;
  ensureClient(netClient);
  if (mqttClient.connected()) {
    mqttClient.loop();
    return;
  }
  uint32_t now = millis();
  if (now - lastReconnectAttemptMs >= 5000) {
    lastReconnectAttemptMs = now;
    reconnectMqtt();
  }
}

bool publishWaterLevel(Client *netClient, double levelM, double pressureKpa, const char *transport) {
  if (!netClient) return false;
  ensureClient(netClient);
  if (!mqttClient.connected() && !reconnectMqtt()) return false;

  StaticJsonDocument<384> doc;
  doc["device_id"] = getDeviceId();
  doc["platform"] = "esp32";
  doc["level_m"] = serialized(String(levelM, 3));
  doc["pressure_kpa"] = serialized(String(pressureKpa, 2));
  doc["transport"] = transport;
  doc["uptime_s"] = millis() / 1000;
  doc["free_heap_bytes"] = ESP.getFreeHeap();
  doc["firmware_version"] = WATER_LEVEL_VERSION;
  doc["water_ota"] = waterOtaReady();

  char payload[384];
  size_t len = serializeJson(doc, payload, sizeof(payload));
  String topic = getMqttTopic();
  bool ok = mqttClient.publish(topic.c_str(), reinterpret_cast<const uint8_t *>(payload), len, false);
  if (ok) {
    Serial.printf("[MQTT][TX] %s -> %s\n", topic.c_str(), payload);
  } else {
    Serial.println("[MQTT][ERR] Gui ban tin that bai.");
  }
  return ok;
}


void publishWaterHeartbeat(const char *transport) {
  if (!mqttClient.connected()) return;
  StaticJsonDocument<384> doc;
  doc["device_id"] = getDeviceId();
  doc["platform"] = "esp32";
  doc["transport"] = transport;
  doc["uptime_s"] = millis() / 1000;
  doc["free_heap_bytes"] = ESP.getFreeHeap();
  doc["firmware_version"] = WATER_LEVEL_VERSION;
  doc["water_ota"] = waterOtaReady();
  char payload[384];
  serializeJson(doc, payload, sizeof(payload));
  mqttClient.publish(("water_level/" + getDeviceId() + "/monitoring").c_str(), payload);
}
