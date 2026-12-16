## Unreleased

- Show a separate warning if the ESP2ZigBee restart request fails. Keep the original operation result visible.
- Report unusable settings on the status page and validate backup paths before stopping ESP2ZigBee.
- Keep serial controls disabled until the app state is known. Show a separate error when the backup list cannot load.

## 0.1.2

- Use the ESP2ZigBee app name in settings, status messages and logs. The app ID stays the same.

## 0.1.1

- First public release by maz. Require a confirmed stopped state before using the serial port. Pin esptool 5.7.0 and add setup, backup and recovery instructions.

## 0.1.0

- First version: identify, full-flash backup, app/full flash with esptool 5, ESP2ZigBee stop/start bracket, ingress UI.
