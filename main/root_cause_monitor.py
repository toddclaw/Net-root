"""Root-cause network monitor for a Pi with three vantage points.

Topology (Deco X55 in AP mode, Firewalla is gateway + DHCP, VPN kill switch ON):

    eth0  -> Firewalla LAN  (reference path; internet egresses through NordVPN)
    wlan0 -> Deco WiFi       (also lands on Firewalla LAN in AP/bridge mode)
    wlan1 -> DSL modem WiFi  (independent path to the ISP; bypasses Firewalla+VPN)

Each probe is pinned to its interface via `ping -I <ifname>`, which sets
SO_BINDTODEVICE so the packet leaves that NIC regardless of the routing table.
That is what stops a "DSL" ping from silently leaking out eth0.

Design seam for TDD: probes take an injected CommandRunner, and diagnose() is a
pure function over a NetworkState. Neither needs a live network to test.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from enum import Enum
from typing import Protocol


# ---- configuration (edit these) --------------------------------------------

ETH_IFACE = "eth0"        # to Firewalla
DECO_IFACE = "wlan0"      # to Deco WiFi
DSL_IFACE = "wlan1"       # to DSL modem WiFi (USB dongle)

FIREWALLA_GW = "192.168.45.1"   # your Firewalla LAN gateway (you get DHCP here)
PUBLIC_TARGET = "1.1.1.1"       # stable public anycast IP
DSL_MODEM_GW = "192.168.100.1"  # modem's own LAN IP (optional; refines DSL detail)

PING_COUNT = 2
PING_TIMEOUT_S = 2


# ---- probe primitives ------------------------------------------------------

class Reach(Enum):
    UP = "up"
    DOWN = "down"
    UNKNOWN = "unknown"   # probe could not run (iface missing, error)


class CommandRunner(Protocol):
    def run(self, args: list[str]) -> int:
        """Return the process exit code. Inject a fake in tests."""
        ...


class SubprocessRunner:
    def run(self, args: list[str]) -> int:
        try:
            return subprocess.run(
                args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            ).returncode
        except OSError:
            return 2  # treat exec failure as UNKNOWN


@dataclass(frozen=True)
class PingProbe:
    """Reachability of `target` forced out `iface` via SO_BINDTODEVICE."""
    name: str
    iface: str
    target: str

    def run(self, runner: CommandRunner) -> Reach:
        code = runner.run([
            "ping", "-I", self.iface,
            "-c", str(PING_COUNT),
            "-W", str(PING_TIMEOUT_S),
            "-n", self.target,
        ])
        # iputils: 0 = reply, 1 = ran but no reply, other = error/misuse.
        if code == 0:
            return Reach.UP
        if code == 1:
            return Reach.DOWN
        return Reach.UNKNOWN


# ---- collected state -------------------------------------------------------

@dataclass(frozen=True)
class NetworkState:
    deco_gw: Reach      # Firewalla gateway over the Deco radio
    fw_gw: Reach        # Firewalla gateway over ethernet
    vpn_net: Reach      # public IP over ethernet (i.e. through the VPN)
    dsl_net: Reach      # public IP over the DSL WiFi (independent of Firewalla)
    modem_gw: Reach = Reach.UNKNOWN  # modem's own LAN IP; refines DSL detail


def collect(runner: CommandRunner) -> NetworkState:
    return NetworkState(
        deco_gw=PingProbe("deco_gw", DECO_IFACE, FIREWALLA_GW).run(runner),
        fw_gw=PingProbe("fw_gw", ETH_IFACE, FIREWALLA_GW).run(runner),
        vpn_net=PingProbe("vpn_net", ETH_IFACE, PUBLIC_TARGET).run(runner),
        dsl_net=PingProbe("dsl_net", DSL_IFACE, PUBLIC_TARGET).run(runner),
        modem_gw=PingProbe("modem_gw", DSL_IFACE, DSL_MODEM_GW).run(runner),
    )


# ---- diagnosis (pure) ------------------------------------------------------

class Panel(Enum):
    DECO = "deco"
    VPN = "vpn"      # the Firewalla / VPN link
    DSL = "dsl"


class Status(Enum):
    GREEN = "green"   # healthy
    RED = "red"       # root cause of the outage
    AMBER = "amber"   # affected downstream, but not the cause
    GRAY = "gray"     # monitor can't tell (probe failed / cabling)


@dataclass(frozen=True)
class Diagnosis:
    panels: dict[Panel, Status]
    root_cause: Panel | None
    detail: str


def diagnose(s: NetworkState) -> Diagnosis:
    up = Reach.UP

    # eth0 carrier itself dead but Deco reaches Firewalla -> Pi cabling, not the
    # network. Flag as monitor-side rather than blaming the VPN.
    eth_dead = s.fw_gw != up and s.deco_gw == up
    if eth_dead and s.vpn_net != up:
        return _mk(Status.GRAY, None,
                   "Pi ethernet link to Firewalla is down (cable/port) — "
                   "network status can't be trusted; fix the Pi's wired link.")

    fw_reachable = s.fw_gw == up or s.deco_gw == up

    # Precedence: report the most-upstream fault as the single root cause.
    if s.dsl_net != up:
        detail = ("DSL/ISP down."
                  if s.modem_gw == up or s.modem_gw == Reach.UNKNOWN
                  else "DSL modem unreachable (power/hardware).")
        return Diagnosis(
            panels={Panel.DSL: Status.RED,
                    Panel.VPN: Status.AMBER,
                    Panel.DECO: Status.GREEN if s.deco_gw == up else Status.AMBER},
            root_cause=Panel.DSL, detail=detail)

    if not fw_reachable:
        return Diagnosis(
            panels={Panel.VPN: Status.RED,
                    Panel.DECO: Status.AMBER,
                    Panel.DSL: Status.GREEN},
            root_cause=Panel.VPN,
            detail="Firewalla LAN unreachable on both paths — box down or LAN dead.")

    if s.vpn_net != up:
        return Diagnosis(
            panels={Panel.VPN: Status.RED,
                    Panel.DECO: Status.GREEN,
                    Panel.DSL: Status.GREEN},
            root_cause=Panel.VPN,
            detail="Firewalla up, DSL up, but no internet — VPN dropped and the "
                   "kill switch is blocking (root cause: VPN).")

    if s.deco_gw != up and s.fw_gw == up:
        return Diagnosis(
            panels={Panel.DECO: Status.RED,
                    Panel.VPN: Status.GREEN,
                    Panel.DSL: Status.GREEN},
            root_cause=Panel.DECO,
            detail="Deco radio/backhaul down — wired path is fine.")

    return _mk(Status.GREEN, None, "All paths healthy.")


def _mk(status: Status, root: Panel | None, detail: str) -> Diagnosis:
    return Diagnosis({p: status for p in Panel}, root, detail)


# ---- demo ------------------------------------------------------------------

if __name__ == "__main__":
    d = diagnose(collect(SubprocessRunner()))
    for panel, status in d.panels.items():
        print(f"{panel.value:5} {status.value}")
    print("root:", d.root_cause.value if d.root_cause else "none", "--", d.detail)
