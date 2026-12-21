"""Симулятор ферми: сенсори надсилають виміри, актуатори виконують команди.

Кожні 15 секунд симулятор:
  1. бере з сайту список сенсорів і актуаторів разом із їхніми секторами;
  2. завершує роботу актуаторів, у яких минув час;
  3. змінює стан ґрунту біля кожного сенсора: висихання, дощ, полив, добрива;
  4. надсилає виміри сенсорів і heartbeat актуаторів.

Полив підвищує вологість, а добрива вміст азоту, лише в секторі самого актуатора.

Для демонстрації збоїв у .env можна вказати серійні номери через кому:
  BROKEN_ACTUATORS — відповідають на команди, але ґрунт не змінюють (наприклад, забився шланг);
  SILENT_ACTUATORS — нічого не отримують і не відповідають (втрачено зв'язок).
"""
import json
import os
import random
import sys
import time
import uuid

import paho.mqtt.client as mqtt
import requests
from dotenv import load_dotenv

load_dotenv()

WEB_BASE_URL = os.getenv('WEB_BASE_URL', 'http://127.0.0.1:8000')
HEADERS = {
    'X-API-Key': os.getenv('IOT_API_KEY'),
    'Content-Type': 'application/json',
}

MQTT_HOST = os.getenv('MQTT_HOST', '127.0.0.1')
MQTT_PORT = int(os.getenv('MQTT_PORT', '1883'))
MQTT_TOPIC_PREFIX = os.getenv('MQTT_TOPIC_PREFIX', 'farm/sensors')
MQTT_ACTUATOR_PREFIX = os.getenv('MQTT_ACTUATOR_PREFIX', 'farm/actuators')
MQTT_QOS = int(os.getenv('MQTT_QOS', '1'))
MQTT_CLIENT_ID = f"{os.getenv('MQTT_CLIENT_ID_PREFIX', 'smartfarm')}-simulator-{uuid.uuid4().hex[:8]}"

PUBLISH_INTERVAL_SECONDS = 15
RAIN_PROBABILITY = 0.02


def serials_from_env(name):
    return {serial.strip() for serial in os.getenv(name, '').split(',') if serial.strip()}


BROKEN_ACTUATORS = serials_from_env('BROKEN_ACTUATORS')
SILENT_ACTUATORS = serials_from_env('SILENT_ACTUATORS')

DEFAULT_VALUES = {'TEMP': 20.0, 'HUM': 50.0, 'PH': 7.0, 'NIT': 45.0}
LIMITS = {'TEMP': (-20.0, 40.0), 'HUM': (0.0, 100.0), 'PH': (0.0, 14.0), 'NIT': (0.0, 100.0)}

AFFECTED_SENSOR = {'IRRIGATION': 'HUM', 'FERTILIZING': 'NIT'}

sensors = []
actuators = []
soil = {}
running = {}

def fetch(path, key):
    response = requests.get(f'{WEB_BASE_URL}{path}', headers=HEADERS, timeout=5)
    if response.status_code == 404:
        return []
    response.raise_for_status()
    return response.json()[key]


def load_devices():
    global sensors, actuators
    sensors = fetch('/api/sensors', 'sensors')
    actuators = fetch('/api/actuators', 'actuators')

    serials = {sensor['serial_number'] for sensor in sensors}
    for sensor in sensors:
        if sensor['serial_number'] not in soil:
            last_value = sensor['last_value']
            soil[sensor['serial_number']] = last_value if last_value is not None else DEFAULT_VALUES[sensor['type']]
    for serial in list(soil):
        if serial not in serials:
            soil.pop(serial)


def is_affected_by_actuator(sensor):
    for actuator in actuators:
        serial = actuator['serial_number']
        if (actuator['sector'] == sensor['sector']
                and AFFECTED_SENSOR[actuator['type']] == sensor['type']
                and serial in running
                and serial not in BROKEN_ACTUATORS):
            return True
    return False


