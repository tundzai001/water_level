#include "Net_Config.h"
#include "hardware/Sim_handler.h"

#ifdef DUMP_AT_COMMANDS
#include <StreamDebugger.h>
#endif

TinyGsm &getModem()
{
#ifdef DUMP_AT_COMMANDS
    static StreamDebugger debugger(SerialAT, SerialMon);
    static TinyGsm modem(debugger);
#else
    static TinyGsm modem(SerialAT);
#endif
    return modem;
}

bool startSIM()
{
    uint8_t retrys = 1;

    pinMode(LED_PIN, OUTPUT);
    digitalWrite(LED_PIN, HIGH);
    pinMode(MODEM_DC_PIN, OUTPUT);
    digitalWrite(MODEM_DC_PIN, HIGH);
    delay(1000);
    digitalWrite(MODEM_DC_PIN, LOW);
    SerialMon.println("[GSM] Doi modem SIM/GSM khoi dong (khoang 8 giay)...");
    delay(8000);
    digitalWrite(LED_PIN, LOW);

    SerialMon.println("[GSM] Khoi tao modem... So lan thu: " + String(retrys));
    getModem().init();

    String modemInfo = getModem().getModemInfo();
    while (modemInfo.isEmpty())
    {
        if (retrys > 10)
        {
            SerialMon.println("[GSM] Lay thong tin modem that bai sau nhieu lan thu!");
            return false;
        }
        SerialMon.println("[GSM] Lay thong tin modem that bai! So lan thu: " + String(retrys));
        delay(1000);
        getModem().restart();
        modemInfo = getModem().getModemInfo();
        retrys++;
    }
    SerialMon.print("[GSM] Khoi dong modem thanh cong. Thong tin: ");
    SerialMon.println(modemInfo);
    digitalWrite(LED_PIN, LOW);

    delay(3000);
    return true;
}

bool connectGSM(uint8_t maxAttempts)
{
    uint8_t retries = 0;
    while (retries < maxAttempts)
    {
        retries++;
        String simOperator = getModem().getProvider();
        SerialMon.println("[GSM] Nha mang GSM: " + simOperator);

        appPrefs().begin("myPrefs", true);
        String apn = appPrefs().getString("APN", String(APN));
        String gprsUser = appPrefs().getString("GPRS_USER", String(GPRS_USER));
        String gprsPass = appPrefs().getString("GPRS_PASS", String(GPRS_PASS));
        appPrefs().end();

        if (apn.isEmpty() || apn.equalsIgnoreCase("auto"))
        {
            if (simOperator.indexOf("VIETTEL") >= 0)
                apn = "v-internet";
            else if (simOperator.indexOf("MOBIFONE") >= 0)
                apn = "m-wap";
            else if (simOperator.indexOf("VINAPHONE") >= 0)
                apn = "m3-world";
            else
                apn = "v-internet";
        }

        SerialMon.println("[GSM] Dang ket noi mang GSM (APN: " + apn + ")...");
        if (getModem().isNetworkConnected() || getModem().waitForNetwork(30000))
        {
            delay(500);
            SerialMon.println("[GSM] Mang GSM da ket noi.");
            if (getModem().gprsConnect(apn.c_str(), gprsUser.c_str(), gprsPass.c_str()) && getModem().isGprsConnected())
            {
                SerialMon.println("[GSM] GPRS/4G da ket noi! IP: " + getModem().localIP().toString());
                return true;
            }
            SerialMon.println("[GSM] GPRS chua ket noi.");
        }
        else
        {
            SerialMon.println("[GSM] Chua ket noi duoc mang GSM.");
        }
        delay(3000);
    }
    SerialMon.println("[GSM] Ket noi mang GSM that bai.");
    return false;
}
