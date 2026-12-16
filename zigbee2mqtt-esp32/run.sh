#!/bin/sh
# Maps the app's options onto ESP2ZigBee's ZIGBEE2MQTT_CONFIG_* overrides,
# then execs ESP2ZigBee so it receives SIGTERM directly from tini. That matters: the
# coordinator NVRAM snapshot is only written on a clean shutdown.
set -eu

OPTS=/data/options.json
log() { echo "[app] $*"; }
opt() { jq -r --arg k "$1" '.[$k] // empty' "$OPTS"; }
supervisor() {
    curl -fsS --max-time 10 -H "Authorization: Bearer ${SUPERVISOR_TOKEN}" "http://supervisor$1"
}

# Blocks until something accepts connections at $2. ESP2ZigBee exits when its
# bridge or broker is missing, and the Supervisor's watchdog gives up after a few
# failed restarts, so an outage of more than a few minutes used to end in a
# stopped app. Waiting here keeps the app up until the other side is back.
wait_for() {
    next=0; waited=""
    while :; do
        rc=0
        node -e '
            let u; try { u = new URL(process.argv[1]); } catch { process.exit(2); }
            const port = +u.port || { "mqtt:": 1883, "mqtts:": 8883 }[u.protocol];
            if (!u.hostname || !port) process.exit(2);
            const s = require("net").connect({ host: u.hostname.replace(/^\[|\]$/g, ""), port });
            s.setTimeout(3000);
            s.on("connect", () => { s.destroy(); process.exit(0); });
            s.on("error", () => process.exit(1));
            s.on("timeout", () => process.exit(1));
        ' "$2" || rc=$?
        case $rc in
            0) break ;;
            2) log "$1: $2 is not a valid address"; exit 1 ;;
        esac
        waited=1
        now=$(date +%s)
        if [ "$now" -ge "$next" ]; then
            log "waiting for the $1 at $2"
            next=$((now + 60))
        fi
        sleep 2
    done
    if [ -n "$waited" ]; then log "$1 is back"; fi
}

DATA_PATH=$(opt data_path)
[ -n "$DATA_PATH" ] || { log "data_path is not set"; exit 1; }
mkdir -p "$DATA_PATH"
export ZIGBEE2MQTT_DATA="$DATA_PATH"
log "data directory: $DATA_PATH"

# Check endpoints before wait_for. A malformed address cannot recover
# by retrying, and must never be copied into the connection log.
endpoint_url() {
    node -e '
        const kind = process.argv[1];
        const raw = process.argv[2].trim();
        try {
            const address = raw.includes("://") ? raw : "mqtt://" + raw;
            if (!/^(?:mqtts?|tcp):\/\/(?:[\w.-]+|\[[0-9a-f:.]+\])(?::\d+)?\/?$/i.test(address)) process.exit(1);
            const url = new URL(address);
            if (kind === "tcp" && (url.protocol !== "tcp:" || !url.port)) process.exit(1);
            if (kind === "mqtt" && url.protocol === "tcp:") process.exit(1);
            if (url.port === "0" || url.hostname.startsWith(".") || url.hostname.includes("..")) process.exit(1);
            console.log(url.protocol + "//" + url.host);
        } catch { process.exit(1); }
    ' -- "$1" "$2"
}

SERIAL_PORT=$(opt serial_port)
[ -n "$SERIAL_PORT" ] || { log "serial_port is not set - set it in the app's Configuration tab"; exit 1; }
case "$SERIAL_PORT" in
    tcp://*)
        SERIAL_PORT=$(endpoint_url tcp "$SERIAL_PORT") || {
            log "Invalid serial_port. Use tcp://host:port with a port from 1 to 65535."
            exit 1
        }
        # A network bridge (socat) forks one serial connection per client.
        # Never let a second ESP2ZigBee talk to the same bridge.
        log "coordinator is behind a network serial bridge - no other application may use it" ;;
    *://*)
        log "Invalid serial_port. Select a local USB device or use tcp://host:port."
        exit 1 ;;
    *)
        [ -e "$SERIAL_PORT" ] || { log "serial port $SERIAL_PORT does not exist - is the coordinator plugged in?"; exit 1; } ;;
esac
export ZIGBEE2MQTT_CONFIG_SERIAL_PORT="$SERIAL_PORT"
export ZIGBEE2MQTT_CONFIG_SERIAL_ADAPTER=zboss
log "coordinator: $SERIAL_PORT (zboss)"

