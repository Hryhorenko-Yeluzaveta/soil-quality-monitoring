import hmac
import os

from django.http import JsonResponse

from farm_monitoring.models import Measurement, Sensor


def _has_valid_api_key(request) -> bool:
    expected = os.getenv('IOT_API_KEY') or ''
    provided = request.headers.get('X-API-Key') or ''
    if not expected:
        return False
    return hmac.compare_digest(provided.encode(), expected.encode())


def get_active_sensors(request):
    if not _has_valid_api_key(request):
        return JsonResponse({"error": "Unauthorized device"}, status=403)

    sensors = Sensor.objects.filter(is_active=True, archived=False)
    if not sensors:
        return JsonResponse({"message": "There are no sensors yet"}, status=404)
    data = []
    for s in sensors:
        last_measurement = Measurement.objects.filter(sensor=s).order_by('-timestamp').first()
        if last_measurement:
            data.append({
                'serial_number': s.serial_number,
                'type': s.type,
                'last_value': last_measurement.value,
            })
        else:
            data.append({
                'serial_number': s.serial_number,
                'type': s.type,
                'last_value': None,
            })
    return JsonResponse({'sensors': data}, status=200)
