from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseRedirect
from django.shortcuts import redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import ListView, CreateView, UpdateView, DeleteView, View
from farm_monitoring.forms import SensorCreateForm, SensorUpdateForm
from farm_monitoring.mixins import AdminRequiredMixin
from farm_monitoring.models import Sensor
from farm_monitoring.services.storage import bring_back_from_storage, put_into_storage, storage_message
from farm_monitoring.views.sectors import get_annotated_sectors


class SensorListView(LoginRequiredMixin, ListView):
    queryset = Sensor.objects.filter(archived=False)
    template_name = 'sensor_list.html'
    context_object_name = 'sensors'
    paginate_by = 10

    def get_queryset(self):
        queryset = Sensor.objects.filter(archived=False).order_by('pk')
        selected_type = self.request.GET.get('type', None)
        if selected_type:
            queryset = queryset.filter(type=selected_type)

        search_query = self.request.GET.get('q', None)
        if search_query:
            queryset = queryset.filter(serial_number__icontains=search_query)

        active_only = self.request.GET.get('active_only', None)
        if active_only == 'true':
            queryset = queryset.filter(is_active=True)

        return queryset

    def get_context_data(self, **kwargs):
        context = super(SensorListView, self).get_context_data(**kwargs)
        context['types'] = Sensor.Type.choices
        context['selected_type'] = self.request.GET.get('type', None)

        query_params = self.request.GET.copy()
        if 'page' in query_params:
            del query_params['page']
        context['query_string'] = query_params.urlencode()
        page = context.get('page_obj')
        if page:
            context['custom_page_range'] = page.paginator.get_elided_page_range(
                page.number, on_each_side=2, on_ends=1
            )

        return context

class SensorCreateView(AdminRequiredMixin, CreateView):
    template_name = 'sensor_create_update.html'
    model = Sensor
    form_class = SensorCreateForm
    success_url = reverse_lazy("sensors")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['sectors'] = get_annotated_sectors()
        return context

class SensorUpdateView(AdminRequiredMixin, UpdateView):
    template_name = 'sensor_create_update.html'
    queryset = Sensor.objects.filter(archived=False)
    form_class = SensorUpdateForm
    success_url = reverse_lazy("sensors")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['sectors'] = get_annotated_sectors()
        return context

class SensorDeleteView(AdminRequiredMixin, DeleteView):
    model = Sensor
    success_url = reverse_lazy("sensors")

    def form_valid(self, form):
        success_url = self.get_success_url()
        self.object.archived = True
        self.object.is_active = False
        self.object.save()
        return HttpResponseRedirect(success_url)


class SensorStorageView(AdminRequiredMixin, View):
    def post(self, request, pk=None):
        sensors = Sensor.objects.filter(archived=False)
        if pk is not None:
            sensors = sensors.filter(pk=pk)
        elif request.POST.get('type'):
            sensors = sensors.filter(type=request.POST['type'])

        action = request.POST.get('action')
        if action == 'store':
            count = put_into_storage(sensors)
        else:
            count = bring_back_from_storage(sensors)
        messages.success(request, storage_message(action, count, 'сенсорів'))

        url = reverse('sensors')
        if request.POST.get('type'):
            url += '?type=' + request.POST['type']
        return redirect(url)


class SensorRepairView(AdminRequiredMixin, View):
    def post(self, request, pk):
        sensor = Sensor.objects.filter(pk=pk, archived=False, status=Sensor.Status.FAULTY).first()
        if sensor is not None:
            sensor.status = Sensor.Status.OFFLINE
            sensor.fault_reason = ''
            sensor.save(update_fields=['status', 'fault_reason'])
            messages.success(request, f"Сенсор {sensor} повернуто в роботу. "
                                      f"Він стане активним після наступного вимірювання.")
        return redirect(request.META.get('HTTP_REFERER') or reverse('sensors'))


class SensorCalibrationView(AdminRequiredMixin, View):
    def post(self, request, pk=None):
        sensors = Sensor.objects.filter(archived=False, type__in=Sensor.CALIBRATION_DAYS)
        if pk is not None:
            sensors = sensors.filter(pk=pk)
        elif request.POST.get('type'):
            sensors = sensors.filter(type=request.POST['type'])
        count = sensors.exclude(status=Sensor.Status.STORAGE).update(calibrated_at=timezone.localdate())
        messages.success(request, f"Відкалібровано сьогодні: {count} сенсорів.")
        return redirect(request.META.get('HTTP_REFERER') or reverse('sensors'))
