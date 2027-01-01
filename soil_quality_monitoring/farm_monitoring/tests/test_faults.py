from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from actuators.models import Actuator, ActuatorCommand
from actuators.tests.utils import create_actuator
from farm_monitoring.models import Measurement, Sensor
from farm_monitoring.services.mqtt_ingest import IngestError, ingest_measurement
from farm_monitoring.tests.utils import create_admin, create_sector, create_sensor
from process_control.monitoring import check_devices

TOPIC = 'farm/sensors/SN-HUM-1/measurement'


class FaultyReadingTest(TestCase):
    def setUp(self):
        self.sensor = create_sensor('SN-HUM-1', 'HUM')

    def add_measurements(self, values, every_minutes=60):
        now = timezone.now()
        for i, value in enumerate(values):
            Measurement.objects.create(sensor=self.sensor, value=value,
                                       timestamp=now - timedelta(minutes=every_minutes * (len(values) - i)))

    def test_impossible_value_marks_sensor_faulty(self):
        with self.assertRaises(IngestError):
            ingest_measurement(TOPIC, b'{"value": 150}')

        self.sensor.refresh_from_db()
        self.assertEqual(self.sensor.status, Sensor.Status.FAULTY)
        self.assertEqual(self.sensor.fault_reason, 'Неможливе значення: 150')
        self.assertFalse(Measurement.objects.exists())

    def test_faulty_sensor_readings_are_ignored(self):
        self.sensor.mark_faulty('Неможливе значення: 150')
        with self.assertRaises(IngestError):
            ingest_measurement(TOPIC, b'{"value": 50}')

        self.sensor.refresh_from_db()
        self.assertEqual(self.sensor.status, Sensor.Status.FAULTY)
        self.assertIsNotNone(self.sensor.last_seen_at)
        self.assertFalse(Measurement.objects.exists())

    def test_stuck_value_marks_sensor_faulty(self):
        self.add_measurements([55.5] * 13)
        ingest_measurement(TOPIC, b'{"value": 55.5}')

        self.sensor.refresh_from_db()
        self.assertEqual(self.sensor.status, Sensor.Status.FAULTY)
        self.assertEqual(self.sensor.fault_reason, 'Показ не змінюється 12 год')

    def test_value_that_changes_or_short_history_is_fine(self):
        self.add_measurements([55.5] * 4, every_minutes=15)
        ingest_measurement(TOPIC, b'{"value": 55.5}')
        self.add_measurements([55.5] * 6 + [55.6] + [55.5] * 6)
        ingest_measurement(TOPIC, b'{"value": 55.5}')

        self.sensor.refresh_from_db()
        self.assertEqual(self.sensor.status, Sensor.Status.ONLINE)

    def test_admin_returns_sensor_to_work(self):
        self.sensor.mark_faulty('Показ не змінюється 12 год')
        self.client.force_login(create_admin())
        self.client.post(f'/sensors/repair/{self.sensor.pk}')

        self.sensor.refresh_from_db()
        self.assertEqual(self.sensor.status, Sensor.Status.OFFLINE)
        self.assertEqual(self.sensor.fault_reason, '')

        ingest_measurement(TOPIC, b'{"value": 48}')
        self.sensor.refresh_from_db()
        self.assertEqual(self.sensor.status, Sensor.Status.ONLINE)


class FaultySensorAndActuatorsTest(TestCase):
    def setUp(self):
        sector = create_sector()
        self.near = create_sensor('SN-HUM-1', 'HUM', sector=sector)
        self.far = create_sensor('SN-HUM-2', 'HUM', sector=sector)
        Sensor.objects.filter(pk=self.far.pk).update(offset_x=60, offset_y=60)
        self.actuator = create_actuator(sector=sector, status='ONLINE', mode=Actuator.Mode.AUTOMATIC,
                                        last_seen_at=timezone.now())

    def test_zone_uses_next_sensor_when_nearest_is_faulty(self):
        self.assertEqual(self.actuator.zone_sensor(), self.near)
        self.near.mark_faulty('Неможливе значення: 150')
        self.assertEqual(self.actuator.zone_sensor(), self.far)

    @patch('actuators.services.mqtt_publish.single')
    def test_automatic_irrigation_stops_when_its_sensor_is_faulty(self, publish):
        command = ActuatorCommand.objects.create(actuator=self.actuator, sensor=self.near, duration=30,
                                                 status=ActuatorCommand.Status.RUNNING,
                                                 executed_at=timezone.now())
        check_devices()
        command.refresh_from_db()
        self.assertEqual(command.stop_reason, '')

        self.near.mark_faulty('Неможливе значення: 150')
        check_devices()
        command.refresh_from_db()
        self.assertEqual(command.stop_reason, ActuatorCommand.StopReason.SENSOR_FAULTY)
        self.assertTrue(publish.called)
