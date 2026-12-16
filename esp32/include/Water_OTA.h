#pragma once
#include <Arduino.h>
#include <PubSubClient.h>

bool waterOtaReady();
bool setWaterOtaKey(const String &key);
void handleWaterOta(PubSubClient &mqtt, const uint8_t *payload, size_t length);
void serviceWaterOta();
