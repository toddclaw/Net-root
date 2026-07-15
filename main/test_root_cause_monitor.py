"""Tests: diagnose() is pure, probes take a fake runner. No network needed."""
import root_cause_monitor as m
from root_cause_monitor import Reach, Panel, Status, NetworkState, diagnose


UP, DOWN = Reach.UP, Reach.DOWN


def state(deco=UP, fw=UP, vpn=UP, dsl=UP, modem=UP) -> NetworkState:
    return NetworkState(deco_gw=deco, fw_gw=fw, vpn_net=vpn, dsl_net=dsl, modem_gw=modem)


def test_all_healthy():
    d = diagnose(state())
    assert d.root_cause is None
    assert all(v is Status.GREEN for v in d.panels.values())


def test_dsl_is_root_and_masks_downstream():
    d = diagnose(state(vpn=DOWN, dsl=DOWN))  # VPN also has no net, but DSL is the cause
    assert d.root_cause is Panel.DSL
    assert d.panels[Panel.DSL] is Status.RED
    assert d.panels[Panel.VPN] is Status.AMBER


def test_kill_switch_dropped_internet():
    d = diagnose(state(vpn=DOWN))  # fw + dsl fine, only through-VPN net is down
    assert d.root_cause is Panel.VPN
    assert d.panels[Panel.DECO] is Status.GREEN
    assert d.panels[Panel.DSL] is Status.GREEN


def test_firewalla_box_dead():
    d = diagnose(state(deco=DOWN, fw=DOWN, vpn=DOWN))  # dsl still up
    assert d.root_cause is Panel.VPN
    assert d.panels[Panel.DSL] is Status.GREEN


def test_deco_radio_down_only():
    d = diagnose(state(deco=DOWN))  # wired + internet + dsl all fine
    assert d.root_cause is Panel.DECO


def test_pi_ethernet_cable_flagged_as_monitor_fault():
    d = diagnose(state(fw=DOWN, vpn=DOWN))  # eth dead but Deco reaches Firewalla
    assert d.root_cause is None
    assert all(v is Status.GRAY for v in d.panels.values())


def test_probe_uses_bindtodevice_and_maps_exit_codes():
    class FakeRunner:
        def __init__(self, code): self.code, self.seen = code, None
        def run(self, args): self.seen = args; return self.code

    r = FakeRunner(0)
    assert m.PingProbe("p", "wlan1", "1.1.1.1").run(r) is Reach.UP
    assert "-I" in r.seen and "wlan1" in r.seen  # interface-pinned
    assert m.PingProbe("p", "wlan1", "1.1.1.1").run(FakeRunner(1)) is Reach.DOWN
    assert m.PingProbe("p", "wlan1", "1.1.1.1").run(FakeRunner(2)) is Reach.UNKNOWN
