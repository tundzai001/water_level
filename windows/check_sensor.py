#!/usr/bin/env python3
"""Quét & giải mã toàn bộ thanh ghi nhận diện + hiệu chuẩn cảm biến Holykell (HPT604 / HPT606)."""

import glob
import os
import struct
import sys
import serial
from serial.tools import list_ports

UNITS = {
    0: "Pa", 1: "kPa", 2: "MPa", 3: "bar", 4: "psi", 5: "atm",
    6: "mH2O", 7: "cmH2O", 8: "mmH2O", 9: "inH2O", 10: "ftH2O",
    11: "kg/cm2", 12: "mbar", 13: "mmHg", 14: "inHg", 15: "Torr",
    16: "m", 17: "cm", 18: "mm", 19: "°C",
}
BAUDS = {0: 19200, 1: 9600, 2: 4800, 3: 2400, 4: 1200}
PARITY = {0: "odd", 1: "none", 2: "even"}


def crc16_modbus(data: bytes) -> bytes:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if (crc & 1) else (crc >> 1)
    return struct.pack("<H", crc)


def read_regs(ser: serial.Serial, slave: int, addr: int, count: int) -> bytes | None:
    req = struct.pack(">BBHH", slave, 0x03, addr, count)
    frame = req + crc16_modbus(req)
    ser.reset_input_buffer()
    ser.write(frame)
    expected = 5 + count * 2
    resp = ser.read(expected)
    print(f"TX [0x{addr:04X} x{count}]: {frame.hex(' ').upper()}")
    if len(resp) != expected or crc16_modbus(resp[:-2]) != resp[-2:]:
        print(f"RX [ERR]: {resp.hex(' ').upper() if resp else 'TIMEOUT'}")
        return None
    if resp[0] != slave or resp[1] != 0x03 or resp[2] != count * 2:
        print(f"RX [ERR]: {resp.hex(' ').upper()}")
        return None
    print(f"RX [OK ]: {resp.hex(' ').upper()}")
    return resp[3:-2]


def find_ports() -> list[str]:
    if len(sys.argv) > 1:
        return [sys.argv[1]]
    ports = [p.device for p in list_ports.comports() if "Bluetooth" not in p.device and "debug" not in p.device]
    for pattern in ("/dev/cu.usb*", "/dev/ttyUSB*", "/dev/ttyACM*"):
        for path in sorted(glob.glob(pattern)):
            if path not in ports and os.path.exists(path):
                ports.append(path)
    return ports


def main():
    slave = int(os.getenv("SENSOR_SLAVE", "1"))
    ports = find_ports()
    if not ports:
        print("Khong tim thay cong USB-RS485.")
        return

    for port in ports:
        for baud in (9600, 19200, 4800):
            try:
                with serial.Serial(port, baud, timeout=0.4) as ser:
                    cfg = read_regs(ser, slave, 0x0000, 9)
                    if cfg is None:
                        continue
                    print(f"\n=== TIM THAY CAM BIEN TREN {port} ({baud} 8N1, slave={slave}) ===")
                    s_type, s_addr, s_baud, s_parity, density, u_press, u_level, u_temp = struct.unpack(">HHHHfHHH", cfg)
                    print(f"Sensor Type (0x0000): {s_type} (0x{s_type:04X})")
                    print(f"Slave Addr  (0x0001): {s_addr}")
                    print(f"Baud / Par  (0x0002): {BAUDS.get(s_baud, s_baud)} / {PARITY.get(s_parity, s_parity)}")
                    print(f"Density     (0x0004): {density:.3f} (mac dinh nuoc = 1000.000)")
                    print(f"Units P/L/T (0x0006): {UNITS.get(u_press, u_press)} / {UNITS.get(u_level, u_level)} / {UNITS.get(u_temp, u_temp)}\n")

                    meas = read_regs(ser, slave, 0x0010, 6)
                    if meas:
                        rp, dp, rl, dl = struct.unpack(">iHiH", meas)
                        p = rp / (10 ** dp) if dp <= 6 else rp
                        l = rl / (10 ** dl) if dl <= 6 else rl
                        print(f"Int Pressure (0x0010): {p} {UNITS.get(u_press, '')} (raw={rp}, dec={dp})")
                        print(f"Int Level    (0x0013): {l} {UNITS.get(u_level, '')} (raw={rl}, dec={dl})\n")

                    ver = read_regs(ser, slave, 0x0022, 2)
                    if ver:
                        hw, sw = struct.unpack(">HH", ver)
                        print(f"HW / SW Ver (0x0022): {hw} / {sw}\n")

                    cal = read_regs(ser, slave, 0x0037, 4)
                    if cal:
                        p_off, blind = struct.unpack(">ff", cal)
                        print(f"Press Offset(0x0037): {p_off:.4f}")
                        print(f"Blind Area  (0x0039): {blind:.4f} mm\n")

                    flt = read_regs(ser, slave, 0x003C, 4)
                    if flt:
                        fp, fl = struct.unpack(">ff", flt)
                        print(f"Float Press (0x003C): {fp:.4f} {UNITS.get(u_press, '')}")
                        print(f"Float Level (0x003E): {fl:.4f} {UNITS.get(u_level, '')}\n")

                    temp_flt = read_regs(ser, slave, 0x0040, 2)
                    if temp_flt:
                        (ft,) = struct.unpack(">f", temp_flt)
                        print(f"Float Temp  (0x0040): {ft:.2f} °C")

                    meta = read_regs(ser, slave, 0x002D, 6)
                    if meta:
                        cal_date, s1, s2, s3, s4 = struct.unpack(">IHHHH", meta)
                        print(f"Cal Date    (0x002D): {cal_date}")
                        print(f"Serial Regs (0x002F): {s1:04X} {s2:04X} {s3:04X} {s4:04X}")

                    misc = read_regs(ser, slave, 0x0033, 4)
                    if misc:
                        op_mode, filt_t, _, auto_rep = struct.unpack(">HHHH", misc)
                        print(f"Mode/Filter/AutoRep : {op_mode} / {filt_t / 10:.1f}s / {auto_rep}s\n")

                    print("--- Quet toan bo thanh ghi 0x0000..0x004F ---")
                    for base in range(0x0000, 0x0050, 16):
                        block = read_regs(ser, slave, base, 16)
                        if block:
                            vals = struct.unpack(">16H", block)
                            non_zero = [f"0x{base + i:02X}={v}(0x{v:04X})" for i, v in enumerate(vals) if v != 0]
                            print("  Non-zero:", ", ".join(non_zero) if non_zero else "(all 0)")

                    print("\n--- Do on dinh 5 lan lien tiep ---")
                    for idx in range(5):
                        s = read_regs(ser, slave, 0x003C, 4)
                        if s:
                            fp, fl = struct.unpack(">ff", s)
                            print(f"  #{idx + 1}: P={fp:.4f} {UNITS.get(u_press, '')} | L={fl:.4f} {UNITS.get(u_level, '')}")
                    return
            except serial.SerialException as exc:
                print(f"Bo qua {port} ({baud}): {exc}")


if __name__ == "__main__":
    main()
