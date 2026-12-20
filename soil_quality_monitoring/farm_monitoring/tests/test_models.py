from django.db import IntegrityError
from django.test import TestCase

from farm_monitoring.models import Sensor, User
from farm_monitoring.tests.utils import create_admin, create_employee, create_operator, create_sector, create_sensor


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


class SensorModelTest(TestCase):
    def test_active_sensors_cannot_have_same_serial(self):
        create_sensor(serial='SN-1')
        with self.assertRaises(IntegrityError):
            create_sensor(serial='SN-1')

    def test_archived_sensor_serial_can_be_reused(self):
        create_sensor(serial='SN-1', archived=True)
        create_sensor(serial='SN-1')
        self.assertEqual(Sensor.objects.filter(serial_number='SN-1').count(), 2)