def update_soil():
    weather = random.uniform(-1.0, 1.0)
    rain = random.random() < RAIN_PROBABILITY
    if rain:
        print("[weather] Пішов дощ")

    for sensor in sensors:
        serial, kind = sensor['serial_number'], sensor['type']
        value = soil[serial]

        if kind == 'TEMP':
            value += weather + random.uniform(-0.3, 0.3)
        elif kind == 'HUM':
            value -= random.uniform(0.3, 1.5)
            if rain:
                value += random.uniform(25.0, 35.0)
            if is_affected_by_actuator(sensor):
                value += random.uniform(3.0, 4.0)
        elif kind == 'PH':
            value += random.uniform(-0.2, 0.2)
        elif kind == 'NIT':
            value -= random.uniform(-1.5, 2.0)
            if is_affected_by_actuator(sensor):
                value += random.uniform(3.0, 4.0)

        low, high = LIMITS[kind]
        soil[serial] = max(low, min(high, value))


def publish_measurements(client):
    for sensor in sensors:
        topic = f"{MQTT_TOPIC_PREFIX}/{sensor['serial_number']}/measurement"
        payload = json.dumps({'value': round(soil[sensor['serial_number']], 2)})
        info = client.publish(topic, payload, qos=MQTT_QOS)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            print(f"[publish error] {topic}: rc={info.rc}", file=sys.stderr)


def send_status(client, serial, state, command_id=None):
    payload = {'state': state}
    if command_id is not None:
        payload['command_id'] = command_id
    client.publish(f"{MQTT_ACTUATOR_PREFIX}/{serial}/status", json.dumps(payload), qos=MQTT_QOS)


def send_heartbeats(client):
    for actuator in actuators:
        if actuator['serial_number'] not in SILENT_ACTUATORS:
            send_status(client, actuator['serial_number'], 'heartbeat')


def finish_expired_commands(client):
    for serial, work in list(running.items()):
        if time.time() >= work['until'] and running.pop(serial, None):
            print(f"[actuator] {serial}: минув час, вимикаюсь")
            send_status(client, serial, 'finished', work['command_id'])


def on_command(client, userdata, msg):
    serial = msg.topic.split('/')[-2]
    if serial in SILENT_ACTUATORS:
        return

    try:
        command = json.loads(msg.payload)
        action, command_id = command['action'], command['command_id']
    except (ValueError, TypeError, KeyError):
        print(f"[command error] {msg.topic}: {msg.payload!r}", file=sys.stderr)
        return

    if action == 'ON':
        duration = int(command.get('duration', 0))
        running[serial] = {'command_id': command_id, 'until': time.time() + duration}
        print(f"[actuator] {serial}: увімкнено на {duration} с (команда {command_id})")
        send_status(client, serial, 'started', command_id)
    elif action == 'OFF':
        running.pop(serial, None)
        print(f"[actuator] {serial}: вимкнено (команда {command_id})")
        send_status(client, serial, 'stopped', command_id)


def build_mqtt_client() -> mqtt.Client:
    client = mqtt.Client(
        client_id=MQTT_CLIENT_ID,
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    )
    client.reconnect_delay_set(min_delay=1, max_delay=60)

    def on_connect(c, userdata, flags, reason_code, properties):
        if reason_code == 0:
            print(f"[mqtt] Connected to {MQTT_HOST}:{MQTT_PORT}")
            c.subscribe(f"{MQTT_ACTUATOR_PREFIX}/+/command", qos=MQTT_QOS)
        else:
            print(f"[mqtt] Connection failed: reason_code={reason_code}", file=sys.stderr)

    def on_disconnect(c, userdata, flags, reason_code, properties):
        print(f"[mqtt] Disconnected (reason_code={reason_code}); will auto-reconnect", file=sys.stderr)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_command

    client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
    client.loop_start()
    return client


def main():
    if BROKEN_ACTUATORS or SILENT_ACTUATORS:
        print(f"[demo] Зламані: {sorted(BROKEN_ACTUATORS)}, без зв'язку: {sorted(SILENT_ACTUATORS)}")

    client = build_mqtt_client()
    try:
        while True:
            try:
                load_devices()
                finish_expired_commands(client)
                update_soil()
                publish_measurements(client)
                send_heartbeats(client)
            except requests.RequestException as e:
                print(f"[fetch error] {e}", file=sys.stderr)
            time.sleep(PUBLISH_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        print("\n[shutdown] stopping simulator…")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == '__main__':
    main()
