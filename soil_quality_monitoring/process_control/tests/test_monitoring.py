from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from actuators.models import Actuator, ActuatorCommand
from actuators.services import handle_status
from actuators.tests.utils import create_actuator
from farm_monitoring.models import Sensor
from farm_monitoring.tests.utils import create_sensor
from process_control.monitoring import check_devices


def minutes_ago(minutes):
    return timezone.now() - timedelta(minutes=minutes)


class CheckDevicesTest(TestCase):
    def setUp(self):
        self.actuator = create_actuator(serial='AC-1', status='ONLINE', last_seen_at=timezone.now())

    def create_command(self, **kwargs):
        command = ActuatorCommand.objects.create(actuator=self.actuator, duration=10, **kwargs)
        ActuatorCommand.objects.filter(pk=command.pk).update(created_at=minutes_ago(2))
        return command

    def test_unconfirmed_command_fails(self):
        command = self.create_command()
        check_devices()
        command.refresh_from_db()
        self.assertEqual(command.status, ActuatorCommand.Status.FAILED)
        self.assertEqual(command.stop_reason, ActuatorCommand.StopReason.NO_ACK)

    def test_overdue_command_fails(self):
        on_time = self.create_command(status='RUNNING', executed_at=minutes_ago(11))
        check_devices()
        on_time.refresh_from_db()
        self.assertEqual(on_time.status, ActuatorCommand.Status.RUNNING)  # ще в межах запасу

        ActuatorCommand.objects.filter(pk=on_time.pk).update(executed_at=minutes_ago(13))
        check_devices()
        on_time.refresh_from_db()
        self.assertEqual(on_time.stop_reason, ActuatorCommand.StopReason.CONNECTION_LOST)

    def test_silent_devices_go_offline(self):
        sensor = create_sensor(last_seen_at=minutes_ago(46))
        quiet_sensor = create_sensor('SN-TEMP-2', status='ONLINE', last_seen_at=minutes_ago(20))
        faulty = create_actuator(serial='AC-2', status='FAULTY', last_seen_at=minutes_ago(30))
        Actuator.objects.filter(pk=self.actuator.pk).update(last_seen_at=minutes_ago(20))
        command = self.create_command(status='RUNNING', executed_at=timezone.now())

        check_devices()
        sensor.refresh_from_db()
        quiet_sensor.refresh_from_db()
        self.actuator.refresh_from_db()
        faulty.refresh_from_db()
        command.refresh_from_db()
        self.assertEqual(sensor.status, Sensor.Status.OFFLINE)
        self.assertEqual(quiet_sensor.status, Sensor.Status.ONLINE)
        self.assertEqual(self.actuator.status, Actuator.Status.OFFLINE)
        self.assertEqual(faulty.status, Actuator.Status.FAULTY)
        self.assertEqual(command.stop_reason, ActuatorCommand.StopReason.CONNECTION_LOST)

    @patch('actuators.services.mqtt_publish.single')
    def test_late_confirmation_turns_actuator_off(self, publish):
        command = self.create_command()
        check_devices()
        handle_status('farm/actuators/AC-1/status', f'{{"command_id": {command.pk}, "state": "started"}}')
        self.assertIn('"action": "OFF"', publish.call_args.args[1])
