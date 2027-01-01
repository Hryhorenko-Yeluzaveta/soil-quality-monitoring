import os
from unittest import mock

from django.test import TestCase, override_settings

from actuators.models import Actuator, ActuatorCommand
from actuators.tests.utils import actuator_form_data, create_actuator
from farm_monitoring.tests.utils import create_admin, create_employee, create_operator, create_sector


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
            {'serial_number': 'AC-1', 'type': 'IRRIGATION', 'sector': sector.id, 'offset_x': 25, 'offset_y': 25,
         'valve': None},
        ])


@mock.patch('actuators.services.mqtt_publish.single')
class ManualControlTest(TestCase):
    def setUp(self):
        self.actuator = create_actuator(sector=create_sector(), status='ONLINE', max_duration=30)
        self.start_url = f'/actuators/{self.actuator.id}/start'

    def test_employee_cannot_start(self, publish):
        self.client.force_login(create_employee())
        response = self.client.post(self.start_url, {'duration': 5})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(ActuatorCommand.objects.count(), 0)
        publish.assert_not_called()

    def test_operator_starts_and_stops(self, publish):
        operator = create_operator()
        self.client.force_login(operator)

        response = self.client.post(self.start_url, {'duration': 5})
        self.assertEqual(response.status_code, 200)
        command = ActuatorCommand.objects.get()
        self.assertEqual((command.user, command.duration), (operator, 5))

        state = self.client.get('/actuators/state').json()
        self.assertTrue(state['can_control'])
        self.assertEqual(state['actuators'][0]['state'], 'running')

        self.client.post(f'/actuators/{self.actuator.id}/stop')
        command.refresh_from_db()
        self.assertEqual(command.stop_reason, ActuatorCommand.StopReason.OPERATOR)

    def test_duration_above_maximum(self, publish):
        self.client.force_login(create_operator())
        response = self.client.post(self.start_url, {'duration': 31})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ActuatorCommand.objects.count(), 0)

    def test_automatic_mode_needs_confirmation(self, publish):
        self.actuator.mode = Actuator.Mode.AUTOMATIC
        self.actuator.save()
        self.client.force_login(create_operator())

        self.assertEqual(self.client.post(self.start_url, {'duration': 5}).status_code, 400)
        response = self.client.post(self.start_url, {'duration': 5, 'confirm': 'true'})
        self.assertEqual(response.status_code, 200)


class RepairTest(TestCase):
    def test_only_admin_returns_faulty_actuator(self):
        actuator = create_actuator(status='FAULTY')
        url = f'/actuators/{actuator.id}/repair'

        self.client.force_login(create_operator())
        self.assertEqual(self.client.post(url).status_code, 403)

        self.client.force_login(create_admin())
        self.assertRedirects(self.client.post(url), '/actuators/')
        actuator.refresh_from_db()
        self.assertEqual(actuator.status, Actuator.Status.OFFLINE)
