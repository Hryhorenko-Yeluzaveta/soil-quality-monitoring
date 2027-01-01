from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from actuators.models import Actuator, ActuatorCommand
from actuators.tests.utils import create_actuator
from farm_monitoring.models import Measurement
from farm_monitoring.tests.utils import create_crop, create_sector, create_sensor
from process_control.regulation import regulate

@patch('actuators.services.mqtt_publish.single')
class AutoRegulationTest(TestCase):
    def setUp(self):
        sector = create_sector(crop=create_crop())
        self.sensor = create_sensor(serial='SN-HUM-1', sensor_type='HUM', sector=sector)
        self.actuator = create_actuator(sector=sector, status='ONLINE', mode='AUTOMATIC')
        self.thermometer = create_sensor(serial='SN-TEMP-1', sensor_type='TEMP', sector=sector)
        Measurement.objects.create(sensor=self.thermometer, value=15)

    def measure(self, value):
        regulate(Measurement.objects.create(sensor=self.sensor, value=value))

    def start_running(self, start_value=30):
        return ActuatorCommand.objects.create(
            actuator=self.actuator, sensor=self.sensor, start_value=start_value, duration=30,
            status=ActuatorCommand.Status.RUNNING, executed_at=timezone.now() - timedelta(seconds=1),
        )

    def test_starts_only_below_minimum(self, publish):
        self.measure(45)
        self.assertFalse(ActuatorCommand.objects.exists())

        self.measure(35)
        command = ActuatorCommand.objects.get()
        self.assertEqual((command.sensor, command.start_value, command.user), (self.sensor, 35, None))

    def test_stops_at_middle_of_norm(self, publish):
        command = self.start_running()
        self.measure(50)
        command.refresh_from_db()
        self.assertEqual(command.stop_reason, '')

        self.measure(55)
        command.refresh_from_db()
        self.assertEqual(command.stop_reason, ActuatorCommand.StopReason.NORM_REACHED)

    def test_pause_after_previous_run(self, publish):
        ActuatorCommand.objects.create(
            actuator=self.actuator, duration=30, status=ActuatorCommand.Status.SUCCESS,
            finished_at=timezone.now() - timedelta(minutes=5),
        )
        self.measure(35)
        self.assertEqual(ActuatorCommand.objects.count(), 1)

    def test_ineffective_run_marks_actuator_faulty(self, publish):
        command = self.start_running(start_value=35)
        for value in (35, 34, 33):
            self.measure(value)
        command.refresh_from_db()
        self.actuator.refresh_from_db()
        self.assertEqual(command.stop_reason, ActuatorCommand.StopReason.INEFFECTIVE)
        self.assertEqual(self.actuator.status, Actuator.Status.FAULTY)

    def test_no_auto_start_in_frost_or_without_temperature(self, publish):
        Measurement.objects.filter(sensor=self.thermometer).update(value=2)
        self.measure(10)
        self.assertFalse(ActuatorCommand.objects.exists())

        Measurement.objects.filter(sensor=self.thermometer).delete()
        self.measure(10)
        self.assertFalse(ActuatorCommand.objects.exists())

    def test_frost_stops_running_actuator(self, publish):
        command = self.start_running()
        Measurement.objects.filter(sensor=self.thermometer).update(value=-5)
        regulate(Measurement.objects.create(sensor=self.thermometer, value=-5))
        command.refresh_from_db()
        self.assertEqual(command.stop_reason, ActuatorCommand.StopReason.FROST)

    def test_actuator_listens_only_to_its_zone(self, publish):
        far = create_sensor(serial='SN-HUM-2', sensor_type='HUM', sector=self.sensor.sector)
        far.offset_x, far.offset_y = 39, 39
        far.save()
        self.assertEqual(self.actuator.zone_sensor(), self.sensor)

        regulate(Measurement.objects.create(sensor=far, value=10))
        self.assertFalse(ActuatorCommand.objects.exists())

        self.measure(10)
        self.assertEqual(ActuatorCommand.objects.get().sensor, self.sensor)
