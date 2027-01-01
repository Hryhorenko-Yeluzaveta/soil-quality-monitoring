from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from actuators.models import Actuator, ActuatorCommand
from actuators.services import ActuatorError, start_actuator
from actuators.tests.utils import create_actuator
from farm_monitoring.models import Sensor
from farm_monitoring.services.mqtt_ingest import IngestError, ingest_measurement
from farm_monitoring.tests.utils import create_admin, create_operator, create_sensor
from process_control.monitoring import check_devices


@override_settings(GOOGLE_MAPS_API_KEY='')
class WinterStorageTest(TestCase):
    def setUp(self):
        self.client.force_login(create_admin())
        self.ph = create_sensor('SN-PH-1', 'PH')
        self.humidity = create_sensor('SN-HUM-1', 'HUM')

    def test_store_sensors_of_one_type_and_bring_back(self):
        response = self.client.post('/sensors/storage', {'action': 'store', 'type': 'PH'})
        self.assertRedirects(response, '/sensors/?type=PH')
        self.ph.refresh_from_db()
        self.humidity.refresh_from_db()
        self.assertEqual(self.ph.status, Sensor.Status.STORAGE)
        self.assertEqual(self.humidity.status, Sensor.Status.ONLINE)

        self.client.post(f'/sensors/storage/{self.ph.pk}', {'action': 'return'})
        self.ph.refresh_from_db()
        self.assertEqual(self.ph.status, Sensor.Status.OFFLINE)

    def test_stored_sensor_is_ignored_everywhere(self):
        Sensor.objects.filter(pk=self.ph.pk).update(status=Sensor.Status.STORAGE,
                                                    last_seen_at=timezone.now() - timedelta(days=1))
        with self.assertRaises(IngestError):
            ingest_measurement('farm/sensors/SN-PH-1/measurement', b'{"value": 6.5}')

        check_devices()
        self.ph.refresh_from_db()
        self.assertEqual(self.ph.status, Sensor.Status.STORAGE)

        self.ph.mark_seen()
        self.assertEqual(self.ph.status, Sensor.Status.STORAGE)

    def test_only_admin_can_change_storage(self):
        self.client.force_login(create_operator())
        self.client.post('/sensors/storage', {'action': 'store'})
        self.assertFalse(Sensor.objects.filter(status=Sensor.Status.STORAGE).exists())


@patch('actuators.services.mqtt_publish.single')
class ActuatorStorageTest(TestCase):
    def setUp(self):
        self.client.force_login(create_admin())
        self.idle = create_actuator('AC-1', status='ONLINE')
        self.busy = create_actuator('AC-2', status='ONLINE')
        self.faulty = create_actuator('AC-3', status='FAULTY')
        ActuatorCommand.objects.create(actuator=self.busy, duration=10, status=ActuatorCommand.Status.RUNNING)

    def test_running_and_faulty_actuators_are_skipped(self, publish):
        self.client.post('/actuators/storage', {'action': 'store'})
        statuses = dict(Actuator.objects.values_list('serial_number', 'status'))
        self.assertEqual(statuses, {'AC-1': 'STORAGE', 'AC-2': 'ONLINE', 'AC-3': 'FAULTY'})

    def test_stored_actuator_cannot_start(self, publish):
        self.client.post(f'/actuators/{self.idle.pk}/storage', {'action': 'store'})
        self.idle.refresh_from_db()
        with self.assertRaisesMessage(ActuatorError, 'на зимовому зберіганні'):
            start_actuator(self.idle, 5)
        publish.assert_not_called()
