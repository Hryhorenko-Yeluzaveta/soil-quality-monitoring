from actuators.models import Actuator


def actuator_form_data(sector, **changes):
    data = {
        'type': 'IRRIGATION',
        'sector': sector.id,
        'serial_number': 'AC-1',
        'mode': 'MANUAL',
        'max_duration': 30,
        'flow_rate': 20,
        'offset_x': 25,
        'offset_y': 25,
    }
    data.update(changes)
    return data


def create_actuator(serial='AC-1', actuator_type='IRRIGATION', sector=None, **kwargs):
    return Actuator.objects.create(
        serial_number=serial,
        type=actuator_type,
        sector=sector,
        offset_x=25,
        offset_y=25,
        **kwargs
    )
