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


def _modbus_read_holding(ser: serial.Serial, slave: int, addr: int, count: int) -> bytes | None:
    req = struct.pack(">BBHH", slave, 0x03, addr, count)
    ser.reset_input_buffer()
    ser.write(req + crc16_modbus(req))

    expected_len = 5 + count * 2
    resp = ser.read(expected_len)
    if len(resp) != expected_len or crc16_modbus(resp[:-2]) != resp[-2:]:
        return None
    if resp[0] != slave or resp[1] != 0x03 or resp[2] != count * 2:
        return None
    return resp[3:-2]


def read_water_sensor(ser: serial.Serial) -> dict | None:
    data = _modbus_read_holding(ser, config.SENSOR_SLAVE, 0x0010, 6)
    if data is None:
        return None
    raw_press, dec_press, raw_level, dec_level = struct.unpack(">iHiH", data)
    pressure_kpa = raw_press / (10 ** dec_press) if dec_press <= 6 else raw_press
    level_m = (raw_level / (10 ** dec_level) if dec_level <= 6 else raw_level) + config.LEVEL_OFFSET_M
    return {
        "water_level": {
            "level_m": round(level_m, 3),
            "pressure_kpa": round(pressure_kpa, 2),
        }
    }


def read_rain_sensor(ser: serial.Serial) -> dict | None:
    data = _modbus_read_holding(ser, config.SENSOR_SLAVE, config.SENSOR_REG_ADDR, 1)
    if data is None:
        return None
    raw = struct.unpack(">H", data)[0]
    rainfall_mm = round(raw * config.SENSOR_SCALE + config.SENSOR_OFFSET, 2)
    return {"rain": {"rainfall_mm": rainfall_mm}}


def read_generic_sensor(ser: serial.Serial) -> dict | None:
    count = max(1, min(config.SENSOR_REG_COUNT, 2))
    data = _modbus_read_holding(ser, config.SENSOR_SLAVE, config.SENSOR_REG_ADDR, count)
    if data is None:
        return None
    raw = struct.unpack(">i" if count == 2 else ">h", data)[0]
    value = round(raw * config.SENSOR_SCALE + config.SENSOR_OFFSET, 3)
    return {"generic": {"value": value}}


SENSOR_READERS = {
    "water_level": read_water_sensor,
    "rain": read_rain_sensor,
    "generic": read_generic_sensor,
}


def read_configured_sensor(ser: serial.Serial) -> dict | None:
    reader = SENSOR_READERS.get(config.SENSOR_TYPE, read_generic_sensor)
    return reader(ser)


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
                    if read_configured_sensor(ser) is not None:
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

                    sensors = read_configured_sensor(ser)
                    if sensors:
                        summary = " | ".join(
                            f"{k}: {', '.join(f'{mk}={mv}' for mk, mv in v.items())}"
                            for k, v in sensors.items()
                        )
                        print(f"[SENSOR] {summary} | Net: {transport}")

                        if client and transport != "OFFLINE" and (now - last_pub >= config.PUBLISH_INTERVAL_SEC):
                            last_pub = now
                            body = {
                                "device_id": config.DEVICE_ID,
                                "platform": config.PLATFORM,
                                "device_type": "environment_monitoring",
                                "sensor_type": config.SENSOR_TYPE,
                                "sensors": sensors,
                                "transport": transport,
                                "uptime_s": int(now - started),
                            }
                            if "water_level" in sensors:
                                body.update(sensors["water_level"])
                            payload = json.dumps(body)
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
