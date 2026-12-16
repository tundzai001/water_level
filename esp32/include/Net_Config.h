#ifndef NET_CONFIG_H
#define NET_CONFIG_H

#include <Arduino.h>
#include <Preferences.h>

// ================= CHÂN CẢM BIẾN MỰC NƯỚC (RS485 - UART1) =================
inline constexpr uint8_t RS485_RX_PIN = 18;
inline constexpr uint8_t RS485_RE_PIN = 19;
inline constexpr uint8_t RS485_DE_PIN = 32;
inline constexpr uint8_t RS485_TX_PIN = 33;

// ================= CHÂN MODEM 4G SIM7600 (UART2) =================
inline constexpr uint8_t TX_TO_MODEM_RX = 17;
inline constexpr uint8_t RX_TO_MODEM_TX = 16;
inline constexpr uint8_t MODEM_DC_PIN = 15;
inline constexpr uint8_t MODEM_DTR_PIN = 4;
inline constexpr int LED_PIN = 2;

// ================= CẤU HÌNH KẾT NỐI TỰ ĐỘNG =================
// "auto" (thử WiFi nếu có SSID, sau đó sang 4G) | "4G" | "WIFI"
inline constexpr char CONNECTION_PREFERENCE[] = "auto";

inline constexpr char WIFI_SSID[] = "";
inline constexpr char WIFI_PASSWORD[] = "";

inline constexpr char APN[] = "auto"; // "auto" tự nhận Viettel/Mobi/Vina
inline constexpr char GPRS_USER[] = "";
inline constexpr char GPRS_PASS[] = "";

// ================= CẤU HÌNH MQTT =================
inline constexpr char MQTT_SERVER[] = "aitogy.click";
inline constexpr uint16_t MQTT_PORT = 1883;
inline constexpr char MQTT_USER[] = "mqttUser";
inline constexpr char MQTT_PASS[] = "MqttPassword123$%^";
inline constexpr uint32_t PUBLISH_INTERVAL_MS = 5000;

Preferences &appPrefs();
String getDeviceId();
String getMqttTopic();

#endif // NET_CONFIG_H
