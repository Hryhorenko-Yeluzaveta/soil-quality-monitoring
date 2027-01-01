from datetime import timedelta

from django.utils import timezone

from actuators.models import Actuator, ActuatorCommand
from actuators.services import ActuatorError, stop_actuator, stop_dosers
from farm_monitoring.models import Sensor

ACK_TIMEOUT = timedelta(minutes=1)
FINISH_GRACE = timedelta(minutes=2)
SENSOR_SILENCE_LIMIT = timedelta(minutes=45)
ACTUATOR_SILENCE_LIMIT = timedelta(minutes=15)


def check_devices():
    now = timezone.now()
    return (check_unconfirmed_commands(now) + check_overdue_commands(now) + check_silent_devices(now)
            + check_faulty_sensors())


def fail_command(command, reason, now):
    command.status = ActuatorCommand.Status.FAILED
    command.stop_reason = reason
    command.finished_at = now
    command.save()
    event = f"{command.actuator}: команда {command.pk} — {command.get_stop_reason_display()}"
    if command.actuator.type == Actuator.Type.IRRIGATION:
        event = '; '.join([event, *stop_dosers(command.actuator)])
    return event


def check_unconfirmed_commands(now):
    commands = ActuatorCommand.objects.filter(
        status=ActuatorCommand.Status.PENDING,
        created_at__lt=now - ACK_TIMEOUT,
    ).select_related('actuator')
    return [fail_command(c, ActuatorCommand.StopReason.NO_ACK, now) for c in commands]


def check_overdue_commands(now):
    events = []
    commands = ActuatorCommand.objects.filter(status=ActuatorCommand.Status.RUNNING).select_related('actuator')
    for command in commands:
        must_finish_at = command.executed_at + timedelta(minutes=command.duration) + FINISH_GRACE
        if now > must_finish_at:
            events.append(fail_command(command, ActuatorCommand.StopReason.CONNECTION_LOST, now))
    return events


def check_silent_devices(now):
    events = []
    for model, limit in ((Sensor, SENSOR_SILENCE_LIMIT), (Actuator, ACTUATOR_SILENCE_LIMIT)):
        silent = model.objects.filter(
            archived=False,
            status=model.Status.ONLINE,
            last_seen_at__lt=now - limit,
        )
        for device in silent:
            device.status = model.Status.OFFLINE
            device.save(update_fields=['status'])
            last_seen = timezone.localtime(device.last_seen_at)
            events.append(f"{device}: немає зв'язку з {last_seen:%d.%m %H:%M}")

            if model is Actuator and device.active_command:
                events.append(fail_command(device.active_command, ActuatorCommand.StopReason.CONNECTION_LOST, now))
    return events


def check_faulty_sensors():
    events = []
    commands = ActuatorCommand.objects.filter(
        status__in=[ActuatorCommand.Status.PENDING, ActuatorCommand.Status.RUNNING],
        stop_reason='',
        actuator__mode=Actuator.Mode.AUTOMATIC,
        sensor__status=Sensor.Status.FAULTY,
    ).select_related('actuator', 'sensor')
    for command in commands:
        try:
            stop_actuator(command.actuator, ActuatorCommand.StopReason.SENSOR_FAULTY)
            events.append(f"{command.actuator}: зупинено, сенсор {command.sensor} несправний")
        except ActuatorError as e:
            events.append(f"{command.actuator}: {e}")
    return events
