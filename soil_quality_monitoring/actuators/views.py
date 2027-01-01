from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, ListView, UpdateView, View

from actuators.forms import ActuatorForm
from actuators.models import Actuator, ActuatorCommand
from actuators.services import (ActuatorError, humidity_too_high, latest_value, start_actuator, start_fertilizing,
                                stop_actuator)
from farm_monitoring.mixins import AdminRequiredMixin
from farm_monitoring.services.storage import bring_back_from_storage, put_into_storage, storage_message
from farm_monitoring.views.api import has_valid_api_key
from farm_monitoring.views.sectors import get_annotated_sectors


class ActuatorListView(LoginRequiredMixin, ListView):
    template_name = 'actuator_list.html'
    context_object_name = 'actuators'
    paginate_by = 10

    def get_queryset(self):
        queryset = Actuator.objects.filter(archived=False).select_related('sector__crop', 'valve').order_by('pk')

        selected_type = self.request.GET.get('type')
        if selected_type:
            queryset = queryset.filter(type=selected_type)

        search_query = self.request.GET.get('q')
        if search_query:
            queryset = queryset.filter(serial_number__icontains=search_query)

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['types'] = Actuator.Type.choices
        context['selected_type'] = self.request.GET.get('type')

        query_params = self.request.GET.copy()
        query_params.pop('page', None)
        context['query_string'] = query_params.urlencode()
        page = context['page_obj']
        context['custom_page_range'] = page.paginator.get_elided_page_range(
            page.number, on_each_side=2, on_ends=1
        )
        return context


class ActuatorCreateView(AdminRequiredMixin, CreateView):
    template_name = 'actuator_create_update.html'
    model = Actuator
    form_class = ActuatorForm
    success_url = reverse_lazy('actuators')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['sectors'] = get_annotated_sectors()
        return context


class ActuatorUpdateView(AdminRequiredMixin, UpdateView):
    template_name = 'actuator_create_update.html'
    queryset = Actuator.objects.filter(archived=False)
    form_class = ActuatorForm
    success_url = reverse_lazy('actuators')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['sectors'] = get_annotated_sectors()
        return context


class ActuatorDeleteView(AdminRequiredMixin, DeleteView):
    queryset = Actuator.objects.filter(archived=False)
    success_url = reverse_lazy('actuators')

    def form_valid(self, form):
        if self.object.active_command:
            messages.error(self.request, "Актуатор зараз працює. Зупиніть його перед видаленням.")
        elif self.object.doser:
            messages.error(self.request, f"На клапані встановлено дозатор {self.object.doser}. "
                                         f"Спочатку видаліть його або перенесіть на інший клапан.")
        else:
            self.object.archived = True
            self.object.mode = Actuator.Mode.MANUAL
            self.object.save()
        return HttpResponseRedirect(self.success_url)


class ActuatorRepairView(AdminRequiredMixin, View):
    def post(self, request, pk):
        actuator = get_object_or_404(Actuator, pk=pk, archived=False, status=Actuator.Status.FAULTY)
        actuator.status = Actuator.Status.OFFLINE
        actuator.save(update_fields=['status'])
        messages.success(request, f"Актуатор {actuator} повернуто в роботу. "
                                  f"Він стане доступним після наступного сигналу від пристрою.")
        return redirect('actuators')


class ActuatorStorageView(AdminRequiredMixin, View):
    def post(self, request, pk=None):
        actuators = Actuator.objects.filter(archived=False)
        if pk is not None:
            actuators = actuators.filter(pk=pk)
        elif request.POST.get('type'):
            actuators = actuators.filter(type=request.POST['type'])

        action = request.POST.get('action')
        if action == 'store':
            busy = Actuator.objects.filter(commands__status__in=[ActuatorCommand.Status.PENDING,
                                                                  ActuatorCommand.Status.RUNNING])
            count = put_into_storage(actuators.exclude(pk__in=busy))
            if actuators.filter(pk__in=busy).exists():
                messages.warning(request, "Працюючі актуатори пропущено: спочатку зупиніть їх.")
        else:
            count = bring_back_from_storage(actuators)
        messages.success(request, storage_message(action, count, 'актуаторів'))

        url = reverse('actuators')
        if request.POST.get('type'):
            url += '?type=' + request.POST['type']
        return redirect(url)


