# net-root

Raspberry Pi network monitor that tells you the **root cause** of an outage —
Deco WiFi, the Firewalla/VPN link, or the DSL/ISP line — rather than just "the
internet is down." It also logs Deco failures precisely enough to distinguish a
firmware counter-overflow from a memory leak.

## Why it's not just "ping 8.8.8.8"

The network is a chain, so a single internet ping can't tell you which link
broke:

```
Pi → Deco WiFi (AP mode) → Firewalla (NordVPN client, kill switch on) → DSL modem → ISP
```

Each panel is isolated by choosing a probe target just past that link, and the
diagnosis walks the chain from most-upstream fault down, so exactly one panel is
flagged as the RED root cause and downstream symptoms show AMBER.

## The isolation problem, and the sensor

The Firewalla's VPN kill switch hides the DSL line from the main Pi's egress
path — when the tunnel drops, a real DSL outage and a kill-switch block look
identical. The fix is a vantage point *upstream* of the Firewalla: a Pi Zero on
the DSL modem's WiFi.

But a single box bridging the DSL WiFi and the secure LAN would be a router
around the firewall. So the sensor is **physically isolated**: it connects only
to the DSL WiFi and reports over a **one-way UART data diode** — one wire, TX→RX,
no return path. Compromising the sensor gains an attacker nothing but the DSL
network they were already on.

## Layout

```
net-root/
  sensor/   → deploy to the Pi Zero 2 W (DSL-side, untrusted network)
    dsl_sensor.py      entrypoint: pings ISP, pushes status frames over UART
    dsl_link.py        frame codec (duplicated in main/ on purpose)
    test_dsl_link.py
  main/     → deploy to the main Pi (secure LAN, single-homed)
    monitor.py         entrypoint: poll loop → diagnose → log → render
    root_cause_monitor.py   probes + pure diagnose()
    dsl_receiver.py    reads the one-way UART, feeds DSL status with staleness
    outage_log.py      append-only failure log + overflow-vs-leak classifier
    uptime_source.py   optional Deco-uptime cross-check (pluggable)
    analyze_outages.py CLI: print intervals + verdict
    dsl_link.py        (identical copy)
    test_*.py
  deploy/   systemd units
```

`dsl_link.py` is duplicated so each directory is self-contained and nothing
crosses the device boundary. Keep the copies identical.

## Hardware wiring (the data diode)

| Pi Zero (sensor) | → | Main Pi |
|---|---|---|
| pin 8  (GPIO14 / TXD) | → | pin 10 (GPIO15 / RXD) |
| pin 6  (GND)          | → | pin 6  (GND) |

Leave the Zero's RXD (pin 10) and the main Pi's TXD (pin 8) **unwired** — that
omission is the diode. Both are 3.3 V, no level shifting. Use separate power
supplies; only the signal ground is shared.

## Serial setup (both Pis)

1. In `/boot/firmware/config.txt` add `enable_uart=1` and `dtoverlay=disable-bt`
   (frees the reliable PL011 as `/dev/ttyAMA0`).
2. `raspi-config` → Interface → Serial: login shell **No**, hardware **Yes**.
3. Add the run user to the serial group: `sudo usermod -aG dialout $USER`, reboot.

## Install

```
# sensor (Pi Zero)
cd sensor && pip install -r requirements.txt --break-system-packages

# main Pi
cd main && pip install -r requirements.txt --break-system-packages
```

Edit the config block at the top of `main/root_cause_monitor.py`
(`FIREWALLA_GW` is whatever `ip route | grep default` shows) and the targets in
`sensor/dsl_sensor.py`.

## Run

```
cd main   && python3 monitor.py       # or enable deploy/net-root-monitor.service
cd sensor && python3 dsl_sensor.py     # or enable deploy/net-root-sensor.service
```

## Test

```
pytest        # from repo root; covers diagnosis, codec, and outage logging
```

## The Deco experiment: overflow or leak?

The Deco X55 fails about every 25 days. That is suspiciously close to
**2³¹ ms = 24.855 days**, the classic signed 32-bit millisecond uptime-counter
overflow — which fires at a fixed *uptime*, independent of load. A memory leak
instead crashes when RAM runs out, so its interval tracks traffic and drifts.

The monitor logs each Deco failure with the interval since the previous
recovery (which equals the uptime at death, because the counter resets on
reboot). After a few cycles:

```
cd main && python3 analyze_outages.py
```

- `signed_ms_overflow`, mean ≈ 24.86 d, low spread → **not a leak.** Fix is a
  firmware update, or preempt it with a scheduled reboot under ~24 days.
- `variable_leak_like`, wide spread → consistent with a leak; correlate against
  traffic.

Faster path: enable a Deco-uptime source (`uptime_source.py`) and the very
first crash reveals the uptime-at-death — you only need repeats to prove it's
*consistent*. Either way, set a ~20-day scheduled reboot now as insurance; it
prevents the outage regardless of the cause.

## Roadmap

- ST7789 SPI TFT display: three colored bands driven off `diagnose()`
  (`monitor.render()` is the seam; currently console output).
