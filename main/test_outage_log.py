"""Pure-logic tests: no disk, no network. Uses an in-memory emit sink."""
from outage_log import (
    OutageLogger, classify_intervals, recovery_to_failure_intervals,
    OVERFLOW_SIGNED_S, OVERFLOW_UNSIGNED_S, DAY,
)
from root_cause_monitor import Status

RED, GREEN, AMBER = Status.RED, Status.GREEN, Status.AMBER


def logger() -> OutageLogger:
    return OutageLogger(path=None)  # in-memory only


def test_fail_then_recover_edges():
    lg = logger()
    lg.observe(0.0, GREEN)          # establish baseline recovery
    lg.observe(100.0, RED)          # failure edge
    lg.observe(160.0, GREEN)        # recovery edge
    types = [r.type for r in lg.records]
    assert types == ["fail", "recover"]
    assert lg.records[0].interval_since_recovery_s == 100.0


def test_no_double_fire_while_state_holds():
    lg = logger()
    lg.observe(0.0, GREEN)
    lg.observe(10.0, RED)
    lg.observe(20.0, RED)           # still red — no new record
    lg.observe(30.0, RED)
    assert [r.type for r in lg.records] == ["fail"]


def test_amber_does_not_move_edge_machine():
    lg = logger()
    lg.observe(0.0, GREEN)
    lg.observe(10.0, AMBER)         # symptom of something else, ignore
    lg.observe(20.0, GREEN)
    assert [r.type for r in lg.records] == []  # no Deco-specific failure


def test_interval_measured_from_recovery_not_first_seen():
    lg = logger()
    lg.observe(0.0, GREEN)
    lg.observe(50.0, RED)
    lg.observe(70.0, GREEN)         # recovery at t=70
    lg.observe(200.0, RED)          # next failure: interval should be 130
    intervals = recovery_to_failure_intervals(lg.records)
    assert intervals == [50.0, 130.0]


def test_uptime_drop_emits_reboot_marker():
    lg = logger()
    lg.observe(0.0, GREEN, uptime_s=2_140_000.0)
    lg.observe(1.0, GREEN, uptime_s=30.0)   # counter reset ⇒ reboot
    reboots = [r for r in lg.records if r.type == "reboot"]
    assert len(reboots) == 1
    assert reboots[0].uptime_s == 2_140_000.0  # pre-drop = uptime at death


def test_classify_overflow_signed():
    xs = [OVERFLOW_SIGNED_S + d for d in (-120, 60, -30, 90)]  # ±minutes
    v = classify_intervals(xs)
    assert v.label == "signed_ms_overflow"
    assert abs(v.mean_days - 24.855) < 0.05


def test_classify_overflow_unsigned():
    v = classify_intervals([OVERFLOW_UNSIGNED_S] * 4)
    assert v.label == "unsigned_ms_overflow"


def test_classify_leak_like_variable():
    xs = [18 * DAY, 25 * DAY, 21 * DAY, 30 * DAY]  # traffic-dependent spread
    v = classify_intervals(xs)
    assert v.label == "variable_leak_like"


def test_classify_needs_data():
    assert classify_intervals([OVERFLOW_SIGNED_S, OVERFLOW_SIGNED_S]).label \
        == "insufficient_data"
