"""Cấu hình cảm biến RS485 và MQTT cho Windows."""

import os
import uuid


def _machine_uid() -> str:
    """Lấy ID duy nhất theo MAC trên Windows (tiền tố LP_)."""
    mac = uuid.getnode()
    return f"LP_{mac:012x}"


PLATFORM = "windows"

# Loại cảm biến: "water_level" | "rain" | "generic"
SENSOR_TYPE = os.getenv("SENSOR_TYPE", "water_level").strip().lower()

# RS485 / Modbus RTU ("auto" tự quét các cổng COM*)
SENSOR_PORT = os.getenv("SENSOR_PORT", "auto")
SENSOR_BAUD = int(os.getenv("SENSOR_BAUD", "9600"))
SENSOR_SLAVE = int(os.getenv("SENSOR_SLAVE", "1"))
SENSOR_REG_ADDR = int(os.getenv("SENSOR_REG_ADDR", "0"))
SENSOR_REG_COUNT = int(os.getenv("SENSOR_REG_COUNT", "1"))
SENSOR_SCALE = float(os.getenv("SENSOR_SCALE", "0.1"))
SENSOR_OFFSET = float(os.getenv("SENSOR_OFFSET", "0.0"))
LEVEL_OFFSET_M = float(os.getenv("LEVEL_OFFSET_M", "0.0"))
POLL_INTERVAL_SEC = float(os.getenv("SENSOR_INTERVAL", "2.0"))

# Mạng trên Windows
WIFI_SSID = os.getenv("WIFI_SSID", "")

# MQTT Broker
MQTT_ENABLE = os.getenv("MQTT_ENABLE", "1") == "1"
MQTT_HOST = os.getenv("MQTT_HOST", "aitogy.click")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "mqttUser")
MQTT_PASS = os.getenv("MQTT_PASS", "MqttPassword123$%^")
DEVICE_ID = os.getenv("DEVICE_ID", f"sensor_{_machine_uid()}")
MQTT_TOPIC = os.getenv("MQTT_TOPIC", f"sensors/{DEVICE_ID}/telemetry")
PUBLISH_INTERVAL_SEC = float(os.getenv("MQTT_INTERVAL", "5.0"))
