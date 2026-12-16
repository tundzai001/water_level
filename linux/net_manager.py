"""Phát hiện và duy trì kết nối WiFi / 4G trên Raspberry Pi."""

import shutil
import socket
import subprocess
from typing import Optional
import config


def _run(cmd: list[str], timeout: float = 5.0) -> str:
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=timeout)
        return out.decode("utf-8", errors="replace").strip()
    except Exception:
        return ""


def get_default_interface() -> str:
    """Lấy interface đang giữ default route trên Linux."""
    out = _run(["ip", "route", "show", "default"])
    parts = out.split()
    if "dev" in parts:
        idx = parts.index("dev")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return ""


def detect_transport() -> str:
    """Trả về 'WIFI', '4G', 'ETH' hoặc 'OFFLINE'."""
    iface = get_default_interface()
    if not iface:
        return "OFFLINE"
    if iface == config.WIFI_INTERFACE or iface.startswith("wl"):
        return "WIFI"
    if iface in config.CELLULAR_INTERFACES or iface.startswith(("wwan", "ppp", "usb")):
        return "4G"
    return "ETH"


def has_internet(host: str = config.MQTT_HOST, port: int = config.MQTT_PORT, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def ensure_network() -> str:
    """Kiểm tra kết nối mạng; thử kết nối WiFi qua nmcli nếu đang mất mạng."""
    transport = detect_transport()
    if transport != "OFFLINE":
        return transport

    if config.WIFI_SSID and shutil.which("nmcli"):
        cmd = ["nmcli", "dev", "wifi", "connect", config.WIFI_SSID]
        if config.WIFI_PASSWORD:
            cmd += ["password", config.WIFI_PASSWORD]
        _run(cmd, timeout=15.0)
        transport = detect_transport()

    return transport


def get_wifi_ssid() -> Optional[str]:
    if shutil.which("iwgetid"):
        ssid = _run(["iwgetid", "-r"])
        return ssid or None
    return None
