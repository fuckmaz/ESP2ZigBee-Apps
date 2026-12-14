#!/bin/sh
# Run with sh, node and jq. Exercise only broker selection, without opening
# a socket or touching the coordinator.
set -eu
cd "$(dirname "$0")/.."
selection=$(sed -n '/^# MQTT:/,/^BASE_TOPIC=/p' zigbee2mqtt-esp32/run.sh)
test -n "$selection"
check() {
    expected=$1
    actual=$(
        options=$2
        service=$3
        opt() { echo "$options" | jq -r --arg k "$1" '.[$k] // empty'; }
        supervisor() { echo "$service"; }
        log() { :; }
        eval "$selection"
        echo "$ZIGBEE2MQTT_CONFIG_MQTT_SERVER|${ZIGBEE2MQTT_CONFIG_MQTT_USER:-}|${ZIGBEE2MQTT_CONFIG_MQTT_PASSWORD:-}"
    ) || actual=reject
    if [ "$actual" != "$expected" ]; then
        echo "Expected $expected, got $actual" >&2
        exit 1
    fi
}
svc='{"data":{"host":"core-mosquitto","port":1883,"username":"app","password":"test"}}'
check 'mqtt://core-mosquitto:1883|app|test' '{}' "$svc"
check 'mqtt://192.168.1.5:1883||' '{"mqtt_server":"192.168.1.5:1883"}' '{}'
check 'mqtts://example.org:8883|u|p' '{"mqtt_server":"mqtts://example.org:8883","mqtt_user":"u","mqtt_password":"p"}' "$svc"
check reject '{}' '{}'
check reject '{}' '{"data":{"host":"core-mosquitto"}}'
check reject '{"mqtt_user":"u"}' "$svc"
check reject '{"mqtt_server":"http://example.org"}' "$svc"
check reject '{"mqtt_server":"mqtt://example.org:70000"}' '{}'
check reject '{"mqtt_server":"mqtt://user:pass@example.org"}' '{}'
echo 'MQTT selection checks passed'
