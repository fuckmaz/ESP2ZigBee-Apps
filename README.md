<div align="center">

<img src="zigbee2mqtt-esp32/icon.png" width="96" alt="ESP2ZigBee">

# ESP2ZigBee for Home Assistant

**Community apps by [maz](https://github.com/fuckmaz) for the ESP32-C6 ZBOSS coordinator**

[![Add HA apps by maz with love <3 to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Ffuckmaz%2FESP2ZigBee-Apps)

[![License](https://img.shields.io/badge/license-MIT-36c6b0)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/fuckmaz/ESP2ZigBee-Apps)](https://github.com/fuckmaz/ESP2ZigBee-Apps/releases)
![Architectures](https://img.shields.io/badge/arch-amd64%20%7C%20aarch64-1688bd)

</div>

Run ESP2ZigBee on Home Assistant OS with an ESP32-C6 running the busware / tostmann **esp-coordinator** firmware. Connect it directly over USB or leave it on another host that exposes a TCP serial bridge. The optional flasher needs direct USB access.

| App | When to install it | Guide |
| --- | --- | --- |
| [ESP2ZigBee](https://my.home-assistant.io/redirect/supervisor_app/?app=fbe67a3e_zigbee2mqtt_esp32) | Run your Zigbee network, use the built-in frontend and save coordinator snapshots. | [Setup and recovery](zigbee2mqtt-esp32/DOCS.md) |
| [ESP32 Coordinator Flasher](https://my.home-assistant.io/redirect/supervisor_app/?app=fbe67a3e_esp_coordinator_flasher) | Identify the chip, download a full backup or update compatible firmware over USB. | [Backup and flash](esp-coordinator-flasher/DOCS.md) |

## App previews

| ESP2ZigBee onboarding | Coordinator Flasher |
| --- | --- |
| [![First-run adapter and network setup](docs/images/onboarding.png)](docs/images/onboarding.png) | [![Chip identification and backup controls](docs/images/flasher.png)](docs/images/flasher.png) |
| The first-run wizard appears when creating a network. | Example USB device and chip details from a simulated setup. |

## Install

1. On **Home Assistant OS** (amd64 or aarch64), select **Add repository** above and confirm. For manual setup, open **Settings → Apps → App store → ⋮ → Repositories**, paste the URL below and choose **Add**.

   ```text
   https://github.com/fuckmaz/ESP2ZigBee-Apps
   ```

2. Open the **HA apps by maz with love <3** section of the store. Install **ESP2ZigBee**. The first build can take several minutes. Leave the app stopped until configured.
3. Install and start the official **Mosquitto broker** app, or use an existing MQTT broker. In **Settings → Devices & services**, configure [MQTT](https://www.home-assistant.io/integrations/mqtt/) to use the same broker.
4. Open the ESP2ZigBee app's **Configuration** tab. Set `serial_port` using the table below. Leave the MQTT fields blank for HA Mosquitto. For an external broker, set `mqtt_server` and enter any credentials separately.
5. Save, enable **Start on boot** and **Watchdog**, then **Start**. Open **Web UI** and finish onboarding if prompted. Check **Log** for successful startup and verify that the frontend shows the coordinator.

| Connection | Example `serial_port` | What to check |
| --- | --- | --- |
| Direct USB | `/dev/serial/by-id/usb-Espressif_…` | Copy the actual path from **Settings → System → Hardware → All hardware**. Pass the USB device through if using a VM. |
| TCP bridge | `tcp://192.0.2.10:20108` | Replace the example address with the bridge host reachable from HA. Keep the bridge private to your trusted network. |

> [!IMPORTANT]
> Only one process may use the coordinator. Stop any other software using the coordinator, including ZHA before starting this app. If you already have a network, [migrate your data first](zigbee2mqtt-esp32/DOCS.md#migrate-an-existing-network).

> [!WARNING]
> On coordinator firmware 1.5.0.77 with stack 3.15.0.0, enabling pairing can cause timeouts or a reboot loop. Read the [firmware caveat](zigbee2mqtt-esp32/DOCS.md#firmware-caveat) before enabling permit join.

## Updates and support

Use the app's **Update** action in Home Assistant after checking its changelog and making a backup. Local installations and store installations have different IDs. Follow the [migration guide](zigbee2mqtt-esp32/DOCS.md#migrate-an-existing-network) when switching between them. The [pairing notes](docs/pairing.md) cover troubleshooting on affected ESP32-C6 firmware.

- [ESP2ZigBee changelog](zigbee2mqtt-esp32/CHANGELOG.md) · [Flasher changelog](esp-coordinator-flasher/CHANGELOG.md)
- [Report an issue](https://github.com/fuckmaz/ESP2ZigBee-Apps/issues/new/choose) with the app version, HA OS version, architecture and connection type. Remove credentials, network keys, device identifiers and private addresses from logs.
- [Contributing and testing](CONTRIBUTING.md)

## Credits

**Author and maintainer — [maz](https://github.com/fuckmaz)** · [MIT license](LICENSE) for the original app code and documentation.

Independent community project. Thanks to [the upstream Zigbee project](https://www.zigbee2mqtt.io/), [tostmann](https://github.com/tostmann) for the ESP32 build, [Espressif](https://github.com/espressif/esptool) for esptool and [Home Assistant](https://www.home-assistant.io/). Upstream software retains its own licenses.
