#!/usr/bin/env python3
"""Tự động nhận diện cổng COM RS485, đọc cảm biến và gửi MQTT trên Windows."""

import json
import socket
import struct
import time
import serial
from serial.tools import list_ports

import config
import net_manager

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

try:
    import websocket
except ImportError:
    websocket = None

_mqtt_reload_needed = False
_ws_conn = None


def crc16_modbus(data: bytes) -> bytes:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if (crc & 1) else (crc >> 1)
    return struct.pack("<H", crc)


def read_water_sensor(ser: serial.Serial):
    req = struct.pack(">BBHH", config.SENSOR_SLAVE, 0x03, 0x0010, 6)
    ser.reset_input_buffer()
    ser.write(req + crc16_modbus(req))

    resp = ser.read(17)
    if len(resp) != 17 or crc16_modbus(resp[:-2]) != resp[-2:]:
        return None
    if resp[0] != config.SENSOR_SLAVE or resp[1] != 0x03 or resp[2] != 12:
        return None

    raw_press, dec_press, raw_level, dec_level = struct.unpack(">iHiH", resp[3:15])
    pressure_kpa = raw_press / (10 ** dec_press) if dec_press <= 6 else raw_press
    level_m = (raw_level / (10 ** dec_level) if dec_level <= 6 else raw_level) + config.LEVEL_OFFSET_M
    return level_m, pressure_kpa


def candidate_ports() -> list[str]:
    if config.SENSOR_PORT != "auto":
        return [config.SENSOR_PORT]
    return [p.device for p in list_ports.comports()]


def auto_detect_sensor_port() -> tuple[str, int] | None:
    bauds = [config.SENSOR_BAUD] + [b for b in (9600, 19200, 4800) if b != config.SENSOR_BAUD]
    for port in candidate_ports():
        for baud in bauds:
            try:
                with serial.Serial(port, baud, timeout=0.35) as ser:
                    if read_water_sensor(ser) is not None:
                        return port, baud
            except serial.SerialException:
                continue
    return None


