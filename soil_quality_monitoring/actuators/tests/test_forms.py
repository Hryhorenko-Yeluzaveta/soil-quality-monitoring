from django.test import TestCase

from actuators.forms import ActuatorForm
from actuators.tests.utils import actuator_form_data, create_actuator
from farm_monitoring.forms import SensorCreateForm
from farm_monitoring.tests.utils import create_crop, create_sector, create_sensor


class ActuatorFormTest(TestCase):
    def setUp(self):
        self.sector = create_sector(crop=create_crop())

    def test_automatic_mode_needs_matching_sensor(self):
        data = actuator_form_data(self.sector, mode='AUTOMATIC')
        create_sensor(serial='SN-TEMP-1', sensor_type='TEMP', sector=self.sector)
        self.assertIn('mode', ActuatorForm(data=data).errors)

        create_sensor(serial='SN-HUM-1', sensor_type='HUM', sector=self.sector)
        self.assertTrue(ActuatorForm(data=data).is_valid())

    def test_serial_is_unique_among_all_devices(self):
        create_sensor(serial='SF-1')
        form = ActuatorForm(data=actuator_form_data(self.sector, serial_number='sf-1'))
        self.assertIn('serial_number', form.errors)

        create_actuator(serial='SF-2')
        form = SensorCreateForm(data={'serial_number': 'SF-2'})
        self.assertIn('serial_number', form.errors)
