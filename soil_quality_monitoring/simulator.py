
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

TICK_SECONDS = 60
SENSOR_INTERVAL_SECONDS = 15 * 60
ACTIVE_SENSOR_INTERVAL_SECONDS = 60
HEARTBEAT_INTERVAL_SECONDS = 5 * 60

TIMEZONE = ZoneInfo('Europe/Kyiv')
SOIL_TEMP_AVERAGE = 11.0
SOIL_TEMP_AMPLITUDE = 3.0
WARMEST_HOUR = 15
SEASON_AMPLITUDE = 11.0
WARMEST_DAY = 200
COLD_SOIL = 5.0
WARM_SOIL = 20.0

SIMULATION_SPEED = float(os.getenv('SIMULATION_SPEED') or 1)
ACTUATOR_MAX_SPEED = 15

HUMIDITY_LOSS_PER_HOUR = (0.15, 0.4)
NITROGEN_USE_PER_HOUR = (0.05, 0.15)
RAIN_PER_HOUR = 0.012
RAIN_HOURS = (0.5, 3.0)
RAIN_HUMIDITY_PER_HOUR = (1.0, 2.0)
RISE_PER_MINUTE = {'HUM': 0.25, 'NIT': 1.5}
SENSOR_NOISE = {'TEMP': 0.05, 'HUM': 0.1, 'PH': 0.01, 'NIT': 0.1}

MAP_WIDTH_M = 544
MAP_HEIGHT_M = 306

ACTUATOR_RADIUS_M = 65
FULL_EFFECT_RADIUS_M = 25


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
last_publish = {}
last_heartbeat = {'time': 0.0}
weather = {'offset': 0.0, 'rain_hours': 0.0}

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


def soil_temperature(moment):
    moment = moment.astimezone(TIMEZONE)
    day = moment.timetuple().tm_yday
    hour = moment.hour + moment.minute / 60
    season = SOIL_TEMP_AVERAGE + SEASON_AMPLITUDE * math.cos(2 * math.pi * (day - WARMEST_DAY) / 365)
    return season + SOIL_TEMP_AMPLITUDE * math.cos(2 * math.pi * (hour - WARMEST_HOUR) / 24)


def microclimate(serial):
    return random.Random(serial).uniform(-1.0, 1.0)


def update_weather(hours):
    weather['offset'] += -weather['offset'] * hours / 12 + random.gauss(0, 0.6) * math.sqrt(hours)

    if weather['rain_hours'] > 0:
        weather['rain_hours'] -= hours
        if weather['rain_hours'] <= 0:
            print("[weather] Дощ закінчився")
    elif random.random() < RAIN_PER_HOUR * hours:
        weather['rain_hours'] = random.uniform(*RAIN_HOURS)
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
        if actuator['type'] == 'FERTILIZING' and actuator.get('valve') not in running:
            continue
        effect += actuator_share(actuator, sensor)
    return min(effect, 1.0)


def actuator_share(actuator, sensor):
    if actuator['sector'] != sensor['sector']:
        return 0.0
    return effect_share(distance_m(actuator, sensor))


def effect_share(distance):
    if distance <= FULL_EFFECT_RADIUS_M:
        return 1.0
    if distance < ACTUATOR_RADIUS_M:
        return (ACTUATOR_RADIUS_M - distance) / (ACTUATOR_RADIUS_M - FULL_EFFECT_RADIUS_M)
    return 0.0


def update_soil(moment, hours, work_minutes=0.0):
    update_weather(hours)
    raining = weather['rain_hours'] > 0
    air = soil_temperature(moment) + weather['offset'] - (1.5 if raining else 0.0)
    activity = max(0.15, (air - COLD_SOIL) / (WARM_SOIL - COLD_SOIL))

    for sensor in sensors:
        serial, kind = sensor['serial_number'], sensor['type']
        value = soil[serial]

        if kind == 'TEMP':
            target = air + microclimate(serial)
            value += (target - value) * min(1.0, hours) + random.gauss(0, 0.3) * math.sqrt(hours)
        elif kind == 'HUM':
            value -= random.uniform(*HUMIDITY_LOSS_PER_HOUR) * activity * value / 100 * hours
            if raining:
                value += random.uniform(*RAIN_HUMIDITY_PER_HOUR) * hours
            value += RISE_PER_MINUTE['HUM'] * work_minutes * actuator_effect(sensor)
        elif kind == 'PH':
            value += (ph_baseline[serial] - value) * min(1.0, hours / 10) + random.gauss(0, 0.02) * math.sqrt(hours)
        elif kind == 'NIT':
            if sensor['has_crop']:
                value -= random.uniform(*NITROGEN_USE_PER_HOUR) * activity * hours
            if raining:
                value -= random.uniform(0.0, 0.1) * hours
            value += RISE_PER_MINUTE['NIT'] * work_minutes * actuator_effect(sensor)

        low, high = LIMITS[kind]
        soil[serial] = max(low, min(high, value))


def sensor_interval(sensor):
    watched = any(actuator['serial_number'] in running and actuator['sector'] == sensor['sector']
                  for actuator in actuators)
    interval = ACTIVE_SENSOR_INTERVAL_SECONDS if watched else SENSOR_INTERVAL_SECONDS
    return max(TICK_SECONDS, interval / SIMULATION_SPEED)


def publish_measurements(client):
    now = time.time()
    for sensor in sensors:
        serial = sensor['serial_number']
        if now - last_publish.get(serial, 0) < sensor_interval(sensor):
            continue
        last_publish[serial] = now
        topic = f"{MQTT_TOPIC_PREFIX}/{sensor['serial_number']}/measurement"
        value = soil[serial] + random.gauss(0, SENSOR_NOISE[sensor['type']])
        low, high = LIMITS[sensor['type']]
        payload = json.dumps({'value': round(max(low, min(high, value)), 2)})
        info = client.publish(topic, payload, qos=MQTT_QOS)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            print(f"[publish error] {topic}: rc={info.rc}", file=sys.stderr)


def send_status(client, serial, state, command_id=None):
    payload = {'state': state}
    if command_id is not None:
        payload['command_id'] = command_id
    client.publish(f"{MQTT_ACTUATOR_PREFIX}/{serial}/status", json.dumps(payload), qos=MQTT_QOS)


def send_heartbeats(client):
    if time.time() - last_heartbeat['time'] < HEARTBEAT_INTERVAL_SECONDS:
        return
    last_heartbeat['time'] = time.time()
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


def demo_moment():
    now = datetime.now(TIMEZONE)
    return now if SIMULATION_SPEED == 1 else now.replace(month=7)


def main():
    if SIMULATION_SPEED != 1:
        print(f"[demo] Прискорений режим: природа в {SIMULATION_SPEED:g} разів швидша")
    if BROKEN_ACTUATORS or SILENT_ACTUATORS:
        print(f"[demo] Зламані: {sorted(BROKEN_ACTUATORS)}, без зв'язку: {sorted(SILENT_ACTUATORS)}")

    client = build_mqtt_client()
    try:
        while True:
            try:
                load_devices()
                finish_expired_commands(client)
                update_soil(demo_moment(),
                            hours=TICK_SECONDS / 3600 * SIMULATION_SPEED,
                            work_minutes=TICK_SECONDS / 60 * min(SIMULATION_SPEED, ACTUATOR_MAX_SPEED))
                publish_measurements(client)
                send_heartbeats(client)
            except requests.RequestException as e:
                print(f"[fetch error] {e}", file=sys.stderr)
            time.sleep(TICK_SECONDS)
    except KeyboardInterrupt:
        print("\n[shutdown] stopping simulator…")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == '__main__':
    main()
