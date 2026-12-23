import json
from unittest.mock import patch

import paho.mqtt
from django.test import TestCase, override_settings

from actuators.models import ActuatorCommand
from actuators.services import ActuatorError, handle_status, start_actuator, stop_actuator
from actuators.tests.utils import create_actuator

STATUS_TOPIC = 'farm/actuators/AC-1/status'


def status(command_id, state):
    return json.dumps({'command_id': command_id, 'state': state})


@patch('actuators.services.mqtt_publish.single')
class ActuatorExchangeTest(TestCase):
    def setUp(self):
        self.actuator = create_actuator(serial='AC-1', status='ONLINE')

    def test_start_sends_command_in_seconds(self, publish):
        command = start_actuator(self.actuator, duration=10)
        self.assertEqual(command.status, ActuatorCommand.Status.PENDING)
        topic, payload = publish.call_args.args
        self.assertEqual(topic, 'farm/actuators/AC-1/command')
        self.assertEqual(json.loads(payload), {'command_id': command.pk, 'action': 'ON', 'duration': 600})

    @override_settings(MQTT_USERNAME='site', MQTT_PASSWORD='secret')
    def test_command_is_sent_with_login(self, publish):
        start_actuator(self.actuator, duration=10)
        self.assertEqual(publish.call_args.kwargs['auth'], {'username': 'site', 'password': 'secret'})

    def test_broker_rejects_login(self, publish):
        publish.side_effect = paho.mqtt.MQTTException('Not authorized')
        with self.assertRaises(ActuatorError):
            start_actuator(self.actuator, duration=10)
        self.assertEqual(ActuatorCommand.objects.count(), 0)

    def test_broker_is_unavailable(self, publish):
        publish.side_effect = ConnectionRefusedError
        with self.assertRaises(ActuatorError):
            start_actuator(self.actuator, duration=10)
        self.assertEqual(ActuatorCommand.objects.count(), 0)

    def test_offline_actuator_cannot_start(self, publish):
        self.actuator.status = 'OFFLINE'
        self.actuator.save()
        with self.assertRaises(ActuatorError):
            start_actuator(self.actuator, duration=10)
        publish.assert_not_called()

    def test_command_runs_and_finishes(self, publish):
        command = start_actuator(self.actuator, duration=10)

        handle_status(STATUS_TOPIC, status(command.pk, 'started'))
        handle_status(STATUS_TOPIC, status(command.pk, 'started'))  # повтор не заважає
        command.refresh_from_db()
        self.assertEqual(command.status, ActuatorCommand.Status.RUNNING)
        self.assertIsNotNone(command.executed_at)

        handle_status(STATUS_TOPIC, status(command.pk, 'finished'))
        command.refresh_from_db()
        self.assertEqual(command.status, ActuatorCommand.Status.SUCCESS)
        self.assertEqual(command.stop_reason, ActuatorCommand.StopReason.MAX_DURATION)

    def test_operator_stops_actuator(self, publish):
        command = start_actuator(self.actuator, duration=10)
        handle_status(STATUS_TOPIC, status(command.pk, 'started'))

        stop_actuator(self.actuator)
        self.assertEqual(json.loads(publish.call_args.args[1]), {'command_id': command.pk, 'action': 'OFF'})

        handle_status(STATUS_TOPIC, status(command.pk, 'stopped'))
        command.refresh_from_db()
        self.assertEqual(command.status, ActuatorCommand.Status.CANCELLED)
        self.assertFalse(self.actuator.is_running)
