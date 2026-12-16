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
        unset ZIGBEE2MQTT_CONFIG_MQTT_USER ZIGBEE2MQTT_CONFIG_MQTT_PASSWORD
        opt() { printf '%s\n' "$options" | jq -r --arg k "$1" '.[$k] // empty'; }
        supervisor() { printf '%s\n' "$service"; }
        log() { :; }
        eval "$selection"
        printf '%s|%s|%s\n' "$ZIGBEE2MQTT_CONFIG_MQTT_SERVER" \
            "${ZIGBEE2MQTT_CONFIG_MQTT_USER:-}" "${ZIGBEE2MQTT_CONFIG_MQTT_PASSWORD:-}"
    ) || actual=reject
    if [ "$actual" != "$expected" ]; then
        echo "MQTT selection case $case_number failed" >&2
        exit 1
    fi
    case_number=$((case_number + 1))
}
case_number=1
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
check reject '{"mqtt_server":"broker.local:"}' '{}'
check reject '{"mqtt_server":"mqtt://broker.local:0"}' '{}'
check reject '{"mqtt_server":"mqtt://broker.local/another/path"}' '{}'
check reject '{"mqtt_server":"broker..local"}' '{}'
check 'mqtt://broker.local||' '{"mqtt_server":" broker.local "}' '{}'
check 'mqtts://[2001:db8::1]:8883||' '{"mqtt_server":"mqtts://[2001:db8::1]:8883/"}' '{}'
check 'mqtts://core-mosquitto:8883|app|a\b' '{}' \
    '{"data":{"host":"core-mosquitto","port":"8883","ssl":true,"username":"app","password":"a\\b"}}'
check 'mqtt://[2001:db8::1]:1883|app|test' '{}' \
    '{"data":{"host":"2001:db8::1","port":1883,"username":"app","password":"test"}}'
for edit in '.port=12.5' '.port=0' '.port=65536' '.port="18e2"' '.host="  "' \
            '.host="bad/path"' '.host="user@host"' '.username=" "' '.password=""' '.ssl="unknown"'; do
    check reject '{}' "$(printf '%s\n' "$svc" | jq ".data |= ($edit)")"
done
check reject '{}' 'broken service response'
check 'mqtts://core-mosquitto:8883|app|test' '{}' \
    '{"data":{"host":"core-mosquitto","port":8883,"ssl":"true","username":"app","password":"test"}}'
echo "$((case_number - 1)) MQTT selection checks passed"
