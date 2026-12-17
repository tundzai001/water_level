"""Cấu hình cảm biến mực nước, mạng WiFi/4G và MQTT cho Raspberry Pi."""

import os
import platform
import socket
import uuid


def _detect_platform() -> str:
    sys_name = platform.system().lower()
    if sys_name == "windows":
        return "windows"
    if sys_name == "linux":
        try:
            with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
                if "Raspberry Pi" in f.read():
                    return "raspberry_pi"
        except OSError:
            pass
        return "linux"
    return sys_name


def _machine_uid() -> str:
    """Lấy ID duy nhất theo phần cứng Pi/Linux/Windows (LP_<mac> trên Windows)."""
    if PLATFORM == "windows":
        mac = uuid.getnode()
        return f"LP_{mac:012x}"
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("Serial"):
                    serial_hex = line.split(":", 1)[1].strip()
                    if serial_hex:
                        return serial_hex[-12:]
    except OSError:
        pass
    try:
        with open("/etc/machine-id", "r", encoding="utf-8", errors="ignore") as f:
            mid = f.read().strip()
            if mid:
                return mid[:12]
    except OSError:
        pass
    mac = uuid.getnode()
    return f"LP_{mac:012x}" if mac else socket.gethostname()


PLATFORM = _detect_platform()


# Loại cảm biến: "water_level" | "rain" | "generic"
SENSOR_TYPE = os.getenv("SENSOR_TYPE", "water_level").strip().lower()

# RS485 / Modbus RTU ("auto" tự quét /dev/ttyUSB*, /dev/ttyACM*, /dev/serial0)
SENSOR_PORT = os.getenv("SENSOR_PORT", "auto")
SENSOR_BAUD = int(os.getenv("SENSOR_BAUD", "9600"))
SENSOR_SLAVE = int(os.getenv("SENSOR_SLAVE", "1"))
SENSOR_REG_ADDR = int(os.getenv("SENSOR_REG_ADDR", "0"))
SENSOR_REG_COUNT = int(os.getenv("SENSOR_REG_COUNT", "1"))
SENSOR_SCALE = float(os.getenv("SENSOR_SCALE", "0.1"))
SENSOR_OFFSET = float(os.getenv("SENSOR_OFFSET", "0.0"))
LEVEL_OFFSET_M = float(os.getenv("LEVEL_OFFSET_M", "0.0"))
POLL_INTERVAL_SEC = float(os.getenv("SENSOR_INTERVAL", "2.0"))

# Mạng trên Raspberry Pi ("auto" | "wifi" | "4g")
CONNECTION_PREFERENCE = os.getenv("CONNECTION_PREFERENCE", "auto").lower()
WIFI_INTERFACE = os.getenv("WIFI_INTERFACE", "wlan0")
CELLULAR_INTERFACES = tuple(
    x.strip() for x in os.getenv("CELLULAR_INTERFACES", "wwan0,usb0,eth1,ppp0").split(",") if x.strip()
)
WIFI_SSID = os.getenv("WIFI_SSID", "")
WIFI_PASSWORD = os.getenv("WIFI_PASSWORD", "")

# MQTT Broker
MQTT_ENABLE = os.getenv("MQTT_ENABLE", "1") == "1"
MQTT_HOST = os.getenv("MQTT_HOST", "aitogy.click")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "mqttUser")
MQTT_PASS = os.getenv("MQTT_PASS", "MqttPassword123$%^")
DEVICE_ID = os.getenv("DEVICE_ID", f"sensor_{_machine_uid()}")
MQTT_TOPIC = os.getenv("MQTT_TOPIC", f"sensors/{DEVICE_ID}/telemetry")
PUBLISH_INTERVAL_SEC = float(os.getenv("MQTT_INTERVAL", "5.0"))
