import json
import re
from datetime import timedelta

import paho.mqtt
import paho.mqtt.publish as mqtt_publish
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Avg
from django.utils import timezone

from actuators.models import Actuator, ActuatorCommand
from farm_monitoring.models import Measurement, Sensor

STATUS_TOPIC = re.compile(r'^.+/(?P<serial>[^/]+)/status$')

FROST_LIMIT = 5
FRESH_TEMPERATURE = timedelta(hours=1)

STATUS_AFTER_STOP = {
    ActuatorCommand.StopReason.OPERATOR: ActuatorCommand.Status.CANCELLED,
    ActuatorCommand.StopReason.FROST: ActuatorCommand.Status.CANCELLED,
    ActuatorCommand.StopReason.SENSOR_FAULTY: ActuatorCommand.Status.CANCELLED,
    ActuatorCommand.StopReason.VALVE_STOPPED: ActuatorCommand.Status.SUCCESS,
    ActuatorCommand.StopReason.NORM_REACHED: ActuatorCommand.Status.SUCCESS,
}


class ActuatorError(Exception):
    pass


def send_to_actuator(actuator, payload):
    topic = f"{settings.MQTT_ACTUATOR_PREFIX}/{actuator.serial_number}/command"
    try:
        mqtt_publish.single(
            topic,
            json.dumps(payload),
            qos=settings.MQTT_QOS,
            hostname=settings.MQTT_HOST,
            port=settings.MQTT_PORT,
            auth={'username': settings.MQTT_USERNAME, 'password': settings.MQTT_PASSWORD},
        )
    except OSError as e:
        raise ActuatorError("Немає зв'язку з MQTT-брокером. Спробуйте пізніше.") from e
    except paho.mqtt.MQTTException as e:  # брокер відхилив логін чи пароль
        raise ActuatorError(f"MQTT-брокер відхилив підключення: {e}") from e


def soil_temperature(sector):
    if sector is None:
        return None
    return Measurement.objects.filter(
        sensor__sector=sector,
        sensor__type=Sensor.Type.TEMPERATURE,
        timestamp__gte=timezone.now() - FRESH_TEMPERATURE,
    ).exclude(sensor__status=Sensor.Status.FAULTY).aggregate(value=Avg('value'))['value']


def start_actuator(actuator, duration, user=None, sensor=None, start_value=None, with_fertilizer=False):
    if actuator.status == Actuator.Status.STORAGE:
        raise ActuatorError(f"Актуатор {actuator} на зимовому зберіганні.")
    if actuator.status != Actuator.Status.ONLINE:
        raise ActuatorError(f"Актуатор {actuator} не на зв'язку.")
    temperature = soil_temperature(actuator.sector)
    if temperature is not None and temperature < FROST_LIMIT:
        raise ActuatorError(f"Температура ґрунту {temperature:.1f} °C — нижче {FROST_LIMIT} °C. "
                            f"Запуск заблоковано, щоб вода не замерзла в лініях.")
    if not 1 <= duration <= actuator.max_duration:
        raise ActuatorError(f"Тривалість має бути від 1 до {actuator.max_duration} хв.")

    try:
        with transaction.atomic():
            command = ActuatorCommand.objects.create(
                actuator=actuator,
                user=user,
                sensor=sensor,
                start_value=start_value,
                duration=duration,
                with_fertilizer=with_fertilizer,
            )
    except IntegrityError:
        raise ActuatorError(f"Актуатор {actuator} уже виконує команду.")

    try:
        send_to_actuator(actuator, {'command_id': command.pk, 'action': 'ON', 'duration': duration * 60})
    except ActuatorError:
        command.delete()
        raise

    return command


def latest_value(sensor):
    if sensor is None:
        return None
    measurement = sensor.measurements.order_by('-timestamp').first()
    return measurement.value if measurement else None


def humidity_too_high(doser):
    valve = doser.valve
    sensor = valve.zone_sensor() if valve else None
    value = latest_value(sensor)
    if value is None or valve.sector.crop is None:
        return None
    high = valve.sector.crop.get_norm(sensor.type)[1]
    return f"Вологість у зоні {value:.1f} % — вище норми {high:g} %." if value > high else None


def start_fertilizing(doser, duration, user=None):
    valve = doser.valve
    if valve is None:
        raise ActuatorError(f"Дозатор {doser} не встановлено на клапан поливу.")

    started_valve = valve.active_command is None
    if started_valve:
        start_actuator(valve, duration, user=user, with_fertilizer=True)

    sensor = doser.zone_sensor()
    try:
        return start_actuator(doser, duration, user=user, sensor=sensor, start_value=latest_value(sensor))
    except ActuatorError:
        if started_valve:
            stop_actuator(valve)
        raise


