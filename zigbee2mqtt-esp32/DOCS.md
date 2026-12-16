# ESP2ZigBee

**By [maz](https://github.com/fuckmaz)**

ESP2ZigBee uses `ghcr.io/tostmann/zigbee2mqtt-esp32` for the busware /
tostmann `esp-coordinator` firmware on an ESP32-C6. Adapter is fixed to `zboss`.

## First start

1. **Keep the app stopped while you configure it.** If the coordinator already has a network, [migrate its data](#migrate-an-existing-network) before first start. Stop ZHA and any other Zigbee2MQTT instance that uses the same coordinator.
2. **Choose one connection.** For USB, copy the stable device path from **Settings → System → Hardware → All hardware**. For TCP, start the bridge on its host and use that host's LAN address and port in `serial_port`.
3. **Choose one broker** from the table below. Point Home Assistant's MQTT integration at the same broker. Keep the existing base topic when migrating.
4. Save the settings, enable **Start on boot** and **Watchdog**, then select **Start**. Open **Log** and check for the expected broker and coordinator. For a new network, open **Web UI** and finish onboarding.
5. Check that the frontend shows the coordinator and that existing devices appear. If a migrated network unexpectedly asks you to create a network, stop and check `data_path` before proceeding. Read the [firmware caveat](#firmware-caveat) before pairing.

## Required MQTT connection

| Broker | What to set in Configuration |
| --- | --- |
| HA Mosquitto app | Start Mosquitto. Clear `mqtt_server`, `mqtt_user` and `mqtt_password` so Supervisor can supply the connection details. |
| External broker | Enter a hostname, IP or MQTT URL in `mqtt_server`. Put credentials in `mqtt_user` and `mqtt_password` if required. |

Examples include `192.0.2.20:1883`, `mqtts://broker.example.org:8883` and
`mqtt://[2001:db8::1]:1883`. Replace the example host. Omit the colon if
you omit the port. The default ports are 1883 for MQTT and 8883 for MQTTS.
Keep usernames, passwords, paths and query strings out of the address.

## Options

| Option | Purpose |
|---|---|
| `data_path` | ESP2ZigBee data directory. Default `/config/zigbee2mqtt-esp32` (HA's config folder, so it is in HA backups). |
| `serial_port` | The coordinator: a local device (`/dev/serial/by-id/usb-Espressif_…`) or a network serial bridge (`tcp://192.0.2.10:20108`). Required. |
| `mqtt_server` | Leave empty to use the Mosquitto broker app with Supervisor-issued credentials. Set (e.g. `mqtt://192.0.2.20:1883`) for an external broker. |
| `mqtt_user`, `mqtt_password` | Only with `mqtt_server`. |
| `mqtt_base_topic` | Overrides `mqtt.base_topic` from `configuration.yaml`. |

Everything else lives in `configuration.yaml` in the data directory, as usual.

## Frontend

Open it from the sidebar (ingress). To reach it directly, map a host port to
`8099/tcp` under **Network**.

## Stop cleanly and save a snapshot

On stop, the zboss adapter reads the coordinator's ~40 KB NVRAM back over
serial and writes `coordinator_backup.json`. The app allows 120 s for that.
That snapshot is what lets you move to a replacement chip without re-pairing;
stale counters can prevent devices from communicating. Wait for shutdown
to finish before copying the data directory to private off-host storage.

## Firmware caveat

On firmware 1.5.0.77 / stack 3.15.0.0, toggling permit-join can time out or
crash the coordinator into a reboot loop (Green Power commissioning
broadcast). A stuck retry survives ESP2ZigBee restarts; clearing it needs an app
restart, and a crashed coordinator needs a physical power cycle.

## Network serial bridge

If the coordinator is connected to another computer, run the serial bridge
there. Use the bridge computer's LAN address and listening port, for example
`tcp://192.0.2.10:20108`. For IPv6, put the address in brackets as in
`tcp://[2001:db8::1]:20108`. The bridge URL needs an explicit port.

Keep the bridge on a trusted LAN. A second client on a shared serial port
can interrupt coordinator traffic. Use only one Zigbee2MQTT instance per
coordinator. The optional Flasher app requires direct USB access to HA.

Turn on **Watchdog** on the app's Info tab. ESP2ZigBee exits when the bridge
drops; the watchdog restarts the app, which then waits for the bridge and the
broker however long they take. While it waits, the app shows as running and its
log says what it is waiting for.

## Migrate an existing network

1. Back up Home Assistant. Record the current MQTT topic, serial settings and app version. Disable Watchdog and automatic startup on the **old** instance, stop it cleanly and wait for the coordinator snapshot to finish.
2. Save an off-host copy of the complete ESP2ZigBee data directory, including `configuration.yaml`, `coordinator_backup.json`, `database.db` and `state.json`. These files contain private network material.
3. Keep the same coordinator. Copy the directory to `/config/zigbee2mqtt-esp32` on HA, or point `data_path` at the existing directory if it is already there. Do not overwrite another network. Keep the same base topic and network settings.
4. Set the serial port and broker in the new app. Start only the new instance. Check that the frontend lists your devices and the MQTT integration sees them before retiring the old installation.
5. For rollback, stop the new app, disable its Watchdog and boot setting, and preserve the latest data. Check version compatibility before restarting the old app. Restoring stale coordinator counters may prevent devices from communicating.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| App runs but Web UI is unavailable | The startup script waits for MQTT and TCP before opening the frontend. Check the log for the missing endpoint. |
| `Invalid mqtt_server` | Correct the host and port in Configuration. Remove any embedded login, path or trailing colon. Save and start the app again. |
| `Incomplete MQTT service` or `no MQTT broker` | Check Mosquitto is running and clear all three external fields, or configure an external broker. Retry after fixing the service. |
| `waiting for the MQTT broker` | The address passed validation. Check the broker, DNS, port and network reachability from HA. The app retries automatically. |
| `Invalid serial_port` | Enter the local USB device path or a TCP bridge address with an explicit port (1–65535). Remove credentials and paths from bridge URLs. Save and restart the app. |
| `waiting for the serial bridge` | Confirm the bridge host is awake, the USB board is attached and the bridge is listening on the configured LAN port. The app retries automatically. |
| MQTT authentication error | Verify the username and password on the broker. A reachable port alone does not confirm authentication. |
| Serial device missing or busy | Check USB passthrough, stable device path, active ZHA instances and other serial clients. |
| Devices missing in Home Assistant | Verify that MQTT uses the same broker, discovery is enabled and each Zigbee network has its own base topic. |
