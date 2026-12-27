import math
import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import F
from django.utils import timezone

import simulator
from actuators.models import Actuator, ActuatorCommand
from farm_monitoring.models import Measurement, Sector, Sensor

STEP = timedelta(minutes=15)
SEASON_START = (5, 1)
SEASON_END = (9, 30)


class Command(BaseCommand):
    help = "Заповнює базу історією вимірів і роботи актуаторів за минулі місяці"

    def add_arguments(self, parser):
        parser.add_argument('--months', type=int, default=6)

    def handle(self, *args, months, **options):
        answer = input("Усі виміри й завершені команди актуаторів буде видалено. Продовжити? [y/N] ")
        if answer.strip().lower() != 'y':
            return

        sectors = Sector.objects.filter(archived=False)
        crops = {sector.pk: season_crop(sector) for sector in sectors}
        Measurement.objects.all().delete()
        ActuatorCommand.objects.filter(finished_at__isnull=False).delete()

        end = timezone.now().replace(second=0, microsecond=0)
        moment = end - timedelta(days=30 * months)

        sensors = list(Sensor.objects.filter(archived=False, is_active=True, sector__isnull=False))
        actuators = list(Actuator.objects.filter(archived=False, mode=Actuator.Mode.AUTOMATIC,
                                                 sector__isnull=False))

        simulator.quiet = True
        simulator.sensors = [device(s) for s in sensors]
        simulator.actuators = []
        for sensor in sensors:
            simulator.soil[sensor.serial_number] = start_value(sensor, moment, crops)
            simulator.ph_baseline[sensor.serial_number] = simulator.soil[sensor.serial_number]
        zones = [(actuator, actuator.zone_sensor()) for actuator in actuators]

        batch, saved, commands = [], 0, []
        while moment + STEP <= end:
            moment += STEP
            simulator.update_soil(moment, STEP.total_seconds() / 3600)
            season = in_season(moment)
            for sensor in simulator.sensors:
                sensor['has_crop'] = season and crops[sensor['sector']] is not None
            if season and moment < end - timedelta(minutes=30):
                for actuator, sensor in zones:
                    command = run(actuator, sensor, moment, crops)
                    if command:
                        commands.append(command)
            for sensor in sensors:
                crop = crops[sensor.sector_id] if season else None
                batch.append(Measurement(sensor=sensor, crop=crop, timestamp=moment,
                                         value=round(simulator.soil[sensor.serial_number], 2)))
            if len(batch) >= 5000:
                saved += len(Measurement.objects.bulk_create(batch))
                batch = []

        saved += len(Measurement.objects.bulk_create(batch))
        created = ActuatorCommand.objects.bulk_create(commands)
        ActuatorCommand.objects.filter(pk__in=[c.pk for c in created]).update(created_at=F('executed_at'))

        if not in_season(end):
            sectors.update(crop=None)
            self.stdout.write("Зараз не сезон, тому культури із секторів прибрано.")

        self.stdout.write(self.style.SUCCESS(
            f"Готово: {saved} вимірів і {len(commands)} запусків актуаторів за {months} міс."
        ))


def in_season(moment):
    day = (moment.month, moment.day)
    return SEASON_START <= day <= SEASON_END


def season_crop(sector):
    if sector.crop:
        return sector.crop
    last = (Measurement.objects.filter(sensor__sector=sector, crop__isnull=False)
            .select_related('crop').order_by('-timestamp').first())
    return last.crop if last else None


def device(model):
    return {'serial_number': model.serial_number, 'type': model.type, 'sector': model.sector_id,
            'offset_x': model.offset_x, 'offset_y': model.offset_y, 'has_crop': False}


def start_value(sensor, moment, crops):
    if sensor.type == 'TEMP':
        return simulator.soil_temperature(moment)
    crop = crops[sensor.sector_id]
    if crop is None:
        return simulator.DEFAULT_VALUES[sensor.type]
    low, high = crop.get_norm(sensor.type)
    return random.uniform(low, high)


def run(actuator, sensor, moment, crops):
    if sensor is None or crops[sensor.sector_id] is None:
        return None
    low, high = crops[sensor.sector_id].get_norm(sensor.type)
    value = simulator.soil[sensor.serial_number]
    if value >= low:
        return None

    rise = simulator.RISE_PER_MINUTE[sensor.type]
    own_share = simulator.effect_share(simulator.distance_m(device(actuator), device(sensor)))
    minutes = min(actuator.max_duration, math.ceil(((low + high) / 2 - value) / (rise * own_share)))

    for other in simulator.sensors:
        if other['type'] == sensor.type:
            share = simulator.effect_share(simulator.distance_m(device(actuator), other))
            value_after = simulator.soil[other['serial_number']] + rise * share * minutes
            simulator.soil[other['serial_number']] = min(simulator.LIMITS[sensor.type][1], value_after)

    reached = simulator.soil[sensor.serial_number] >= (low + high) / 2
    return ActuatorCommand(
        actuator=actuator, sensor=sensor, crop=crops[sensor.sector_id], start_value=round(value, 2),
        duration=actuator.max_duration,
        status=ActuatorCommand.Status.SUCCESS,
        stop_reason=ActuatorCommand.StopReason.NORM_REACHED if reached else ActuatorCommand.StopReason.MAX_DURATION,
        executed_at=moment, finished_at=moment + timedelta(minutes=minutes),
        amount=round(minutes * actuator.flow_rate, 2),
    )
