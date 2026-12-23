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

    def test_stops_with_margin_above_minimum(self, publish):
        command = self.start_running()
        self.measure(41)
        command.refresh_from_db()
        self.assertEqual(command.stop_reason, '')

        self.measure(44)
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
