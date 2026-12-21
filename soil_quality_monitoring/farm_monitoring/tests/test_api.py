import os
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from farm_monitoring.models import Measurement
from farm_monitoring.tests.utils import create_crop, create_employee, create_sector, create_sensor
from farm_monitoring.views.sectors import get_annotated_sectors


class CriticalStatusTest(TestCase):
    def setUp(self):
        self.sector = create_sector(crop=create_crop())
        self.sensor = create_sensor(sensor_type='PH', sector=self.sector)

    def is_sector_critical(self):
        return get_annotated_sectors()[0].is_critical

    def test_normal_value(self):
        Measurement.objects.create(sensor=self.sensor, value=6.5)
        self.assertFalse(self.is_sector_critical())

    def test_value_above_norm(self):
        Measurement.objects.create(sensor=self.sensor, value=8)
        self.assertTrue(self.is_sector_critical())

    def test_border_value_is_normal(self):
        Measurement.objects.create(sensor=self.sensor, value=7)
        self.assertFalse(self.is_sector_critical())

    def test_only_latest_measurement_matters(self):
        Measurement.objects.create(sensor=self.sensor, value=9, timestamp=timezone.now() - timedelta(hours=1))
        Measurement.objects.create(sensor=self.sensor, value=6.5)
        self.assertFalse(self.is_sector_critical())

    def test_sector_without_crop_is_never_critical(self):
        self.sector.crop = None
        self.sector.save()
        Measurement.objects.create(sensor=self.sensor, value=13)
        self.assertFalse(self.is_sector_critical())


class RealtimeApiTest(TestCase):
    def test_requires_login(self):
        response = self.client.get('/api/sectors/realtime/')
        self.assertEqual(response.status_code, 302)

    def test_returns_sector_status(self):
        sector = create_sector(crop=create_crop())
        sensor = create_sensor(sensor_type='TEMP', sector=sector)
        Measurement.objects.create(sensor=sensor, value=45)

        self.client.force_login(create_employee())
        data = self.client.get('/api/sectors/realtime/').json()

        self.assertEqual(data['sectors'][0]['status_text'], 'Критичний')
        self.assertEqual(data['sectors'][0]['sensors_info'][0]['latest_value'], 45)


@mock.patch.dict(os.environ, {'IOT_API_KEY': 'secret-key'})
class SensorsApiTest(TestCase):
    def setUp(self):
        self.sector = create_sector()
        create_sensor(serial='SN-1', sector=self.sector)

    def test_without_key(self):
        response = self.client.get('/api/sensors')
        self.assertEqual(response.status_code, 403)

    def test_wrong_key(self):
        response = self.client.get('/api/sensors', headers={'X-API-Key': 'wrong'})
        self.assertEqual(response.status_code, 403)

    @mock.patch.dict(os.environ, {'IOT_API_KEY': ''})
    def test_api_closed_if_key_not_configured(self):
        response = self.client.get('/api/sensors')
        self.assertEqual(response.status_code, 403)

    def test_correct_key(self):
        response = self.client.get('/api/sensors', headers={'X-API-Key': 'secret-key'})
        self.assertEqual(response.status_code, 200)
        sensor = response.json()['sensors'][0]
        self.assertEqual(sensor['serial_number'], 'SN-1')
        self.assertEqual(sensor['sector'], self.sector.id)
