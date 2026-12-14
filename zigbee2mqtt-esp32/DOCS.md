# Zigbee2MQTT (ESP32 ZBOSS)

**ESP2ZigBee · by [maz](https://github.com/fuckmaz)**

Zigbee2MQTT built from `ghcr.io/tostmann/zigbee2mqtt-esp32`, for the busware /
tostmann `esp-coordinator` firmware on an ESP32-C6. Adapter is fixed to `zboss`.

## Options

| Option | |
|---|---|
| `data_path` | Z2M data directory. Default `/config/zigbee2mqtt-esp32` (HA's config folder, so it is in HA backups). |
| `serial_port` | The coordinator: a local device (`/dev/serial/by-id/usb-Espressif_…`) or a network serial bridge (`tcp://192.0.2.10:20108`). Required. |
| `mqtt_server` | Leave empty to use the Mosquitto broker app with Supervisor-issued credentials. Set (e.g. `mqtt://192.0.2.20:1883`) for an external broker. |
| `mqtt_user`, `mqtt_password` | Only with `mqtt_server`. |
| `mqtt_base_topic` | Overrides `mqtt.base_topic` from `configuration.yaml`. |

Everything else lives in `configuration.yaml` in the data directory, as usual.

## Frontend

Open it from the sidebar (ingress). To reach it directly, map a host port to
`8099/tcp` under **Network**.

## Stopping takes a while - on purpose

On stop, the zboss adapter reads the coordinator's ~40 KB NVRAM back over
serial and writes `coordinator_backup.json`. The app allows 120 s for that.
That snapshot is what lets you move to a replacement chip without re-pairing;
a stale one is rejected by paired devices on replay protection. Copy it off
the box now and then.

## Firmware caveat

On firmware 1.5.0.77 / stack 3.15.0.0, toggling permit-join can time out or
crash the coordinator into a reboot loop (Green Power commissioning
broadcast). A stuck retry survives Z2M restarts; clearing it needs an app
restart, and a crashed coordinator needs a physical power cycle.

## Network serial bridge

When the coordinator can't be plugged into the HA machine - HA in a VirtualBox
VM on macOS can't pass USB through in driverless mode - run a `socat` bridge
on the machine it is plugged into and point `serial_port` at it
(`tcp://<that machine>:<port>`).

socat with `fork` opens the serial port once per TCP client. Two Zigbee2MQTT
instances connected to the same bridge both drive the coordinator and corrupt
each other's traffic, so make sure only this app uses it. The flasher app
cannot work over a bridge: esptool needs the chip directly.

Turn on **Watchdog** on the app's Info tab. Zigbee2MQTT exits when the bridge
drops; the watchdog restarts the app, which then waits for the bridge and the
broker however long they take. While it waits, the app shows as running and its
log says what it is waiting for.

## Required MQTT connection

Install and start the HA Mosquitto broker app and leave all three broker fields
empty, or set `mqtt_server` to an IP, hostname, or MQTT URL such as
`192.0.2.20:1883` or `mqtts://broker.example.org:8883`. Enter credentials
separately. Startup stops if neither broker is configured. A configured broker
that is temporarily unreachable is retried.

## Migrate an existing network

1. Back up Home Assistant. Record the current MQTT topic, serial settings and app version. Disable Watchdog and automatic startup on the **old** instance, stop it cleanly and wait for the coordinator snapshot to finish.
2. Save an off-host copy of the complete Zigbee2MQTT data directory, including `configuration.yaml`, `coordinator_backup.json`, `database.db` and `state.json`. These files contain private network material.
3. Keep the same coordinator. Copy the directory to `/config/zigbee2mqtt-esp32` on HA, or point `data_path` at the existing directory if it is already there. Do not overwrite another network. Keep the same base topic and network settings.
4. Set the serial port and broker in the new app. Start only the new instance. Check that the frontend lists your devices and the MQTT integration sees them before retiring the old installation.
5. For rollback, stop the new app, disable its Watchdog and boot setting, and preserve the latest data. Check version compatibility before restarting the old app. Restoring stale coordinator counters may prevent devices from communicating.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| App runs but Web UI is unavailable | The startup script waits for MQTT and TCP before opening the frontend. Check the log for the missing endpoint. |
| No MQTT service | Start Mosquitto and clear all external fields, or set a valid broker address. Use separate credential fields. |
| MQTT authentication error | Verify the username and password on the broker. A reachable port alone does not confirm authentication. |
| Serial device missing or busy | Check USB passthrough, stable device path, active ZHA instances and other serial clients. |
| Devices missing in Home Assistant | Verify that MQTT uses the same broker, discovery is enabled and each Zigbee network has its own base topic. |
