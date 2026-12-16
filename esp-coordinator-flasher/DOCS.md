# ESP32 Coordinator Flasher

**ESP2ZigBee · by [maz](https://github.com/fuckmaz)**

Use this app on demand to identify, back up or update an ESP32-C6 connected
**directly to Home Assistant over USB**. The Flasher cannot use a TCP bridge.
Leave automatic startup off and stop the Flasher when you finish.

## Before the first operation

1. Save a private copy of the complete ESP2ZigBee data directory. Schedule a short Zigbee outage. Stop competing serial clients such as ZHA.
2. Open the Flasher's **Configuration** tab. Select the same USB device that ESP2ZigBee uses. If HA runs in a VM, pass the USB device through to the VM first.
3. Set the app ID and backup folder below. Save, start the Flasher and open **Web UI**. Confirm that the displayed port and ESP2ZigBee app ID belong to this coordinator.
4. Choose **Identify chip**. Verify the chip and reported flash size. Choose **Back up flash** and download the result from **Backups** to private storage. A raw backup and the ESP2ZigBee data directory serve different purposes. Keep both private.
5. Check the log and confirm ESP2ZigBee reconnects after each operation. If the app was already stopped, it stays stopped.

Only one operation can run at a time. When ESP2ZigBee is running the Flasher
asks it to stop and checks the stopped state before using USB. It attempts to
start the app again after using the port, even if the operation failed.

## Options

| Option | What to enter |
|---|---|
| `serial_port` | Select the local USB device. Use a stable `/dev/serial/by-id/…` path when available. |
| `stack_app` | Leave `auto` for one installation. With multiple installations, enter the full app ID, for example `fbe67a3e_zigbee2mqtt_esp32` for the store app or `local_zigbee2mqtt_esp32` for a local copy. |
| `backup_dir` | An absolute directory path with enough free space for the whole flash. The default is `/share/esp-coordinator`. Limit access to the share. Backups can contain network keys. |

## Operations

- **Identify chip** reports chip type, base MAC and flash size.
- **Back up flash** saves the entire flash, including NVS and `zb_storage`,
  to `backup_dir`. Use **Download** to save an off-host copy.
- **Flash**
  - **App only** (`0x20000`) writes `ota_0`. This assumes a matching partition table. Confirm the image and offset with the firmware supplier first.
  - **Full flash** (`0x0`) can erase NVS and `zb_storage`, including your network. It requires explicit confirmation.
  - **Back up the whole flash first** is on by default. A failed backup cancels the write.

A filename containing `factory` triggers a warning for app-only writes. A filename cannot verify the image target or partition layout.

## Permissions

The app uses the Supervisor `manager` role: the smallest role that may stop
and start another app. The web UI is reachable only through HA ingress.

## Troubleshooting and recovery

| Symptom | Next step |
|---|---|
| Cannot read Flasher settings | Reopen Configuration, check the three options, save and restart the Flasher. |
| No matching app or several apps found | Verify which app owns this USB device. Set `stack_app` to its full ID, without the URL or a display name. |
| Controls disabled or state unknown | Wait for the current operation to finish. Check the app state in HA and restore Supervisor connectivity. Proceed only when the owner is confirmed started or stopped. |
| Missing or busy serial port | Check the USB cable and VM passthrough. Close other serial clients and reselect the device. |
| Cannot list or save backups | Verify the absolute `backup_dir`, write access and free space. Reopen the Web UI after correcting the settings. |
| Could not confirm the ESP2ZigBee restart | Read the operation result separately. If it succeeded, do not repeat it. Check the HA app state and Supervisor log. If ESP2ZigBee is stopped, verify that the serial port is free and the coordinator is available before starting ESP2ZigBee manually. |

If a write fails, avoid repeated restart attempts. Check USB, power, image
compatibility and the partition map before recovery. Use only a verified
backup for the original board. Never attach backups to public issues.
