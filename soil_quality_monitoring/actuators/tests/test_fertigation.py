import json
from unittest.mock import patch

from django.test import TestCase

from actuators.forms import ActuatorForm
from actuators.models import Actuator, ActuatorCommand
from actuators.services import handle_status, start_fertilizing, stop_actuator
from actuators.tests.utils import actuator_form_data, create_actuator
from farm_monitoring.models import Measurement
from farm_monitoring.tests.utils import create_crop, create_operator, create_sector, create_sensor
from process_control.regulation import regulate


def status(command, state):
    return f'farm/actuators/{command.actuator}/status', json.dumps({'command_id': command.pk, 'state': state})


@patch('actuators.services.mqtt_publish.single')
class FertigationTest(TestCase):
    def setUp(self):
        self.sector = create_sector(crop=create_crop(min_humidity=40, max_humidity=70))
        self.valve = create_actuator('AC-IRR-1', 'IRRIGATION', sector=self.sector, status='ONLINE')
        self.doser = create_actuator('AC-NIT-1', 'FERTILIZING', status='ONLINE', valve=self.valve)
        self.nitrogen = create_sensor('SN-NIT-1', 'NIT', sector=self.sector)
        self.humidity = create_sensor('SN-HUM-1', 'HUM', sector=self.sector)
        Measurement.objects.create(sensor=self.nitrogen, value=15)

    def test_doser_stands_on_its_valve(self, publish):
        self.assertEqual((self.doser.sector, self.doser.offset_x), (self.sector, self.valve.offset_x))
        self.valve.offset_x = 60
        self.valve.save()
        self.doser.refresh_from_db()
        self.assertEqual(self.doser.offset_x, 60)

    def test_fertilizing_starts_valve_too(self, publish):
        command = start_fertilizing(self.doser, 10)
        valve_command = self.valve.active_command
        self.assertTrue(valve_command.with_fertilizer)
        self.assertEqual((command.sensor, command.start_value), (self.nitrogen, 15))

    def test_running_valve_is_reused(self, publish):
        ActuatorCommand.objects.create(actuator=self.valve, duration=30, status='RUNNING')
        start_fertilizing(self.doser, 10)
        self.assertEqual(self.valve.commands.count(), 1)

    def test_stopping_doser_stops_its_irrigation(self, publish):
        start_fertilizing(self.doser, 10)
        stop_actuator(self.doser)
        self.assertEqual(self.valve.active_command.stop_reason, ActuatorCommand.StopReason.OPERATOR)

    def test_valve_finished_stops_doser(self, publish):
        start_fertilizing(self.doser, 10)
        valve_command = self.valve.active_command
        handle_status(*status(valve_command, 'started'))
        handle_status(*status(valve_command, 'finished'))
        self.assertEqual(self.doser.active_command.stop_reason, ActuatorCommand.StopReason.VALVE_STOPPED)

    def test_low_nitrogen_does_not_start_doser_automatically(self, publish):
        Actuator.objects.filter(pk=self.doser.pk).update(mode='AUTOMATIC')
        regulate(Measurement.objects.create(sensor=self.nitrogen, value=5))
        self.assertFalse(ActuatorCommand.objects.exists())

    def test_high_humidity_asks_for_confirmation(self, publish):
        Measurement.objects.create(sensor=self.humidity, value=80)
        self.client.force_login(create_operator())
        response = self.client.post(f'/actuators/{self.doser.pk}/start', {'duration': 5})
        self.assertEqual(response.status_code, 409)
        self.assertIn('вище норми 70', response.json()['confirm'])

        response = self.client.post(f'/actuators/{self.doser.pk}/start', {'duration': 5, 'confirm_humidity': 'true'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ActuatorCommand.objects.count(), 2)

    def test_state_shows_nitrogen_advice(self, publish):
        self.client.force_login(create_operator())
        actuators = {a['serial']: a for a in self.client.get('/actuators/state').json()['actuators']}
        self.assertIn('Рекомендовано внести добрива', actuators['AC-NIT-1']['advice'])
        self.assertEqual(actuators['AC-IRR-1']['doser_id'], self.doser.pk)


class DoserFormTest(TestCase):
    def setUp(self):
        self.sector = create_sector()
        self.valve = create_actuator('AC-IRR-1', 'IRRIGATION', sector=self.sector)

    def test_doser_takes_place_of_valve_and_is_manual(self):
        data = actuator_form_data(self.sector, type='FERTILIZING', serial_number='AC-NIT-1', mode='AUTOMATIC',
                                  valve=self.valve.pk, offset_x='', offset_y='')
        data['sector'] = ''
        form = ActuatorForm(data=data)
        self.assertTrue(form.is_valid(), form.errors)
        doser = form.save()
        self.assertEqual((doser.mode, doser.sector, doser.offset_y), ('MANUAL', self.sector, self.valve.offset_y))

    def test_doser_needs_valve_and_valve_needs_place(self):
        form = ActuatorForm(data=actuator_form_data(self.sector, type='FERTILIZING', serial_number='AC-NIT-1'))
        self.assertIn('valve', form.errors)

        form = ActuatorForm(data=actuator_form_data(self.sector, serial_number='AC-IRR-2', offset_x=''))
        self.assertIn('offset_x', form.errors)

    def test_valve_with_doser_keeps_its_type(self):
        create_actuator('AC-NIT-1', 'FERTILIZING', valve=self.valve)
        data = actuator_form_data(self.sector, type='FERTILIZING', serial_number='AC-IRR-1', valve='')
        self.assertIn('type', ActuatorForm(data=data, instance=self.valve).errors)
