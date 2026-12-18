from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseRedirect
from django.urls import reverse_lazy
from django.views.generic import ListView, CreateView, UpdateView, DeleteView

from farm_monitoring.forms import CropCreateForm, CropUpdateForm
from farm_monitoring.models import Crop
from farm_monitoring.views.users import AdminRequiredMixin


class CropListView(LoginRequiredMixin, ListView):
    template_name = 'crop_list.html'
    paginate_by = 9
    queryset = Crop.objects.filter(archived=False)
    context_object_name = 'crops'
    def get_queryset(self):
        queryset = Crop.objects.filter(archived=False).order_by('pk')
        selected_category = self.request.GET.get('category', None)
        if selected_category:
            queryset = queryset.filter(category=selected_category)

        search_query = self.request.GET.get('q', None)
        if search_query:
            queryset = queryset.filter(name__icontains=search_query)

        return queryset

    def get_context_data(self, **kwargs):
        context = super(CropListView, self).get_context_data(**kwargs)
        context['categories'] = Crop.Category.choices
        context['selected_category'] = self.request.GET.get('category', None)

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

class CropCreateView(AdminRequiredMixin, CreateView):
    template_name = 'crop_create_form.html'
    model = Crop
    form_class = CropCreateForm
    success_url = reverse_lazy("crops")

class CropUpdateView(AdminRequiredMixin, UpdateView):
    template_name = 'crop_update_form.html'
    queryset = Crop.objects.filter(archived=False)
    form_class = CropUpdateForm
    success_url = reverse_lazy("crops")

class CropDeleteView(AdminRequiredMixin, DeleteView):
    model = Crop
    success_url = reverse_lazy("crops")

    def form_valid(self, form):
        success_url = self.get_success_url()
        self.object.archived = True
        self.object.save()
        return HttpResponseRedirect(success_url)
