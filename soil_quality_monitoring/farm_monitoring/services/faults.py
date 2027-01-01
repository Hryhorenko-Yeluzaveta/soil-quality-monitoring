from datetime import timedelta

from django.db.models import Count, Max, Min
from django.utils import timezone

from farm_monitoring.models import Sensor


def is_impossible(sensor, value):
    low, high = Sensor.PHYSICAL_LIMITS[sensor.type]
    return not low <= value <= high


def is_stuck(sensor):
    since = timezone.now() - timedelta(hours=Sensor.STUCK_HOURS[sensor.type])
    rows = sensor.measurements.filter(timestamp__gte=since).aggregate(
        first=Min('timestamp'), low=Min('value'), high=Max('value'), count=Count('id'))
    if rows['count'] < 4 or rows['first'] > since + timedelta(hours=1):
        return False
    return rows['low'] == rows['high']
