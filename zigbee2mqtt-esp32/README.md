# Zigbee2MQTT (ESP32 ZBOSS)

**ESP2ZigBee · by [maz](https://github.com/fuckmaz)**

Connect an ESP32-C6 running busware / tostmann esp-coordinator firmware to Home Assistant over USB or a TCP serial bridge. This build includes ZBOSS coordinator snapshot support and a frontend accessible through Home Assistant.

Before starting, choose the coordinator path and a broker. Use the HA Mosquitto app for automatic credentials, or enter an external MQTT address. Enable Watchdog for recovery after a bridge outage.

**One coordinator, one owner.** Stop ZHA or any other Zigbee2MQTT instance using this device. Firmware 1.5.0.77 has a known pairing issue. Read the [setup guide](https://github.com/fuckmaz/ESP2ZigBee-Apps/blob/main/zigbee2mqtt-esp32/DOCS.md) before pairing or migrating.