# MQTT: explicit options win; otherwise the broker HA's Supervisor hands out
# (the Mosquitto app), credentials included.
MQTT_SERVER=$(opt mqtt_server)
if [ -n "$MQTT_SERVER" ]; then
    MQTT_SERVER=$(endpoint_url mqtt "$MQTT_SERVER") || {
        log "Invalid mqtt_server. Use host[:port] or mqtt[s]://host[:port]. Set credentials separately."
        exit 1
    }
    export ZIGBEE2MQTT_CONFIG_MQTT_SERVER="$MQTT_SERVER"
    MQTT_USER=$(opt mqtt_user); MQTT_PASSWORD=$(opt mqtt_password)
    [ -z "$MQTT_USER" ] || export ZIGBEE2MQTT_CONFIG_MQTT_USER="$MQTT_USER"
    [ -z "$MQTT_PASSWORD" ] || export ZIGBEE2MQTT_CONFIG_MQTT_PASSWORD="$MQTT_PASSWORD"
    log "MQTT: $MQTT_SERVER (from options)"
elif [ -n "$(opt mqtt_user)$(opt mqtt_password)" ]; then
    log "Set mqtt_server for external credentials or clear both credentials to use the Mosquitto app"
    exit 1
elif SVC=$(supervisor /services/mqtt 2>/dev/null) && [ -n "$SVC" ]; then
    # Keep the service JSON intact, including escaped characters in passwords.
    service_field() { printf '%s\n' "$SVC" | jq -er "$1" 2>/dev/null; }
    ADDRESS=$(service_field '
        .data |
        select([.host,.username,.password] | all(type == "string" and test("\\S"))) |
        select(.port | tostring | test("^[0-9]+$")) |
        select(.ssl == null or (.ssl | tostring) == "true" or (.ssl | tostring) == "false") |
        (if (.ssl | tostring) == "true" then "mqtts" else "mqtt" end) as $scheme |
        (.host | if contains(":") and (startswith("[") | not) then "[\(.)]" else . end) as $host |
        "\($scheme)://\($host):\(.port)"
    ') && MQTT_SERVER=$(endpoint_url mqtt "$ADDRESS") || {
        log "Incomplete MQTT service. Start the Mosquitto broker app or configure mqtt_server."
        exit 1
    }
    export ZIGBEE2MQTT_CONFIG_MQTT_SERVER="$MQTT_SERVER"
    export ZIGBEE2MQTT_CONFIG_MQTT_USER="$(service_field '.data.username')"
    export ZIGBEE2MQTT_CONFIG_MQTT_PASSWORD="$(service_field '.data.password')"
    log "MQTT: $MQTT_SERVER (from the Supervisor)"
else
    log "no MQTT broker: install the Mosquitto broker app, or set mqtt_server"
    exit 1
fi

BASE_TOPIC=$(opt mqtt_base_topic)
[ -z "$BASE_TOPIC" ] || export ZIGBEE2MQTT_CONFIG_MQTT_BASE_TOPIC="$BASE_TOPIC"

TZ_FROM_HA=$(supervisor /info 2>/dev/null | jq -r '.data.timezone // empty' || true)
[ -z "$TZ_FROM_HA" ] || export TZ="$TZ_FROM_HA"

# The frontend lives behind ingress on 8099; onboarding (first start without
# a configuration.yaml) has to listen there too or it is unreachable.
export ZIGBEE2MQTT_CONFIG_FRONTEND_ENABLED=true
export ZIGBEE2MQTT_CONFIG_FRONTEND_PORT=8099
export ZIGBEE2MQTT_CONFIG_HOMEASSISTANT_ENABLED=true
export Z2M_ONBOARD_URL=http://0.0.0.0:8099

# A stop during the wait has nothing to save. Without the trap the shell would
# ignore SIGTERM and sit out the whole stop timeout.
trap 'log "stopped while waiting"; exit 0' TERM INT
case "$ZIGBEE2MQTT_CONFIG_MQTT_SERVER" in
    mqtt://*|mqtts://*) wait_for "MQTT broker" "$ZIGBEE2MQTT_CONFIG_MQTT_SERVER" ;;
esac
case "$SERIAL_PORT" in
    tcp://*)
        wait_for "serial bridge" "$SERIAL_PORT"
        # The check itself opened the coordinator through the bridge; let the
        # bridge close it again before ESP2ZigBee connects.
        sleep 1 ;;
esac
trap - TERM INT

log "starting ESP2ZigBee $(node -p 'require("/app/package.json").version')"
cd /app
exec node index.js