def stop_actuator(actuator, reason=ActuatorCommand.StopReason.OPERATOR):
    command = actuator.active_command
    if command is None:
        raise ActuatorError(f"Актуатор {actuator} зараз не працює.")

    command.stop_reason = reason
    command.save(update_fields=['stop_reason'])
    try:
        send_to_actuator(actuator, {'command_id': command.pk, 'action': 'OFF'})
    except ActuatorError:
        command.stop_reason = ''
        command.save(update_fields=['stop_reason'])
        raise

    if actuator.type == Actuator.Type.IRRIGATION:
        stop_dosers(actuator)
    elif actuator.valve is not None:
        valve_command = actuator.valve.active_command
        if valve_command and valve_command.with_fertilizer and not valve_command.stop_reason:
            stop_actuator(actuator.valve, reason)
    return command


def stop_dosers(valve):
    events = []
    for doser in valve.dosers.filter(archived=False):
        command = doser.active_command
        if command is None or command.stop_reason:
            continue
        try:
            stop_actuator(doser, ActuatorCommand.StopReason.VALVE_STOPPED)
            events.append(f"{doser}: полив зупинено, дозатор вимкнено")
        except ActuatorError as e:
            events.append(f"{doser}: {e}")
    return events


def check_heartbeat(actuator, data):
    serial = actuator.serial_number
    if 'command_id' not in data:
        return f"{serial}: на зв'язку"

    device_command_id = data['command_id']
    running = actuator.commands.filter(status=ActuatorCommand.Status.RUNNING).first()
    if running is not None and running.pk != device_command_id:
        running.status = ActuatorCommand.Status.FAILED
        running.stop_reason = ActuatorCommand.StopReason.INTERRUPTED
        running.finished_at = timezone.now()
        running.save()
        event = f"{serial}: пристрій не виконує команду {running.pk}, її закрито"
        if actuator.type == Actuator.Type.IRRIGATION:
            event = '; '.join([event, *stop_dosers(actuator)])
        return event

    active = actuator.active_command
    if device_command_id is not None and (active is None or active.pk != device_command_id):
        send_to_actuator(actuator, {'command_id': device_command_id, 'action': 'OFF'})
        return f"{serial}: працює за закритою командою {device_command_id}, надіслано OFF"

    return f"{serial}: на зв'язку"


def handle_status(topic, raw_payload):
    match = STATUS_TOPIC.match(topic)
    if not match:
        raise ActuatorError(f"Невідомий топік: {topic}")

    try:
        data = json.loads(raw_payload)
    except (TypeError, ValueError):
        raise ActuatorError("Повідомлення не є JSON")
    if not isinstance(data, dict):
        raise ActuatorError("Повідомлення має бути JSON-об'єктом")

    serial = match.group('serial')
    actuator = Actuator.objects.filter(serial_number=serial, archived=False).first()
    if actuator is None:
        raise ActuatorError(f"Невідомий актуатор: {serial}")

    actuator.mark_seen()
    state = data.get('state')
    if state == 'heartbeat':
        return check_heartbeat(actuator, data)

    command_id = data.get('command_id')
    if not isinstance(command_id, int):
        raise ActuatorError(f"{serial}: у повідомленні немає command_id")
    command = actuator.commands.filter(pk=command_id).first()
    if command is None:
        raise ActuatorError(f"{serial}: невідома команда {command_id}")

    if command.status not in (ActuatorCommand.Status.PENDING, ActuatorCommand.Status.RUNNING):
        if state == 'started':
            send_to_actuator(actuator, {'command_id': command.pk, 'action': 'OFF'})
            return f"{serial}: команда {command.pk} вже закрита, надіслано OFF"
        return f"{serial}: команда {command.pk} вже завершена, повідомлення пропущено"

    now = timezone.now()
    if state == 'started':
        if command.status == ActuatorCommand.Status.PENDING:
            command.status = ActuatorCommand.Status.RUNNING
            command.executed_at = now
    elif state == 'finished':
        command.status = ActuatorCommand.Status.SUCCESS
        command.stop_reason = ActuatorCommand.StopReason.MAX_DURATION
        command.finished_at = now
    elif state == 'stopped':
        command.status = STATUS_AFTER_STOP.get(command.stop_reason, ActuatorCommand.Status.FAILED)
        command.finished_at = now
    else:
        raise ActuatorError(f"{serial}: невідомий стан {state!r}")

    command.save()
    event = f"{serial}: команда {command.pk} — {command.get_status_display()}"
    if command.finished_at and actuator.type == Actuator.Type.IRRIGATION:
        event = '; '.join([event, *stop_dosers(actuator)])
    return event
