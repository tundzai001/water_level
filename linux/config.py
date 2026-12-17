"""Cấu hình cảm biến mực nước, mạng WiFi/4G và MQTT cho Raspberry Pi."""

import json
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
    """Lấy đúng device_id giống agent.py (Serial Pi / machine-id / LP_<mac> trên Windows)."""
    if PLATFORM == "windows":
        mac = uuid.getnode()
        return f"LP_{mac:012x}"
    try:
        with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.startswith("Serial"):
                    serial_hex = line.split(":", 1)[1].strip()
                    if serial_hex:
                        return serial_hex
    except OSError:
        pass
    try:
        with open("/etc/machine-id", "r", encoding="utf-8", errors="ignore") as f:
            mid = f.read().strip()
            if mid:
                return mid[:16]
    except OSError:
        pass
    mac = uuid.getnode()
    return f"LP_{mac:012x}" if mac else socket.gethostname()


PLATFORM = _detect_platform()

# RS485 / Modbus RTU ("auto" tự quét /dev/ttyUSB*, /dev/ttyACM*, /dev/serial0)
SENSOR_PORT = os.getenv("SENSOR_PORT", "auto")
SENSOR_BAUD = int(os.getenv("SENSOR_BAUD", "9600"))
SENSOR_SLAVE = int(os.getenv("SENSOR_SLAVE", "1"))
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
MQTT_HOST = os.getenv("MQTT_HOST", "45.117.179.125")
MQTT_HOST_ALT = os.getenv("MQTT_HOST_ALT", "aitogy.click")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "mqttUser")
MQTT_PASS = os.getenv("MQTT_PASS", "MqttPassword123$%^")
MQTT_PORT_ALT = int(os.getenv("MQTT_PORT_ALT", "1883"))
MQTT_TLS_ALT = os.getenv("MQTT_TLS_ALT", "0") in ("1", "true", "True")
MQTT_USER_ALT = os.getenv("MQTT_USER_ALT", MQTT_USER)
MQTT_PASS_ALT = os.getenv("MQTT_PASS_ALT", MQTT_PASS)
DEVICE_ID = os.getenv("DEVICE_ID", _machine_uid())
MQTT_TOPIC = os.getenv("MQTT_TOPIC", f"sensors/{DEVICE_ID}/telemetry")
PUBLISH_INTERVAL_SEC = float(os.getenv("MQTT_INTERVAL", "5.0"))
WS_URL = os.getenv("WS_URL", "wss://connect.aitogy.com/ws/sensor")

RUNTIME_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runtime_config.json")
_RUNTIME_KEYS = {
    "mqtt_host": ("MQTT_HOST", str),
    "mqtt_host_alt": ("MQTT_HOST_ALT", str),
    "mqtt_port_alt": ("MQTT_PORT_ALT", int),
    "mqtt_tls_alt": ("MQTT_TLS_ALT", bool),
    "mqtt_user_alt": ("MQTT_USER_ALT", str),
    "mqtt_pass_alt": ("MQTT_PASS_ALT", str),
    "mqtt_port": ("MQTT_PORT", int),
    "mqtt_user": ("MQTT_USER", str),
    "mqtt_pass": ("MQTT_PASS", str),
    "mqtt_topic": ("MQTT_TOPIC", str),
    "mqtt_interval": ("PUBLISH_INTERVAL_SEC", float),
    "publish_interval_sec": ("PUBLISH_INTERVAL_SEC", float),
    "sensor_interval": ("POLL_INTERVAL_SEC", float),
    "poll_interval_sec": ("POLL_INTERVAL_SEC", float),
    "level_offset_m": ("LEVEL_OFFSET_M", float),
    "ws_url": ("WS_URL", str),
}


def apply_runtime_config(data: dict) -> bool:
    """Áp dụng cấu hình động từ dict; trả về True nếu thông số MQTT broker thay đổi."""
    broker_changed = False
    for key, val in data.items():
        spec = _RUNTIME_KEYS.get(str(key).lower())
        if not spec or val is None:
            continue
        attr, cast = spec
        try:
            parsed = cast(val)
        except (TypeError, ValueError):
            continue
        if attr in {"MQTT_HOST", "MQTT_HOST_ALT", "MQTT_PORT", "MQTT_PORT_ALT", "MQTT_TLS_ALT", "MQTT_USER", "MQTT_USER_ALT", "MQTT_PASS", "MQTT_PASS_ALT"} and globals().get(attr) != parsed:
            broker_changed = True
        globals()[attr] = parsed
    return broker_changed


def save_runtime_config(updates: dict) -> bool:
    """Lưu cấu hình nhận qua MQTT vào runtime_config.json và áp dụng ngay."""
    current = {}
    if os.path.exists(RUNTIME_CONFIG_PATH):
        try:
            with open(RUNTIME_CONFIG_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    current = loaded
        except Exception:
            pass
    for k, v in updates.items():
        if str(k).lower() in _RUNTIME_KEYS and v is not None:
            current[str(k).lower()] = v
    with open(RUNTIME_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2)
    return apply_runtime_config(current)


if os.path.exists(RUNTIME_CONFIG_PATH):
    try:
        with open(RUNTIME_CONFIG_PATH, "r", encoding="utf-8") as _f:
            _loaded = json.load(_f)
            if isinstance(_loaded, dict):
                apply_runtime_config(_loaded)
    except Exception:
        pass
