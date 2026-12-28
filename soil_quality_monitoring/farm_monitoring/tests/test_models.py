from django.db import IntegrityError
from django.test import TestCase

from farm_monitoring.models import Measurement, Sensor, User
from farm_monitoring.tests.utils import (
    create_admin, create_crop, create_employee, create_operator, create_sector, create_sensor,
)


class UserModelTest(TestCase):
    def test_roles(self):
        self.assertTrue(create_admin().is_admin())
        self.assertFalse(create_employee().is_admin())

    def test_superuser_is_admin(self):
        user = User.objects.create_superuser('root', password='pass')
        self.assertTrue(user.is_admin())

    def test_who_can_control_actuators(self):
        self.assertTrue(create_admin().can_control_actuators())
        self.assertTrue(create_operator().can_control_actuators())
        self.assertFalse(create_employee().can_control_actuators())


class SectorModelTest(TestCase):
    def test_centroid(self):
        sector = create_sector()
        self.assertEqual(sector.centroid, (25, 25))

    def test_label_point_inside_l_shape(self):
        sector = create_sector(coords=[[0, 0], [10, 0], [10, 50], [60, 50], [60, 60], [0, 60]])
        x, y = sector.label_point()
        self.assertTrue(50 < y < 60)

    def test_label_point_avoids_devices(self):
        sector = create_sector(coords=[[0, 0], [100, 0], [100, 10], [0, 10]])
        x, y = sector.label_point([(50, 5)])
        self.assertFalse(45 < x < 55)


class SensorModelTest(TestCase):
    def test_active_sensors_cannot_have_same_serial(self):
        create_sensor(serial='SN-1')
        with self.assertRaises(IntegrityError):
            create_sensor(serial='SN-1')

    def test_archived_sensor_serial_can_be_reused(self):
        create_sensor(serial='SN-1', archived=True)
        create_sensor(serial='SN-1')
        self.assertEqual(Sensor.objects.filter(serial_number='SN-1').count(), 2)


class MeasurementCropTest(TestCase):
    def setUp(self):
        self.sector = create_sector(crop=create_crop())
        self.sensor = create_sensor(serial='SN-HUM-1', sensor_type='HUM', sector=self.sector)

    def test_remembers_crop(self):
        measurement = Measurement.objects.create(sensor=self.sensor, value=35)
        self.assertEqual(measurement.crop, self.sector.crop)
        self.assertFalse(measurement.is_normal)

    def test_old_measurement_keeps_crop_after_change(self):
        old_crop = self.sector.crop
        measurement = Measurement.objects.create(sensor=self.sensor, value=50)

        self.sector.crop = create_crop(name='Інша', min_humidity=70, max_humidity=80)
        self.sector.save()
        new_measurement = Measurement.objects.create(sensor=self.sensor, value=50)

        measurement.refresh_from_db()
        self.assertEqual(measurement.crop, old_crop)
        self.assertTrue(measurement.is_normal)
        self.assertFalse(new_measurement.is_normal)

    def test_without_crop_norm_is_unknown(self):
        self.sector.crop = None
        self.sector.save()
        measurement = Measurement.objects.create(sensor=self.sensor, value=50)
        self.assertIsNone(measurement.crop)
        self.assertIsNone(measurement.is_normal)
