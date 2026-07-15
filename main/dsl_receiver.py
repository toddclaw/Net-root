"""Runs on the secure main Pi. Reads the one-way UART and exposes the DSL
status to root_cause_monitor. No writes to the port, ever.

Silence is treated as UNKNOWN after STALE_S, so a dead sensor or cut wire
shows gray rather than a stale green. Malformed frames are dropped silently;
the parser (dsl_link.parse_frame) is the only surface the DSL side can touch.
"""
from __future__ import annotations

import threading
import time

import serial  # pyserial

from dsl_link import parse_frame
from root_cause_monitor import Reach

PORT = "/dev/ttyAMA0"
BAUD = 9600
STALE_S = 6.0  # ~3x the sensor's send interval


class SerialDslSource:
    def __init__(self, port: str = PORT, baud: int = BAUD) -> None:
        self._ser = serial.Serial(port, baud, timeout=1)
        self._lock = threading.Lock()
        self._dsl = Reach.UNKNOWN
        self._modem = Reach.UNKNOWN
        self._ts = 0.0
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self) -> None:
        while True:
            raw = self._ser.readline()  # bounded by timeout; may be b""
            try:
                line = raw.decode("ascii", "replace")
            except Exception:
                continue
            parsed = parse_frame(line)
            if parsed is None:
                continue
            dsl_s, modem_s, _seq = parsed
            with self._lock:
                self._dsl = Reach(dsl_s)
                self._modem = Reach(modem_s)
                self._ts = time.monotonic()

    def get(self) -> tuple[Reach, Reach]:
        """(dsl_net, modem_gw); UNKNOWN if no fresh frame."""
        with self._lock:
            if time.monotonic() - self._ts > STALE_S:
                return Reach.UNKNOWN, Reach.UNKNOWN
            return self._dsl, self._modem


# ---- integration with root_cause_monitor.collect() -------------------------
#
# The main Pi is now single-homed: no DSL interface, so drop those two probes
# and pull them from the sensor instead. Everything else is unchanged.
#
#   from root_cause_monitor import (
#       NetworkState, PingProbe, SubprocessRunner, diagnose,
#       DECO_IFACE, ETH_IFACE, FIREWALLA_GW, PUBLIC_TARGET, Reach,
#   )
#   from dsl_receiver import SerialDslSource
#
#   runner = SubprocessRunner()
#   dsl = SerialDslSource()
#
#   def collect() -> NetworkState:
#       dsl_net, modem_gw = dsl.get()
#       return NetworkState(
#           deco_gw=PingProbe("deco_gw", DECO_IFACE, FIREWALLA_GW).run(runner),
#           fw_gw=PingProbe("fw_gw", ETH_IFACE, FIREWALLA_GW).run(runner),
#           vpn_net=PingProbe("vpn_net", ETH_IFACE, PUBLIC_TARGET).run(runner),
#           dsl_net=dsl_net,
#           modem_gw=modem_gw,
#       )
#
#   # then, in your polling loop:  diagnose(collect())
