import json

from django.test import TestCase, override_settings

from farm_monitoring.models import Crop, Sector, Sensor, User
from farm_monitoring.tests.utils import (
    PASSWORD, SQUARE, create_admin, create_crop, create_employee, create_sector, create_sensor, crop_form_data,
)


@override_settings(GOOGLE_MAPS_API_KEY='')
class AccessTest(TestCase):
    def test_anonymous_redirected_to_login(self):
        response = self.client.get('/dashboard/')
        self.assertRedirects(response, '/login/?next=/dashboard/')

    def test_employee_can_open_dashboard(self):
        self.client.force_login(create_employee())
        response = self.client.get('/dashboard/')
        self.assertEqual(response.status_code, 200)

    def test_employee_cannot_create_sector(self):
        self.client.force_login(create_employee())
        response = self.client.get('/sectors/create')
        self.assertEqual(response.status_code, 403)

    def test_employee_cannot_delete_sensor(self):
        sensor = create_sensor()
        self.client.force_login(create_employee())
        response = self.client.post(f'/sensors/delete/{sensor.id}')
        self.assertEqual(response.status_code, 403)
        sensor.refresh_from_db()
        self.assertFalse(sensor.archived)

    def test_admin_can_open_users_page(self):
        self.client.force_login(create_admin())
        response = self.client.get('/users/')
        self.assertEqual(response.status_code, 200)

    def test_login(self):
        create_employee(username='olena')
        response = self.client.post('/login/', {'username': 'olena', 'password': PASSWORD})
        self.assertRedirects(response, '/dashboard/')


@override_settings(GOOGLE_MAPS_API_KEY='')
class AdminActionsTest(TestCase):
    def setUp(self):
        self.admin = create_admin()
        self.client.force_login(self.admin)

    def test_create_crop(self):
        response = self.client.post('/crops/create', crop_form_data(name='Огірки'))
        self.assertRedirects(response, '/crops/')
        self.assertTrue(Crop.objects.filter(name='Огірки').exists())

    def test_delete_crop_moves_it_to_archive(self):
        crop = create_crop()
        self.client.post(f'/crops/delete/{crop.id}')
        crop.refresh_from_db()
        self.assertTrue(crop.archived)

    def test_create_sector(self):
        response = self.client.post('/sectors/create', {
            'name': 'Північний',
            'crop': '',
            'polygon_coords': json.dumps(SQUARE),
        })
        self.assertRedirects(response, '/dashboard/')
        self.assertTrue(Sector.objects.filter(name='Північний').exists())

    def test_delete_sector_turns_off_its_sensors(self):
        sector = create_sector()
        sensor = create_sensor(sector=sector)
        self.client.post(f'/sectors/delete/{sector.id}')
        sector.refresh_from_db()
        sensor.refresh_from_db()
        self.assertTrue(sector.archived)
        self.assertIsNone(sensor.sector)
        self.assertFalse(sensor.is_active)

    def test_create_sensor(self):
        sector = create_sector()
        response = self.client.post('/sensors/create', {
            'type': 'PH',
            'sector': sector.id,
            'serial_number': 'SN-PH-1',
            'offset_x': 20,
            'offset_y': 30,
            'is_active': True,
        })
        self.assertRedirects(response, '/sensors/')
        self.assertTrue(Sensor.objects.filter(serial_number='SN-PH-1').exists())

    def test_sensor_list_filter_by_type(self):
        create_sensor(serial='SN-TEMP-1', sensor_type='TEMP')
        create_sensor(serial='SN-HUM-1', sensor_type='HUM')
        response = self.client.get('/sensors/?type=HUM')
        serials = [sensor.serial_number for sensor in response.context['sensors']]
        self.assertEqual(serials, ['SN-HUM-1'])

    def test_create_user(self):
        self.client.post('/users/create/', {
            'username': 'ivan',
            'role': 'OPERATOR',
            'password': PASSWORD,
            'password_confirm': PASSWORD,
        })
        user = User.objects.get(username='ivan')
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(user.role, User.ROLE_OPERATOR)

    def test_admin_cannot_change_own_role(self):
        self.client.post(f'/users/update/{self.admin.id}', {
            'username': 'new_name',
            'role': 'EMPLOYEE',
        })
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.username, 'new_name')
        self.assertEqual(self.admin.role, User.ROLE_ADMIN)

    def test_admin_cannot_delete_himself(self):
        self.client.post(f'/users/delete/{self.admin.id}')
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
