from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import OuterRef, Subquery, Prefetch
from django.http import HttpResponseRedirect, JsonResponse
from django.urls import reverse_lazy
from django.views.generic import CreateView, UpdateView, ListView, DeleteView

from farm_monitoring.forms import SectorCreateForm, SectorUpdateForm
from farm_monitoring.mixins import AdminRequiredMixin
from farm_monitoring.models import Sector, Measurement, Sensor


def get_annotated_sectors():
    latest_measurement_subquery = Measurement.objects.filter(
        sensor=OuterRef('pk')
    ).order_by('-timestamp').values('value')[:1]

    active_sensors_with_latest_data = Sensor.objects.filter(
        is_active=True,
        archived=False
    ).annotate(
        latest_value=Subquery(latest_measurement_subquery)
    )

    qs = Sector.objects.filter(archived=False).select_related('crop').prefetch_related(
        Prefetch('sensors', queryset=active_sensors_with_latest_data), 'actuators'
    )

    sectors = list(qs)

    UNITS_MAPPING = {
        'TEMP': '°C', 'HUM': '%', 'PH': 'pH', 'NIT': 'мг/кг'
    }

    for sector in sectors:
        sector.is_critical = False
        crop = sector.crop
        devices = [(d.offset_x, d.offset_y) for d in [*sector.sensors.all(), *sector.actuators.all()] if not d.archived]
        sector.label_x, sector.label_y = sector.label_point(devices)

        for sensor in sector.sensors.all():
            sensor.is_critical = False
            sensor.unit = UNITS_MAPPING.get(sensor.type, '')
            sensor.is_online = sensor.status == Sensor.Status.ONLINE
            val = sensor.latest_value

            if val is None or not crop or not sensor.is_online:
                continue

            low, high = crop.get_norm(sensor.type)
            if val < low or val > high:
                sensor.is_critical = True

            if sensor.is_critical:
                sector.is_critical = True

    return sectors

@login_required
def api_realtime_measurements(request):
    sectors = get_annotated_sectors()

    response_data = []

    for sector in sectors:
        sensors_info_list = [
            {
                "serial": sensor.serial_number,
                "type": sensor.get_type_display(),
                "latest_value": sensor.latest_value if sensor.latest_value is not None else '—',
                "unit": sensor.unit,
                "is_critical": sensor.is_critical,
                "is_active": sensor.is_active,
                "is_online": sensor.is_online,
                "status_display": sensor.get_status_display(),
                "calibration_overdue": sensor.calibration_overdue,
                "is_faulty": sensor.status == Sensor.Status.FAULTY,
                "fault_reason": sensor.fault_reason,
            }
            for sensor in sector.sensors.all()
        ]

        response_data.append({
            'id': sector.id,
            'is_critical': sector.is_critical,
            'status_text': 'Критичний' if sector.is_critical else 'В нормі',
            'polygon_coords': sector.polygon_coords,
            'sensors_info': sensors_info_list
        })

    return JsonResponse({'sectors': response_data})

class SectorListView(LoginRequiredMixin, ListView):
    template_name = 'dashboard.html'
    context_object_name = 'sectors'

    def get_queryset(self):
        return get_annotated_sectors()


class SectorCreateView(AdminRequiredMixin, CreateView):
    template_name = 'sector_create_update.html'
    model = Sector
    form_class = SectorCreateForm
    success_url = reverse_lazy("dashboard")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['sectors'] = get_annotated_sectors()
        return context


class SectorUpdateView(AdminRequiredMixin, UpdateView):
    template_name = 'sector_create_update.html'
    queryset = Sector.objects.filter(archived=False)
    form_class = SectorUpdateForm
    success_url = reverse_lazy("dashboard")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['sectors'] = [s for s in get_annotated_sectors() if s.pk != self.object.pk]
        return context


class SectorDeleteView(AdminRequiredMixin, DeleteView):
    model = Sector
    success_url = reverse_lazy("dashboard")

    def form_valid(self, form):
        success_url = self.get_success_url()
        sector = self.get_object()

        if any(actuator.active_command for actuator in sector.actuators.all()):
            messages.error(self.request, "У секторі працює актуатор. Зупиніть його перед видаленням.")
            return HttpResponseRedirect(success_url)

        sector.archived = True
        sector.save()
        sector.sensors.update(is_active=False, sector=None, offset_y=0, offset_x=0)
        sector.actuators.update(mode='MANUAL', sector=None, offset_y=0, offset_x=0)
        return HttpResponseRedirect(success_url)
