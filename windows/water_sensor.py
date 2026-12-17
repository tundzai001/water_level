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


def create_mqtt_client():
    if not config.MQTT_ENABLE or mqtt is None:
        if config.MQTT_ENABLE and mqtt is None:
            print("[MQTT][WARN] Chua cai paho-mqtt, chi in console.")
        return None
    client_id = f"{config.DEVICE_ID}_{int(time.time())}"
    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    else:
        client = mqtt.Client(client_id=client_id)
    if config.MQTT_USER:
        client.username_pw_set(config.MQTT_USER, config.MQTT_PASS)
    try:
        client.connect(config.MQTT_HOST, config.MQTT_PORT, keepalive=60)
        client.loop_start()
        print(f"[MQTT] Da ket noi broker {config.MQTT_HOST}:{config.MQTT_PORT}")
        return client
    except Exception as exc:
        print(f"[MQTT][ERR] Khong ket noi duoc broker: {exc}")
        return None


def main():
    transport = net_manager.ensure_network()
    print(f"[SYS] Platform: {config.PLATFORM} | Net: {transport} | Device ID: {config.DEVICE_ID}")

    client = create_mqtt_client()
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

                    if config.MQTT_ENABLE and client is None and (now - last_reconnect >= 10.0):
                        last_reconnect = now
                        if transport != "OFFLINE" or net_manager.has_internet():
                            client = create_mqtt_client()

                    res = read_water_sensor(ser)
                    if res:
                        level_m, pressure_kpa = res
                        level_m = round(level_m, 3)
                        pressure_kpa = round(pressure_kpa, 2)
                        print(f"[SENSOR] Muc nuoc: {level_m:.3f} m | Ap suat: {pressure_kpa:.2f} kPa | Net: {transport}")

                        if client and transport != "OFFLINE" and (now - last_pub >= config.PUBLISH_INTERVAL_SEC):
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
                            info = client.publish(config.MQTT_TOPIC, payload, qos=0, retain=False)
                            if info.rc == mqtt.MQTT_ERR_SUCCESS:
                                print(f"[MQTT][TX] {config.MQTT_TOPIC} -> {payload}")
                    else:
                        print("[SENSOR][ERR] Timeout hoac sai CRC")

                    time.sleep(config.POLL_INTERVAL_SEC)
        except serial.SerialException as exc:
            print(f"[SENSOR][WARN] Mat ket noi cong {port}: {exc}. Dang quet lai...")
            time.sleep(2.0)


if __name__ == "__main__":
    main()
