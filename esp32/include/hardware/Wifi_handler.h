#ifndef WIFI_HANDLER_H
#define WIFI_HANDLER_H

#include <WiFi.h>
#include <functional>

bool setupWiFi(const std::function<bool()> &validateConnection = nullptr);
bool saveWifiCredentials(const String &ssid, const String &password);

#endif
