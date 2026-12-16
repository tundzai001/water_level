#ifndef CONNECTION_TYPE_H
#define CONNECTION_TYPE_H

#include <Arduino.h>

enum class ConnectionType : uint8_t
{
    WIFI,
    GSM,
};

ConnectionType &activeConnectionType();
void loadConnectionTypeFromPrefs();

inline bool isWifiConnection()
{
    return activeConnectionType() == ConnectionType::WIFI;
}

inline bool isGsmConnection()
{
    return activeConnectionType() == ConnectionType::GSM;
}

#endif
