from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseRedirect, JsonResponse
from django.urls import reverse_lazy
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from actuators.forms import ActuatorForm
from actuators.models import Actuator
from farm_monitoring.mixins import AdminRequiredMixin
from farm_monitoring.views.api import has_valid_api_key
from farm_monitoring.views.sectors import get_annotated_sectors


class ActuatorListView(LoginRequiredMixin, ListView):
    template_name = 'actuator_list.html'
    context_object_name = 'actuators'
    paginate_by = 10

    def get_queryset(self):
        queryset = Actuator.objects.filter(archived=False).select_related('sector__crop').order_by('pk')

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
        else:
            self.object.archived = True
            self.object.mode = Actuator.Mode.MANUAL
            self.object.save()
        return HttpResponseRedirect(self.success_url)


def api_actuators(request):
    if not has_valid_api_key(request):
        return JsonResponse({"error": "Unauthorized device"}, status=403)

    actuators = Actuator.objects.filter(archived=False, sector__isnull=False)
    data = [
        {'serial_number': a.serial_number, 'type': a.type, 'sector': a.sector_id}
        for a in actuators
    ]
    return JsonResponse({'actuators': data})
