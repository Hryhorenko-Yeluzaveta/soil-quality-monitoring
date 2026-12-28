from farm_monitoring.models import Crop, Sector, Sensor, User

PASSWORD = 'TestPass123!'

SQUARE = [[10, 10], [40, 10], [40, 40], [10, 40]]


def create_admin(username='admin'):
    return User.objects.create_user(username=username, password=PASSWORD, role=User.ROLE_ADMIN)


def create_operator(username='operator'):
    return User.objects.create_user(username=username, password=PASSWORD, role=User.ROLE_OPERATOR)


def create_employee(username='worker'):
    return User.objects.create_user(username=username, password=PASSWORD)


def crop_form_data(**changes):
    data = {
        'category': 'Vegetables',
        'name': 'Томати',
        'min_humidity': 40, 'max_humidity': 70,
        'min_temperature': 15, 'max_temperature': 30,
        'min_ph': 6, 'max_ph': 7,
        'min_nitrogen': 20, 'max_nitrogen': 60,
        'sowing_month': 5, 'harvest_month': 9,
    }
    data.update(changes)
    return data


def create_crop(**changes):
    return Crop.objects.create(**crop_form_data(**changes))


def create_sector(name='Сектор 1', coords=SQUARE, crop=None, **kwargs):
    return Sector.objects.create(name=name, polygon_coords=coords, crop=crop, **kwargs)


def create_sensor(serial='SN-TEMP-1', sensor_type='TEMP', sector=None, status='ONLINE', **kwargs):
    return Sensor.objects.create(
        serial_number=serial,
        type=sensor_type,
        sector=sector,
        status=status,
        offset_x=25,
        offset_y=25,
        **kwargs
    )
