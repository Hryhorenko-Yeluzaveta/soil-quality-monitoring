# Автоматичне регулювання (UC-15). Викликається listener'ом після кожного збереженого виміру.
# Правила:
#   - вмикаємо актуатор, лише коли показник нижче мінімуму норми культури;
#   - вимикаємо, коли показник піднявся до середини норми. Запас від мінімуму
#     до середини витрачається довго, тому актуатор вмикається рідко й надовго,
#     а не щохвилини на короткий час;
#   - якщо після 3 вимірів показник не виріс, зупиняємо запуск як неефективний,
#     а актуатор позначаємо несправним;
#   - між запусками робимо паузу 10 хвилин, щоб ґрунт встиг увібрати воду чи добрива.

from datetime import timedelta

from django.utils import timezone

from actuators.models import Actuator, ActuatorCommand
from actuators.services import ActuatorError, start_actuator, stop_actuator
from farm_monitoring.models import Sensor

PAUSE_BETWEEN_STARTS = timedelta(minutes=10)
MEASUREMENTS_TO_CHECK = 3

ACTUATOR_FOR_SENSOR = {
    Sensor.Type.HUMIDITY: Actuator.Type.IRRIGATION,
    Sensor.Type.NITROGEN: Actuator.Type.FERTILIZING,
}


def regulate(measurement):
    sensor = measurement.sensor
    actuator_type = ACTUATOR_FOR_SENSOR.get(sensor.type)
    if actuator_type is None or sensor.sector is None or sensor.sector.crop is None:
        return []

    low, high = sensor.sector.crop.get_norm(sensor.type)
    actuators = Actuator.objects.filter(
        sector=sensor.sector,
        type=actuator_type,
        mode=Actuator.Mode.AUTOMATIC,
        archived=False,
    )

    events = []
    for actuator in actuators:
        try:
            event = regulate_actuator(actuator, sensor, measurement.value, low, high)
        except ActuatorError as e:
            event = f"{actuator}: {e}"
        if event:
            events.append(event)
    return events


def regulate_actuator(actuator, sensor, value, low, high):
    command = actuator.active_command

    if command is None:
        if value < low and actuator.status == Actuator.Status.ONLINE and not is_pause(actuator):
            start_actuator(actuator, actuator.max_duration, sensor=sensor, start_value=value)
            return f"{actuator}: автозапуск, {sensor} = {value} < {low}"
        return None

    if (command.sensor_id != sensor.pk or command.status != ActuatorCommand.Status.RUNNING
            or command.stop_reason):
        return None

    target = (low + high) / 2
    if value >= target:
        stop_actuator(actuator, ActuatorCommand.StopReason.NORM_REACHED)
        return f"{actuator}: норму досягнуто, {sensor} = {value}"

    if is_ineffective(command, sensor, value):
        actuator.status = Actuator.Status.FAULTY
        actuator.save(update_fields=['status'])
        stop_actuator(actuator, ActuatorCommand.StopReason.INEFFECTIVE)
        return f"{actuator}: показник не зростає, актуатор позначено несправним"

    return None


def is_pause(actuator):
    last = actuator.commands.filter(finished_at__isnull=False).order_by('-finished_at').first()
    return last is not None and timezone.now() - last.finished_at < PAUSE_BETWEEN_STARTS


def is_ineffective(command, sensor, value):
    measurements_after_start = sensor.measurements.filter(timestamp__gt=command.executed_at).count()
    return measurements_after_start >= MEASUREMENTS_TO_CHECK and value <= command.start_value
