#ifndef MQTT_PUBLISHER_H
#define MQTT_PUBLISHER_H

#include <Arduino.h>
#include <Client.h>

void setupMqtt(Client *netClient);
void loopMqtt(Client *netClient);
bool publishWaterLevel(Client *netClient, double levelM, double pressureKpa, const char *transport);

void publishWaterHeartbeat(const char *transport);

#endif
