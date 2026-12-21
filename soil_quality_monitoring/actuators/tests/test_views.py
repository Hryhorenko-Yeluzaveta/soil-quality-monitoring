import os
from unittest import mock

from django.test import TestCase, override_settings

from actuators.models import Actuator, ActuatorCommand
from actuators.tests.utils import actuator_form_data, create_actuator
from farm_monitoring.tests.utils import create_admin, create_operator, create_sector


@override_settings(GOOGLE_MAPS_API_KEY='')
class ActuatorViewsTest(TestCase):
    def setUp(self):
        self.sector = create_sector()
        self.client.force_login(create_admin())

    def test_create_actuator(self):
        response = self.client.post('/actuators/create', actuator_form_data(self.sector))
        self.assertRedirects(response, '/actuators/')
        self.assertEqual(Actuator.objects.get().sector, self.sector)

    def test_operator_sees_list_but_cannot_create(self):
        self.client.force_login(create_operator())
        self.assertEqual(self.client.get('/actuators/').status_code, 200)
        self.assertEqual(self.client.get('/actuators/create').status_code, 403)

    def test_running_actuator_and_its_sector_cannot_be_deleted(self):
        actuator = create_actuator(sector=self.sector)
        command = ActuatorCommand.objects.create(actuator=actuator, duration=10)

        self.client.post(f'/actuators/delete/{actuator.id}')
        self.client.post(f'/sectors/delete/{self.sector.id}')
        actuator.refresh_from_db()
        self.sector.refresh_from_db()
        self.assertFalse(actuator.archived)
        self.assertFalse(self.sector.archived)

        command.status = ActuatorCommand.Status.SUCCESS
        command.save()
        self.client.post(f'/sectors/delete/{self.sector.id}')
        actuator.refresh_from_db()
        self.assertIsNone(actuator.sector)


@mock.patch.dict(os.environ, {'IOT_API_KEY': 'secret-key'})
class ActuatorsApiTest(TestCase):
    def test_simulator_gets_actuators_with_sectors(self):
        sector = create_sector()
        create_actuator(serial='AC-1', sector=sector)
        create_actuator(serial='AC-2', archived=True)

        self.assertEqual(self.client.get('/api/actuators').status_code, 403)
        response = self.client.get('/api/actuators', headers={'X-API-Key': 'secret-key'})
        self.assertEqual(response.json()['actuators'], [
            {'serial_number': 'AC-1', 'type': 'IRRIGATION', 'sector': sector.id},
        ])
