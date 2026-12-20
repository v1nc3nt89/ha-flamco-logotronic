"""Constants for the Flamco LogoTronic integration."""

from __future__ import annotations

DOMAIN = "flamco_logotronic"
MANUFACTURER = "Flamco"
MODEL = "LogoTronic"

CONF_PASSKEY = "passkey"
CONF_ESN = "esn"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 10  # seconds
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 300

WRITE_CHAR_UUID = "a6b80002-ac25-4f3c-aa25-9121ab9c5d18"
NOTIFY_CHAR_UUID = "a6b80003-ac25-4f3c-aa25-9121ab9c5d18"

CONNECT_TIMEOUT = 20.0
PAIR_TIMEOUT = 15.0
WRITE_TIMEOUT = 5.0
REPLY_TIMEOUT = 2.0
READ_PAUSE = 0.025
RETRY_WAITS = (0.5, 1.0, 2.0)
