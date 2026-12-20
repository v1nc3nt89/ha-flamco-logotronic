"""Constants for the Flamco LogoTronic integration."""

from __future__ import annotations

DOMAIN = "flamco_logotronic"
MANUFACTURER = "Flamco"
MODEL = "LogoTronic"

CONF_PASSKEY = "passkey"
CONF_ESN = "esn"
CONF_FAST_INTERVAL = "fast_interval"
CONF_COLD_WATER_SENSOR = "cold_water_sensor"

DEFAULT_FAST_INTERVAL = 1  # seconds between rounds; the mode register is read every round
MIN_FAST_INTERVAL = 1
MAX_FAST_INTERVAL = 10
DEFAULT_COLD_WATER_TEMP = 10.0  # °C, used for the calculated hot water power
MIN_COLD_WATER_TEMP = 0.0
MAX_COLD_WATER_TEMP = 25.0

# Calculated hot water power: an integration gap longer than this is not bridged.
MAX_INTEGRATION_GAP = 10.0  # seconds
# Consecutive failed rounds before entities become unavailable.
MAX_FAILED_ROUNDS = 3

WRITE_CHAR_UUID = "a6b80002-ac25-4f3c-aa25-9121ab9c5d18"
NOTIFY_CHAR_UUID = "a6b80003-ac25-4f3c-aa25-9121ab9c5d18"

CONNECT_TIMEOUT = 20.0
PAIR_TIMEOUT = 15.0
WRITE_TIMEOUT = 5.0
REPLY_TIMEOUT = 2.0
READ_PAUSE = 0.025
RETRY_WAITS = (0.5, 1.0, 2.0)
