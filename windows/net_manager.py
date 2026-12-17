"""Phát hiện kết nối mạng WiFi / 4G / Ethernet trên Windows."""

import socket
import subprocess

import config


def _run(cmd: list[str], timeout: float = 4.0) -> str:
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=timeout)
        return out.decode("utf-8", errors="replace").strip()
    except Exception:
        return ""


def get_default_interface_alias() -> str:
    """Lấy tên interface đang giữ default route trên Windows."""
    out = _run([
        "powershell",
        "-NoProfile",
        "-Command",
        "(Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object RouteMetric,InterfaceMetric | Select-Object -First 1).InterfaceAlias",
    ])
    return out.strip()


def detect_transport() -> str:
    """Trả về 'WIFI', '4G', 'ETH' hoặc 'OFFLINE'."""
    alias = get_default_interface_alias().lower()
    if not alias:
        return "OFFLINE"
    if any(k in alias for k in ("wi-fi", "wifi", "wlan", "wireless")):
        return "WIFI"
    if any(k in alias for k in ("cellular", "mobile", "wwan", "4g", "lte", "rndis", "modem")):
        return "4G"
    return "ETH"


def has_internet(host: str = config.MQTT_HOST, port: int = config.MQTT_PORT, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def ensure_network() -> str:
    """Kiểm tra kết nối mạng; thử kết nối WiFi qua netsh nếu có WIFI_SSID."""
    transport = detect_transport()
    if transport != "OFFLINE":
        return transport
    if config.WIFI_SSID:
        _run(["netsh", "wlan", "connect", f"name={config.WIFI_SSID}"], timeout=10.0)
        transport = detect_transport()
    return transport
