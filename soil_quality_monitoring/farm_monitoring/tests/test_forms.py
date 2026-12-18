import json

from django.test import TestCase

from farm_monitoring.forms import CropCreateForm, CropUpdateForm, SectorCreateForm, SensorCreateForm, UserForm
from farm_monitoring.tests.utils import SQUARE, create_crop, create_sector, create_sensor, crop_form_data


class CropFormTest(TestCase):
    def test_valid_form(self):
        form = CropCreateForm(data=crop_form_data())
        self.assertTrue(form.is_valid())

    def test_min_bigger_than_max(self):
        form = CropCreateForm(data=crop_form_data(min_ph=8, max_ph=6))
        self.assertFalse(form.is_valid())
        self.assertIn('min_ph', form.errors)

    def test_duplicate_name(self):
        create_crop(name='Томати')
        form = CropCreateForm(data=crop_form_data(name='томати'))
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)

    def test_update_form_checks_ranges_too(self):
        crop = create_crop()
        form = CropUpdateForm(data=crop_form_data(min_temperature=40, max_temperature=10), instance=crop)
        self.assertFalse(form.is_valid())


class SensorFormTest(TestCase):
    def setUp(self):
        self.sector = create_sector()

    def get_data(self, **changes):
        data = {
            'type': 'HUM',
            'sector': self.sector.id,
            'serial_number': 'SN-HUM-1',
            'offset_x': 25,
            'offset_y': 25,
            'is_active': True,
        }
        data.update(changes)
        return data

    def test_sensor_inside_sector(self):
        form = SensorCreateForm(data=self.get_data())
        self.assertTrue(form.is_valid())

    def test_sensor_outside_sector(self):
        form = SensorCreateForm(data=self.get_data(offset_x=80, offset_y=80))
        self.assertFalse(form.is_valid())

    def test_active_sensor_needs_sector(self):
        form = SensorCreateForm(data=self.get_data(sector=''))
        self.assertFalse(form.is_valid())
        self.assertIn('is_active', form.errors)

    def test_duplicate_serial(self):
        create_sensor(serial='SN-HUM-1')
        form = SensorCreateForm(data=self.get_data())
        self.assertFalse(form.is_valid())
        self.assertIn('serial_number', form.errors)


class SectorFormTest(TestCase):
    def get_data(self, coords, name='Новий сектор'):
        return {'name': name, 'crop': '', 'polygon_coords': json.dumps(coords)}

    def test_valid_sector(self):
        form = SectorCreateForm(data=self.get_data(SQUARE))
        self.assertTrue(form.is_valid())

    def test_less_than_three_points(self):
        form = SectorCreateForm(data=self.get_data([[10, 10], [20, 20]]))
        self.assertFalse(form.is_valid())

    def test_self_intersecting_polygon(self):
        bowtie = [[10, 10], [40, 40], [40, 10], [10, 40]]
        form = SectorCreateForm(data=self.get_data(bowtie))
        self.assertFalse(form.is_valid())

    def test_overlapping_sectors(self):
        create_sector(coords=SQUARE)
        overlapping = [[30, 30], [60, 30], [60, 60], [30, 60]]
        form = SectorCreateForm(data=self.get_data(overlapping))
        self.assertFalse(form.is_valid())

    def test_neighbour_sectors_can_touch(self):
        create_sector(coords=SQUARE)
        neighbour = [[40, 10], [70, 10], [70, 40], [40, 40]]
        form = SectorCreateForm(data=self.get_data(neighbour))
        self.assertTrue(form.is_valid())


class UserFormTest(TestCase):
    def test_passwords_do_not_match(self):
        form = UserForm(data={
            'username': 'ivan',
            'password': 'Password123!',
            'password_confirm': 'Other123!',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('password_confirm', form.errors)
