#!/usr/bin/env python3
"""Main poll loop for the root-cause monitor (runs on the main Pi).

Ties interface-pinned probes -> diagnose() -> outage logging, with debounce so
a single dropped packet doesn't flap a panel. Renders a console line each tick;
swap render() for the ST7789 display layer later.
"""
from __future__ import annotations

import time

from root_cause_monitor import (
    NetworkState, PingProbe, SubprocessRunner, diagnose,
    DECO_IFACE, ETH_IFACE, FIREWALLA_GW, PUBLIC_TARGET, Reach, Panel,
)
from outage_log import OutageLogger
from uptime_source import NoUptime

POLL_S = 5.0
DEBOUNCE = 3          # consecutive identical Deco readings before we commit an edge


class NullDsl:
    def get(self) -> tuple[Reach, Reach]:
        return Reach.UNKNOWN, Reach.UNKNOWN


def make_dsl_source():
    """Serial receiver if the UART is present, else a null source (DSL=UNKNOWN)."""
    try:
        from dsl_receiver import SerialDslSource
        return SerialDslSource()
    except Exception as e:  # no port wired yet / pyserial missing
        print(f"[warn] DSL serial source unavailable ({e}); DSL reads UNKNOWN")
        return NullDsl()


def render(diag) -> None:
    cells = "  ".join(f"{p.value}:{diag.panels[p].value}" for p in Panel)
    root = diag.root_cause.value if diag.root_cause else "none"
    print(f"{time.strftime('%H:%M:%S')}  {cells}  root={root}  {diag.detail}")


class Debounce:
    """Return the Deco status only once it has held for `k` consecutive ticks."""
    def __init__(self, k: int) -> None:
        self.k, self._v, self._n, self._stable = k, None, 0, None

    def feed(self, v):
        if v == self._v:
            self._n += 1
        else:
            self._v, self._n = v, 1
        if self._n >= self.k:
            self._stable = v
        return self._stable


def main() -> None:
    runner = SubprocessRunner()
    dsl = make_dsl_source()
    uptime = NoUptime()              # swap for HomeAssistantUptime(...) to cross-check
    logger = OutageLogger("deco_outages.jsonl")
    deco_debounce = Debounce(DEBOUNCE)

    while True:
        dsl_net, modem_gw = dsl.get()
        state = NetworkState(
            deco_gw=PingProbe("deco_gw", DECO_IFACE, FIREWALLA_GW).run(runner),
            fw_gw=PingProbe("fw_gw", ETH_IFACE, FIREWALLA_GW).run(runner),
            vpn_net=PingProbe("vpn_net", ETH_IFACE, PUBLIC_TARGET).run(runner),
            dsl_net=dsl_net,
            modem_gw=modem_gw,
        )
        diag = diagnose(state)
        render(diag)

        stable = deco_debounce.feed(diag.panels[Panel.DECO])
        if stable is not None:
            logger.observe(time.time(), stable, uptime.uptime_seconds())

        time.sleep(POLL_S)


if __name__ == "__main__":
    main()
