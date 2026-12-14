# Pairing on ESP32-C6 firmware 1.5.0.77

**ESP2ZigBee · maz**

On an ESP32-C6 running coordinator firmware 1.5.0.77 and ZBOSS 3.15.0.0, changing permit join has caused a 30-second timeout or a coordinator reboot loop. An online bridge alone does not confirm that commissioning works.

## What to do

- On a working network, avoid toggling permit join to test availability. Use the Zigbee2MQTT health check instead.
- If pairing stalls, avoid repeated requests. Save the relevant log lines and stop the app cleanly. Leave time for the coordinator snapshot. If the coordinator is rebooting continuously, disconnect its power, reconnect it and wait for the serial port to return before restarting the app.
- Check that the existing network and paired devices reappear. Keep the original data directory and coordinator backup. Resetting the network is unnecessary for this check.

## Investigation

The 2.14.4 image includes zigbee-herdsman 11.3.0. Its [controller](https://github.com/Koenkk/zigbee-herdsman/blob/v11.3.0/src/controller/controller.ts) calls the adapter's permit-join method before Green Power commissioning when opening pairing, and reverses the order when closing. A timeout can therefore leave the displayed state uncertain. [Green Power commissioning](https://github.com/Koenkk/zigbee-herdsman/blob/v11.3.0/src/controller/greenPower.ts) broadcasts on endpoint 242 for network-wide pairing. The observed failure involved an APSDE_DATA_REQ with profile 0xA1E0 and cluster 0x0021.

Later firmware changes address [rejected send buffers](https://github.com/tostmann/esp-coordinator/commit/718b25a8), [transmission confirmation matching](https://github.com/tostmann/esp-coordinator/commit/e6ad606a) and [failure reporting](https://github.com/tostmann/esp-coordinator/commit/85ea8d53). Whether these changes resolve this specific crash remains unverified.

## How to verify a candidate fix

Use a spare coordinator and an isolated test network with its own MQTT base topic. Record the board, firmware, stack and adapter versions. Test opening, automatic expiry and explicit closure separately. Confirm each operation in the logs and check that ordinary device reports continue. Stop on any reboot or timeout. Remove keys, addresses and identifiers before sharing logs.
