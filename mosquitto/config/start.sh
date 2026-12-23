#!/bin/sh
set -e

: "${MQTT_PASSWORD:?Вкажіть MQTT_PASSWORD у soil_quality_monitoring/.env}"
: "${MQTT_DEVICE_PASSWORD:?Вкажіть MQTT_DEVICE_PASSWORD у soil_quality_monitoring/.env}"

rm -f /mosquitto/data/passwd
touch /mosquitto/data/passwd
chmod 600 /mosquitto/data/passwd
mosquitto_passwd -b /mosquitto/data/passwd smartfarm-server "$MQTT_PASSWORD"
mosquitto_passwd -b /mosquitto/data/passwd smartfarm-device "$MQTT_DEVICE_PASSWORD"
cp /mosquitto/config/acl /mosquitto/data/acl
chmod 600 /mosquitto/data/acl
chown mosquitto:mosquitto /mosquitto/data/passwd /mosquitto/data/acl

exec mosquitto -c /mosquitto/config/mosquitto.conf