def has_internet(host: str = config.MQTT_HOST, port: int = config.MQTT_PORT, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _on_mqtt_connect(client, userdata, flags, reason_code, properties=None):
    client.subscribe(f"sensors/{config.DEVICE_ID}/config", qos=1)
    client.subscribe("sensors/all/config", qos=1)


def _apply_remote_config(raw: str | bytes, source: str):
    global _mqtt_reload_needed
    try:
        data = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
        if isinstance(data, dict) and data.get("type") == "sensor_config" and isinstance(data.get("config"), dict):
            data = data["config"]
        if isinstance(data, dict) and config.save_runtime_config(data):
            print(f"[CFG][{source}] Cap nhat MQTT broker moi: {config.MQTT_HOST}:{config.MQTT_PORT}")
            _mqtt_reload_needed = True
    except Exception as exc:
        print(f"[CFG][WARN] Bo qua config loi ({source}): {exc}")


def _on_mqtt_message(client, userdata, msg):
    _apply_remote_config(msg.payload, "MQTT")


def create_mqtt_client(
    host: str | None = None,
    tag: str = "",
    port: int | None = None,
    tls: bool = False,
    user: str | None = None,
    password: str | None = None,
):
    target_host = (host if host is not None else config.MQTT_HOST).strip()
    target_port = port if port is not None else config.MQTT_PORT
    target_user = user if user is not None else config.MQTT_USER
    target_pass = password if password is not None else config.MQTT_PASS
    if not config.MQTT_ENABLE or not target_host or mqtt is None:
        if config.MQTT_ENABLE and mqtt is None and not tag:
            print("[MQTT][WARN] Chua cai paho-mqtt, chi in console.")
        return None
    suffix = f"_{tag}" if tag else ""
    client_id = f"{config.DEVICE_ID}{suffix}_{int(time.time())}"
    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    else:
        client = mqtt.Client(client_id=client_id)
    client.on_connect = _on_mqtt_connect
    client.on_message = _on_mqtt_message
    if tls:
        client.tls_set()
    if target_user:
        client.username_pw_set(target_user, target_pass)
    try:
        client.connect(target_host, target_port, keepalive=60)
        client.loop_start()
        print(f"[MQTT] Da ket noi broker {target_host}:{target_port}{' (TLS)' if tls else ''}")
        return client
    except Exception as exc:
        print(f"[MQTT][ERR] Khong ket noi duoc broker {target_host}:{target_port}: {exc}")
        return None


def _create_alt_client():
    alt_host = config.MQTT_HOST_ALT.strip()
    if not alt_host or (alt_host == config.MQTT_HOST and config.MQTT_PORT_ALT == config.MQTT_PORT):
        return None
    return create_mqtt_client(
        alt_host,
        "alt",
        port=config.MQTT_PORT_ALT,
        tls=config.MQTT_TLS_ALT,
        user=config.MQTT_USER_ALT,
        password=config.MQTT_PASS_ALT,
    )


def _close_mqtt(client):
    if client is None:
        return
    try:
        client.loop_stop()
        client.disconnect()
    except Exception:
        pass


def send_via_websocket(payload: str) -> bool:
    global _ws_conn
    if websocket is None or not config.WS_URL:
        return False
    url = f"{config.WS_URL.rstrip('/')}/{config.DEVICE_ID}"
    try:
        if _ws_conn is None:
            _ws_conn = websocket.create_connection(url, timeout=5)
        _ws_conn.send(payload)
        _ws_conn.settimeout(0.05)
        try:
            incoming = _ws_conn.recv()
            if incoming:
                _apply_remote_config(incoming, "WS")
        except Exception:
            pass
        finally:
            if _ws_conn is not None:
                _ws_conn.settimeout(5)
        return True
    except Exception as exc:
        print(f"[WS][ERR] Loi gui WebSocket ({url}): {exc}")
        try:
            if _ws_conn is not None:
                _ws_conn.close()
        except Exception:
            pass
        _ws_conn = None
        return False


def main():
    global _mqtt_reload_needed
    transport = net_manager.ensure_network()
    print(f"[SYS] Platform: {config.PLATFORM} | Net: {transport} | Device ID: {config.DEVICE_ID}")

    client = create_mqtt_client(config.MQTT_HOST)
    alt_client = _create_alt_client()
    started = time.monotonic()
    last_pub = 0.0
    last_reconnect = 0.0
    last_net_check = started

    while True:
        detected = auto_detect_sensor_port()
        if not detected:
            print("[SENSOR][WAIT] Chua tim thay cam bien RS485, thu lai sau 3s...")
            time.sleep(3.0)
            continue

        port, baud = detected
        print(f"[SENSOR] Da nhan dien cam bien tren {port} ({baud} 8N1)")

        try:
            with serial.Serial(port, baud, timeout=0.5) as ser:
                while True:
                    now = time.monotonic()
                    if now - last_net_check >= 10.0:
                        last_net_check = now
                        transport = net_manager.detect_transport()

                    if _mqtt_reload_needed:
                        _mqtt_reload_needed = False
                        _close_mqtt(client)
                        _close_mqtt(alt_client)
                        client = create_mqtt_client(config.MQTT_HOST)
                        alt_client = _create_alt_client()
                        last_reconnect = now

                    if config.MQTT_ENABLE and (now - last_reconnect >= 30.0):
                        alt_host = config.MQTT_HOST_ALT.strip()
                        need_primary = client is None or not client.is_connected()
                        need_alt = bool(alt_host and not (alt_host == config.MQTT_HOST and config.MQTT_PORT_ALT == config.MQTT_PORT)) and (alt_client is None or not alt_client.is_connected())
                        if (need_primary or need_alt) and (transport != "OFFLINE" or net_manager.has_internet()):
                            last_reconnect = now
                            if need_primary:
                                _close_mqtt(client)
                                client = create_mqtt_client(config.MQTT_HOST)
                            if need_alt:
                                _close_mqtt(alt_client)
                                alt_client = _create_alt_client()

                    res = read_water_sensor(ser)
                    if res:
                        level_m, pressure_kpa = res
                        level_m = round(level_m, 3)
                        pressure_kpa = round(pressure_kpa, 2)
                        print(f"[SENSOR] Muc nuoc: {level_m:.3f} m | Ap suat: {pressure_kpa:.2f} kPa | Net: {transport}")

                        if transport != "OFFLINE" and (now - last_pub >= config.PUBLISH_INTERVAL_SEC):
                            last_pub = now
                            payload = json.dumps({
                                "device_id": config.DEVICE_ID,
                                "platform": config.PLATFORM,
                                "device_type": "environment_monitoring",
                                "sensors": {
                                    "water_level": {
                                        "level_m": level_m,
                                        "pressure_kpa": pressure_kpa,
                                    }
                                },
                                "level_m": level_m,
                                "pressure_kpa": pressure_kpa,
                                "transport": transport,
                                "uptime_s": int(now - started),
                            })
                            sent_mqtt = False
                            if client and client.is_connected():
                                info = client.publish(config.MQTT_TOPIC, payload, qos=0, retain=False)
                                if info.rc == mqtt.MQTT_ERR_SUCCESS:
                                    sent_mqtt = True
                                    print(f"[MQTT][TX] {config.MQTT_HOST} {config.MQTT_TOPIC} -> {payload}")
                            if not sent_mqtt and send_via_websocket(payload):
                                print(f"[WS][TX] {config.WS_URL}/{config.DEVICE_ID} -> {payload}")
                            if alt_client and alt_client.is_connected():
                                alt_info = alt_client.publish(config.MQTT_TOPIC, payload, qos=0, retain=False)
                                if alt_info.rc == mqtt.MQTT_ERR_SUCCESS:
                                    print(f"[MQTT][TX-ALT] {config.MQTT_HOST_ALT} {config.MQTT_TOPIC}")
                    else:
                        print("[SENSOR][ERR] Timeout hoac sai CRC")

                    time.sleep(config.POLL_INTERVAL_SEC)
        except serial.SerialException as exc:
            print(f"[SENSOR][WARN] Mat ket noi cong {port}: {exc}. Dang quet lai...")
            time.sleep(2.0)


if __name__ == "__main__":
    main()
