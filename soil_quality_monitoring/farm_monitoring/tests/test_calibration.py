from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from farm_monitoring.forms import SensorUpdateForm
from farm_monitoring.tests.utils import create_admin, create_sector, create_sensor


def days_ago(days):
    return timezone.localdate() - timedelta(days=days)


class CalibrationTest(TestCase):
    def test_reminder_depends_on_sensor_type(self):
        self.assertTrue(create_sensor('SN-PH-1', 'PH').calibration_overdue)
        self.assertTrue(create_sensor('SN-PH-2', 'PH', calibrated_at=days_ago(90)).calibration_overdue)
        self.assertFalse(create_sensor('SN-NIT-1', 'NIT', calibrated_at=days_ago(90)).calibration_overdue)
        self.assertFalse(create_sensor('SN-TEMP-1', 'TEMP').calibration_overdue)
        self.assertFalse(create_sensor('SN-PH-3', 'PH', status='STORAGE').calibration_overdue)

    def test_admin_marks_sensors_calibrated(self):
        first = create_sensor('SN-PH-1', 'PH')
        second = create_sensor('SN-PH-2', 'PH')
        stored = create_sensor('SN-PH-3', 'PH', status='STORAGE')
        self.client.force_login(create_admin())

        self.client.post(f'/sensors/calibration/{first.pk}')
        first.refresh_from_db()
        self.assertEqual(first.calibrated_at, timezone.localdate())

        self.client.post('/sensors/calibration', {'type': 'PH'})
        second.refresh_from_db()
        stored.refresh_from_db()
        self.assertFalse(second.calibration_overdue)
        self.assertIsNone(stored.calibrated_at)

    def test_calibration_date_cannot_be_in_future(self):
        sector = create_sector()
        sensor = create_sensor('SN-PH-1', 'PH', sector=sector)
        data = {'type': 'PH', 'sector': sector.pk, 'serial_number': 'SN-PH-1', 'offset_x': 25, 'offset_y': 25,
                'is_active': True, 'calibrated_at': timezone.localdate() + timedelta(days=1)}
        self.assertIn('calibrated_at', SensorUpdateForm(data=data, instance=sensor).errors)
