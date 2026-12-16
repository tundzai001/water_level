"""Cấu hình cảm biến mực nước, mạng WiFi/4G và MQTT cho Raspberry Pi."""

import os
import socket

# RS485 / Modbus RTU ("auto" tự quét /dev/ttyUSB*, /dev/ttyACM*, /dev/serial0)
SENSOR_PORT = os.getenv("SENSOR_PORT", "auto")
SENSOR_BAUD = int(os.getenv("SENSOR_BAUD", "9600"))
SENSOR_SLAVE = int(os.getenv("SENSOR_SLAVE", "1"))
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
DEVICE_ID = os.getenv("DEVICE_ID", f"water_{socket.gethostname()}")
MQTT_TOPIC = os.getenv("MQTT_TOPIC", f"water_level/{DEVICE_ID}/telemetry")
PUBLISH_INTERVAL_SEC = float(os.getenv("MQTT_INTERVAL", "5.0"))
