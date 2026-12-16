#ifndef SIM_HANDLER_H
#define SIM_HANDLER_H

#define TINY_GSM_MODEM_SIM7600
#define SerialMon Serial
#define SerialAT Serial2
#define TINY_GSM_DEBUG SerialMon

#include <TinyGsmClient.h>

TinyGsm &getModem();
bool startSIM();
bool connectGSM(uint8_t maxAttempts = 6);

#endif
