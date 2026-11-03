#!/usr/bin/with-contenv bashio
# Get MQTT credentials from the Supervisor (Mosquitto broker app),
# unless they are set manually in the app options.

if ! bashio::config.has_value 'mqtt_host'; then
    if bashio::services.available 'mqtt'; then
        export MQTT_HOST="$(bashio::services mqtt 'host')"
        export MQTT_PORT="$(bashio::services mqtt 'port')"
        export MQTT_USER="$(bashio::services mqtt 'username')"
        export MQTT_PASSWORD="$(bashio::services mqtt 'password')"
    else
        bashio::log.warning "No MQTT broker found. Install the Mosquitto broker app or set mqtt_host."
    fi
fi

cd /app
exec /opt/venv/bin/python3 -u main.py
