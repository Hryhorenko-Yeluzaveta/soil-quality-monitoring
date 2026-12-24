# Симулятор ферми: сенсори надсилають виміри, актуатори виконують команди.

# Кожні 15 секунд симулятор:
#   1. бере з сайту список сенсорів і актуаторів разом із їхнім розташуванням;
#   2. завершує роботу актуаторів, у яких минув час;
#   3. змінює погоду й стан ґрунту біля кожного сенсора;
#   4. надсилає виміри сенсорів і heartbeat актуаторів.

# Модель ґрунту:
#   - температура йде за добовим циклом за київським часом (найтепліше о 15:00,
#     найхолодніше о 3:00), плюс спільна для ферми погода й невелика різниця між
#     місцями. Тому сусідні сенсори показують близькі значення і не «розбігаються»;
#   - вологість падає швидше в теплу пору, дощ іде кілька хвилин і зволожує всю ферму;
#   - азот поступово витрачається, дощ трохи вимиває його;
#   - pH майже не змінюється;
#   - полив і добрива діють лише в радіусі ACTUATOR_RADIUS_M від актуатора:
#     до FULL_EFFECT_RADIUS_M повністю, далі все слабше. Межі секторів воді байдужі.

# Висихання прискорене, щоб зміни було видно за хвилини, а не за дні.
# Радіус існує лише в симуляції: з реальними пристроями сенсори просто покажуть те,
# що відбувається з ґрунтом насправді.

# Для демонстрації збоїв у .env можна вказати серійні номери через кому:
#   BROKEN_ACTUATORS — відповідають на команди, але ґрунт не змінюють (наприклад, забився шланг);
#   SILENT_ACTUATORS — нічого не отримують і не відповідають (втрачено зв'язок).

import json
import math
import os
import random
import sys
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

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
MQTT_DEVICE_USERNAME = os.getenv('MQTT_DEVICE_USERNAME', 'smartfarm-device')
MQTT_DEVICE_PASSWORD = os.getenv('MQTT_DEVICE_PASSWORD', '')
MQTT_CLIENT_ID = f"{os.getenv('MQTT_CLIENT_ID_PREFIX', 'smartfarm')}-simulator-{uuid.uuid4().hex[:8]}"

PUBLISH_INTERVAL_SECONDS = 15

TIMEZONE = ZoneInfo('Europe/Kyiv')
SOIL_TEMP_AVERAGE = 20.0
SOIL_TEMP_AMPLITUDE = 4.0
WARMEST_HOUR = 15

RAIN_PROBABILITY = 0.01

MAP_WIDTH_M = 1978
MAP_HEIGHT_M = 1112

ACTUATOR_RADIUS_M = 250
FULL_EFFECT_RADIUS_M = 100


def serials_from_env(name):
    return {serial.strip() for serial in os.getenv(name, '').split(',') if serial.strip()}


BROKEN_ACTUATORS = serials_from_env('BROKEN_ACTUATORS')
SILENT_ACTUATORS = serials_from_env('SILENT_ACTUATORS')

DEFAULT_VALUES = {'TEMP': 20.0, 'HUM': 50.0, 'PH': 7.0, 'NIT': 45.0}
LIMITS = {'TEMP': (-20.0, 40.0), 'HUM': (0.0, 100.0), 'PH': (0.0, 14.0), 'NIT': (0.0, 200.0)}

AFFECTED_SENSOR = {'IRRIGATION': 'HUM', 'FERTILIZING': 'NIT'}

sensors = []
actuators = []
soil = {}
ph_baseline = {}
running = {}
weather = {'offset': 0.0, 'rain_left': 0}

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
        serial = sensor['serial_number']
        if serial not in soil:
            last_value = sensor['last_value']
            soil[serial] = last_value if last_value is not None else DEFAULT_VALUES[sensor['type']]
            if sensor['type'] == 'PH':
                ph_baseline[serial] = soil[serial]
    for serial in list(soil):
        if serial not in serials:
            soil.pop(serial)
            ph_baseline.pop(serial, None)


def daily_temperature():
    now = datetime.now(TIMEZONE)
    hour = now.hour + now.minute / 60
    return SOIL_TEMP_AVERAGE + SOIL_TEMP_AMPLITUDE * math.cos(2 * math.pi * (hour - WARMEST_HOUR) / 24)


def microclimate(serial):
    return random.Random(serial).uniform(-1.0, 1.0)


def update_weather():
    weather['offset'] += random.uniform(-0.2, 0.2) - 0.05 * weather['offset']

    if weather['rain_left'] > 0:
        weather['rain_left'] -= 1
        if weather['rain_left'] == 0:
            print("[weather] Дощ закінчився")
    elif random.random() < RAIN_PROBABILITY:
        weather['rain_left'] = random.randint(4, 12)
        print("[weather] Пішов дощ")


def distance_m(a, b):
    dx = (a['offset_x'] - b['offset_x']) / 100 * MAP_WIDTH_M
    dy = (a['offset_y'] - b['offset_y']) / 100 * MAP_HEIGHT_M
    return math.hypot(dx, dy)


def actuator_effect(sensor):
    effect = 0.0
    for actuator in actuators:
        serial = actuator['serial_number']
        if (AFFECTED_SENSOR[actuator['type']] != sensor['type']
                or serial not in running or serial in BROKEN_ACTUATORS):
            continue
        distance = distance_m(actuator, sensor)
        if distance <= FULL_EFFECT_RADIUS_M:
            effect += 1.0
        elif distance < ACTUATOR_RADIUS_M:
            effect += (ACTUATOR_RADIUS_M - distance) / (ACTUATOR_RADIUS_M - FULL_EFFECT_RADIUS_M)
    return min(effect, 1.0)


def update_soil():
    update_weather()
    raining = weather['rain_left'] > 0
    air = daily_temperature() + weather['offset'] - (1.5 if raining else 0.0)
    drying = max(0.3, air / SOIL_TEMP_AVERAGE)

    for sensor in sensors:
        serial, kind = sensor['serial_number'], sensor['type']
        value = soil[serial]

        if kind == 'TEMP':
            target = air + microclimate(serial)
            value += 0.1 * (target - value) + random.uniform(-0.1, 0.1)
        elif kind == 'HUM':
            value -= random.uniform(0.2, 0.5) * drying
            if raining:
                value += random.uniform(1.5, 3.0)
            value += random.uniform(3.0, 4.0) * actuator_effect(sensor)
        elif kind == 'PH':
            value += 0.05 * (ph_baseline[serial] - value) + random.uniform(-0.02, 0.02)
        elif kind == 'NIT':
            value -= random.uniform(0.05, 0.3)
            if raining:
                value -= random.uniform(0.0, 0.3)
            value += random.uniform(3.0, 4.0) * actuator_effect(sensor)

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
        serial = actuator['serial_number']
        if serial not in SILENT_ACTUATORS:
            payload = {'state': 'heartbeat', 'command_id': running.get(serial, {}).get('command_id')}
            client.publish(f"{MQTT_ACTUATOR_PREFIX}/{serial}/status", json.dumps(payload), qos=MQTT_QOS)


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
        if serial in running and running[serial]['command_id'] == command_id:
            running.pop(serial)
        print(f"[actuator] {serial}: вимкнено (команда {command_id})")
        send_status(client, serial, 'stopped', command_id)


def build_mqtt_client() -> mqtt.Client:
    client = mqtt.Client(
        client_id=MQTT_CLIENT_ID,
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    )
    client.username_pw_set(MQTT_DEVICE_USERNAME, MQTT_DEVICE_PASSWORD)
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
