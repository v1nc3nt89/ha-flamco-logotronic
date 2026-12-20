# Flamco LogoTronic for Home Assistant

Custom integration that reads a **Flamco LogoTronic** heat interface unit controller (district heating delivery set, sold by e.g. HVC as "LogoEco") over **Bluetooth Low Energy**.

> **Read-only.** This integration never writes to the controller. It only sends read requests, and only for a fixed list of known addresses. Some addresses in the controller execute commands when they are read (one of them restores factory defaults), so the list is hard-coded and every request is checked against it.

Not affiliated with Flamco or any heat supplier. Use at your own risk.

## What you get

| Entity | Unit | Address |
|---|---|---|
| Primary supply temperature | °C | 0x3100 |
| Primary return temperature | °C | 0x3101 |
| Hot water temperature (T4) | °C | 0x2100 |
| Heating supply temperature | °C | 0x3104 |
| Heating pressure | mbar (shown as bar) | 0x3106 |
| Hot water flow | L/min | 0x2101 |
| Hot water power | kW | 0x209B |
| Hot water valve / heating valve | % | 0x2202 / 0x3203 |
| Status (hot water, heating, standby, …) | | 0x0050 |
| Heating circuit state, hot water state (diagnostic) | | 0x1316 / 0x130C |
| Tapping, heating, heat demand, heating pump | on/off | |
| **Pause connection** (switch) | | |

The controller accepts only one Bluetooth connection. Turn on **Pause connection** when you want to use the Flamconnect app; turn it off again afterwards.

Hot water always has priority: the unit never supplies hot water and space heating at the same time, so *Heating* turns off while you tap.

## Requirements

- Home Assistant 2025.2 or newer with the Bluetooth integration.
- A **local** Bluetooth adapter handled by BlueZ (for example a USB dongle on Home Assistant OS). The controller needs passkey pairing on every connection; that is not possible through an ESPHome Bluetooth proxy.
- The controller in range of that adapter.

## Installation (HACS)

1. HACS → three dots → **Custom repositories** → add `https://github.com/v1nc3nt89/ha-flamco-logotronic`, type **Integration**.
2. Install **Flamco LogoTronic** and restart Home Assistant.
3. The controller is usually discovered automatically (its Bluetooth name starts with `HVC`). Otherwise: **Settings → Devices & services → Add integration → Flamco LogoTronic**.

Controllers of neighbours may be discovered too; make sure you pick your own.

## Setup

You need two values:

- **Passkey**: 6 digits, printed on the QR label of the controller.
- **ESN**: the 8-character hexadecimal device identifier the controller expects in every message. One way to find it: in a debug log of the Flamconnect app, every frame starts with `a55a`, two length bytes, and then the ESN as 4 bytes in little-endian order. For example `a55a 0f00 78563412 …` means ESN `12345678`.

Close the Flamconnect app before setting up. The test connection (connect, pair, check that the unit is commissioned) takes about 30 seconds.

The polling interval (default 10 s) can be changed under **Configure**.

## How it works

- Connects once and keeps the connection open; reconnects with pairing after a dropped connection.
- Registers a small BlueZ agent on the system D-Bus that answers the passkey request.
- Before polling it checks that the unit is commissioned; otherwise it stops.
- A read without reply is retried up to 3 times (0.5 / 1 / 2 s). The number of retries is shown in the diagnostics download.

## Not (yet) included

- Energy (kWh). Hot water energy can be estimated from flow and temperatures; space heating needs a calibrated valve model. Planned.
- Writing settings. Not planned for this integration.

## License

MIT
