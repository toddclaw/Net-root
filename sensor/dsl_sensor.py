"""Runs on the Pi Zero 2 W. Connected ONLY to the DSL modem WiFi.

Pings the ISP (and the modem's own gateway) over its single interface and
pushes a status frame down the UART every INTERVAL seconds. It only ever
writes; there is no reader here, mirroring the physical one-way link.

    pip install pyserial --break-system-packages
"""
from __future__ import annotations

import subprocess
import time

import serial  # pyserial

from dsl_link import encode_frame

PORT = "/dev/ttyAMA0"
BAUD = 9600
IFACE = "wlan0"           # the Zero's only radio, on the DSL WiFi
PUBLIC_TARGET = "1.1.1.1"
MODEM_GW = "192.168.100.1"
INTERVAL = 2.0


def _reach(target: str) -> str:
    try:
        code = subprocess.run(
            ["ping", "-I", IFACE, "-c", "2", "-W", "2", "-n", target],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ).returncode
    except OSError:
        return "unknown"
    return "up" if code == 0 else ("down" if code == 1 else "unknown")


def main() -> None:
    seq = 0
    with serial.Serial(PORT, BAUD, timeout=1) as ser:
        while True:
            dsl = _reach(PUBLIC_TARGET)
            modem = _reach(MODEM_GW)
            ser.write(encode_frame(dsl, modem, seq))
            ser.flush()
            seq += 1
            time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
