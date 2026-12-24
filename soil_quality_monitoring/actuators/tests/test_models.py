from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from actuators.models import ActuatorCommand
from actuators.tests.utils import create_actuator


class ActuatorCommandTest(TestCase):
    def setUp(self):
        self.actuator = create_actuator()
        self.command = ActuatorCommand.objects.create(
            actuator=self.actuator, duration=10, status=ActuatorCommand.Status.RUNNING
        )

    def test_second_active_command_is_impossible(self):
        self.assertTrue(self.actuator.is_running)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ActuatorCommand.objects.create(actuator=self.actuator, duration=5)

    def test_new_command_after_finished_one(self):
        self.command.status = ActuatorCommand.Status.SUCCESS
        self.command.save()
        self.assertFalse(self.actuator.is_running)
        ActuatorCommand.objects.create(actuator=self.actuator, duration=5)
        self.assertEqual(self.actuator.commands.count(), 2)

    def test_worked_minutes(self):
        self.assertIsNone(self.command.worked_minutes)
        self.command.executed_at = timezone.now()
        self.command.finished_at = self.command.executed_at + timedelta(minutes=4, seconds=10)
        self.assertEqual(self.command.worked_minutes, 4)

    def test_amount_is_counted_when_finished(self):
        self.actuator.flow_rate = 20
        self.actuator.save()
        self.command.executed_at = timezone.now()
        self.command.finished_at = self.command.executed_at + timedelta(minutes=3)
        self.command.status = ActuatorCommand.Status.SUCCESS
        self.command.save()
        self.assertEqual(self.command.amount, 60)

        self.actuator.flow_rate = 50
        self.actuator.save()
        self.command.save()
        self.assertEqual(self.command.amount, 60)

    def test_amount_is_limited_by_duration(self):
        self.command.executed_at = timezone.now() - timedelta(minutes=40)
        self.command.finished_at = timezone.now()
        self.command.save()
        self.assertEqual(self.command.amount, 10 * self.actuator.flow_rate)

    def test_not_started_command_spends_nothing(self):
        self.command.finished_at = timezone.now()
        self.command.save()
        self.assertEqual(self.command.amount, 0)
