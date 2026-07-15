# First message to paste into Claude Code

Read CLAUDE.md before doing anything. Then:

1. Confirm the repo layout matches CLAUDE.md (sensor/ and main/, with
   dsl_link.py intentionally duplicated in both).
2. Run `pytest` and confirm all tests pass. Do not "fix" the duplicated
   test filename — importlib mode in pyproject.toml handles it.
3. Do NOT refactor dsl_link.py into a shared module, and do NOT add any
   network reporting path between the sensor and the main Pi. The device
   split and the one-way UART are security boundaries, not accidents.

Once green, the next feature is the ST7789 display layer behind
monitor.render(). Ask me before starting it.
