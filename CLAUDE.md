# net-root — guide for Claude Code

Raspberry Pi network root-cause monitor. A **main Pi** watches three failure
domains (Deco WiFi, Firewalla+VPN, DSL/ISP) and reports which is the *root
cause* of an outage. An **isolated Pi Zero** sensor watches the ISP link and
reports its status to the main Pi over a one-way UART link.

## Hard invariants — do not violate these

1. **The device split is load-bearing.** `sensor/` deploys to the Pi Zero;
   `main/` deploys to the main Pi. Never merge the two.

2. **`dsl_link.py` is duplicated in `sensor/` and `main/` on purpose.** Do NOT
   refactor it into a shared package or symlink — that would create a code
   dependency crossing the security boundary between an untrusted network and
   the secure zone. Keep the two copies byte-identical; if you change the frame
   grammar, edit *both*.

3. **The sensor→main link is a physical one-way UART (data diode).** Never add a
   socket/MQTT/HTTP reporting path from the sensor, and never make the sensor
   read from the main Pi. The sensor only writes; the receiver only reads.

4. **`parse_frame()` treats input as hostile.** The sensor sits on a network we
   don't control and is the only thing that can reach the secure side. Keep the
   parser strict, length-bounded, and non-raising. No `eval`/`exec`/`.format`
   on frame contents.

5. **Keep the purity seams.** `diagnose()` and `classify_intervals()` are pure
   functions — no I/O — so they stay unit-testable. Probes and sources take
   injected dependencies (`CommandRunner`, `UptimeSource`); don't hard-wire
   subprocess or network calls into them.

6. **Only a RED Deco panel is a Deco failure.** AMBER means the Deco is
   collateral damage from an upstream (DSL/Firewalla) outage and must NOT be
   logged as a Deco failure — it would corrupt the overflow-vs-leak stats.
   Preserve this in `outage_log.observe()`.

7. **The outage log is append-only JSONL.** Don't switch to rewrite-in-place;
   crash-safety (surviving a monitor reboot mid-outage) depends on append-only.

## Style

Python 3.11+, full type hints, TDD/SOLID. Tests live beside the code. Add or
update a test with every behavior change. Run `pytest` from the repo root
(importlib mode is set in `pyproject.toml`, so the duplicated test filename
across `sensor/` and `main/` is fine).

## What runs where

- `sensor/` → Pi Zero 2 W, connected ONLY to the DSL modem WiFi:
  `dsl_sensor.py` (entrypoint), `dsl_link.py`.
- `main/` → main Pi, single-homed on the secure LAN (eth0 + Deco):
  `monitor.py` (entrypoint), `root_cause_monitor.py`, `dsl_receiver.py`,
  `outage_log.py`, `uptime_source.py`, `analyze_outages.py`, `dsl_link.py`.

## Commands

- Test: `pytest`
- Run monitor (main Pi): `cd main && python3 monitor.py`
- Run sensor (Pi Zero): `cd sensor && python3 dsl_sensor.py`
- Analyze the failure period: `cd main && python3 analyze_outages.py`

## Known TODO

- Display layer: `monitor.render()` currently prints to console. The intended
  target is an ST7789 SPI TFT split into three colored bands driven off
  `diagnose()`. Not yet implemented.