def api_actuators(request):
    if not has_valid_api_key(request):
        return JsonResponse({"error": "Unauthorized device"}, status=403)

    actuators = Actuator.objects.filter(archived=False, sector__isnull=False).exclude(status=Actuator.Status.STORAGE)
    data = [
        {
            'serial_number': a.serial_number,
            'type': a.type,
            'sector': a.sector_id,
            'offset_x': a.offset_x,
            'offset_y': a.offset_y,
            'valve': a.valve.serial_number if a.valve else None,
        }
        for a in actuators.select_related('valve')
    ]
    return JsonResponse({'actuators': data})


def command_author(command):
    if command.user is None:
        return 'Автоматично'
    return command.user.get_full_name() or command.user.username


def command_to_dict(command):
    return {
        'id': command.pk,
        'status': command.status,
        'status_display': command.get_status_display(),
        'stop_reason': command.get_stop_reason_display(),
        'duration': command.duration,
        'worked': command.worked_minutes,
        'amount': command.amount,
        'who': command_author(command),
        'created_at': command.created_at,
        'executed_at': command.executed_at,
    }


def nitrogen_advice(doser):
    sensor = doser.zone_sensor()
    value = latest_value(sensor)
    crop = doser.sector.crop
    if value is None or crop is None:
        return ''
    low = crop.get_norm(sensor.type)[0]
    if value < low:
        return f"Азот у зоні {value:.0f} мг/кг — нижче норми {low:g}. Рекомендовано внести добрива."
    return ''


def actuator_to_dict(actuator):
    active = actuator.active_command
    doser = actuator.doser if actuator.type == Actuator.Type.IRRIGATION else None
    if actuator.status != Actuator.Status.ONLINE:
        state = 'offline'
    elif active:
        state = 'running'
    else:
        state = 'idle'

    return {
        'id': actuator.pk,
        'serial': actuator.serial_number,
        'type': actuator.type,
        'type_display': actuator.get_type_display(),
        'mode': actuator.mode,
        'mode_display': actuator.get_mode_display(),
        'sector': actuator.sector.name,
        'x': actuator.offset_x,
        'y': actuator.offset_y,
        'status': actuator.status,
        'status_display': actuator.get_status_display(),
        'last_seen_at': actuator.last_seen_at,
        'state': state,
        'max_duration': actuator.max_duration,
        'active_command': command_to_dict(active) if active else None,
        'stopping': bool(active and active.stop_reason),
        'commands': [command_to_dict(c) for c in actuator.commands.select_related('user')[:5]],
        'valve_id': actuator.valve_id,
        'doser_id': doser.pk if doser else None,
        'advice': nitrogen_advice(actuator) if actuator.type == Actuator.Type.FERTILIZING else '',
    }


@login_required
def api_actuators_state(request):
    actuators = Actuator.objects.filter(archived=False, sector__isnull=False).select_related('sector')
    return JsonResponse({
        'can_control': request.user.can_control_actuators(),
        'actuators': [actuator_to_dict(a) for a in actuators],
    })


def get_controlled_actuator(request, pk):
    if not request.user.can_control_actuators():
        return None
    return get_object_or_404(Actuator, pk=pk, archived=False)


@login_required
@require_POST
def start_view(request, pk):
    actuator = get_controlled_actuator(request, pk)
    if actuator is None:
        return JsonResponse({'error': "Керувати актуаторами можуть лише оператор і адміністратор."}, status=403)

    try:
        duration = int(request.POST.get('duration', ''))
    except ValueError:
        return JsonResponse({'error': "Вкажіть тривалість у хвилинах."}, status=400)

    if actuator.mode == Actuator.Mode.AUTOMATIC and request.POST.get('confirm') != 'true':
        return JsonResponse({'error': "Актуатор працює в автоматичному режимі. Підтвердіть запуск."}, status=400)

    try:
        if actuator.type == Actuator.Type.FERTILIZING:
            warning = humidity_too_high(actuator)
            if warning and request.POST.get('confirm_humidity') != 'true':
                return JsonResponse({'confirm': f"{warning} Разом з добривами ґрунт отримає ще воду. Запустити?"},
                                    status=409)
            start_fertilizing(actuator, duration, user=request.user)
        else:
            start_actuator(actuator, duration, user=request.user)
    except ActuatorError as e:
        return JsonResponse({'error': str(e)}, status=400)
    return JsonResponse({'actuator': actuator_to_dict(actuator)})


@login_required
@require_POST
def stop_view(request, pk):
    actuator = get_controlled_actuator(request, pk)
    if actuator is None:
        return JsonResponse({'error': "Керувати актуаторами можуть лише оператор і адміністратор."}, status=403)

    try:
        stop_actuator(actuator)
    except ActuatorError as e:
        return JsonResponse({'error': str(e)}, status=400)
    return JsonResponse({'actuator': actuator_to_dict(actuator)})
