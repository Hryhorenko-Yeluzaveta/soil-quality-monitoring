from django.test import TestCase

from farm_monitoring.models import Measurement, Sensor
from farm_monitoring.services.mqtt_ingest import IngestError, ingest_measurement, parse_payload, parse_topic
from farm_monitoring.tests.utils import create_sensor

TOPIC = 'farm/sensors/SN-1/measurement'


class ParseMessageTest(TestCase):
    def test_wrong_topic(self):
        with self.assertRaises(IngestError):
            parse_topic('farm/sensors/SN-1')

    def test_broken_json(self):
        with self.assertRaises(IngestError):
            parse_payload(b'{"value": ')

    def test_nan_is_rejected(self):
        with self.assertRaises(IngestError):
            parse_payload(b'{"value": NaN}')

    def test_timestamp_without_timezone(self):
        value, timestamp = parse_payload(b'{"value": 5, "timestamp": "2026-05-01T10:00:00"}')
        self.assertEqual(value, 5)
        self.assertIsNotNone(timestamp.tzinfo)


class IngestMeasurementTest(TestCase):
    def test_measurement_is_saved(self):
        sensor = create_sensor(serial='SN-1')
        ingest_measurement(TOPIC, b'{"value": 23.4}')
        measurement = Measurement.objects.get()
        self.assertEqual(measurement.sensor, sensor)
        self.assertEqual(measurement.value, 23.4)

    def test_measurement_updates_device_status(self):
        sensor = create_sensor(serial='SN-1')
        self.assertEqual(sensor.status, Sensor.Status.OFFLINE)
        ingest_measurement(TOPIC, b'{"value": 23.4}')
        sensor.refresh_from_db()
        self.assertEqual(sensor.status, Sensor.Status.ONLINE)
        self.assertIsNotNone(sensor.last_seen_at)

    def test_unknown_sensor(self):
        with self.assertRaises(IngestError):
            ingest_measurement(TOPIC, b'{"value": 1}')
        self.assertEqual(Measurement.objects.count(), 0)
