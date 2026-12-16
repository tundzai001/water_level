#include "Net_Config.h"
#include "hardware/Wifi_handler.h"
#include "hardware/Wifi_Credentials.h"
#include <Preferences.h>

static bool connectWifi(const String &ssid, const String &password,
                        const std::function<bool()> &validateConnection) {
    if (!validWifiSsid(ssid) || !validWifiPassword(password)) return false;
    WiFi.disconnect(false, false);
    WiFi.begin(ssid.c_str(), password.c_str());
    const uint32_t started = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - started < 8000UL) delay(100);
    if (WiFi.status() == WL_CONNECTED && (!validateConnection || validateConnection())) {
        Serial.println("[WIFI] Ket noi thanh cong! IP: " + WiFi.localIP().toString());
        return true;
    }
    WiFi.disconnect(false, false);
    return false;
}

bool saveWifiCredentials(const String &ssid, const String &password) {
    if (!validWifiSsid(ssid) || !validWifiPassword(password)) return false;
    Preferences store;
    if (!store.begin("myPrefs", false)) return false;
    store.putString("WIFI_SSID", ssid);
    store.putString("WIFI_PASS", password);
    store.end();
    return true;
}

bool setupWiFi(const std::function<bool()> &validateConnection) {
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);

    Preferences store;
    if (!store.begin("myPrefs", true)) return false;
    const String ssid = store.getString("WIFI_SSID", WIFI_SSID);
    const String password = store.getString("WIFI_PASS", WIFI_PASSWORD);
    store.end();

    if (ssid.isEmpty()) {
        Serial.println("[WIFI] Chua cau hinh WIFI_SSID.");
        return false;
    }
    const bool connected = connectWifi(ssid, password, validateConnection);
    if (!connected) Serial.println("[WIFI] Khong ket noi duoc mang: " + ssid);
    return connected;
}
