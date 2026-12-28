import csv

from django.http import HttpResponse
from django.views import View
from django.views.generic import TemplateView

from analytics.stats import (OTHERS, PERIODS, UNITS, Filters, actuator_stats, daily_report, deviations, metric_chart,
                             resource_chart, summary_cards)
from farm_monitoring.mixins import OperatorRequiredMixin
from farm_monitoring.models import Crop, Sector, Sensor

SECTOR_COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac',
                 '#6c5ce7', '#17becf', '#8d6e63', '#9acd32', '#b33771']
OTHERS_COLOR = '#9e9e9e'


class AnalyticsView(OperatorRequiredMixin, TemplateView):
    template_name = 'analytics.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        filters = Filters(self.request.GET)
        sectors = Sector.objects.filter(archived=False).order_by('name')
        resources = resource_chart(filters)
        colors = dict(zip(resources['sectors'], SECTOR_COLORS))
        colors[OTHERS] = OTHERS_COLOR
        context.update({
            'filters': filters,
            'previous': filters.previous(),
            'cards': summary_cards(filters),
            'periods': [(code, name) for code, (name, days) in PERIODS.items()],
            'sectors': sectors,
            'crops': Crop.objects.filter(archived=False).order_by('name'),
            'metrics': Sensor.Type.choices,
            'actuators': actuator_stats(filters),
            'deviations': deviations(filters),
            'unit': UNITS[filters.metric],
            'charts': {
                'resources': resources,
                'metric': metric_chart(filters),
                'colors': colors,
                'norm_hint': not filters.sector and not filters.crop,
            },
        })
        return context


def csv_number(value, digits=2):
    if value is None:
        return ''
    return f'{value:.{digits}f}'.replace('.', ',')


class AnalyticsExportView(OperatorRequiredMixin, View):
    def get(self, request):
        filters = Filters(request.GET)
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="analytics_{filters.start}_{filters.end}.csv"'
        response.write('\ufeff')

        writer = csv.writer(response, delimiter=';')
        writer.writerow(['Дата', 'Сектор', 'Культура', 'Температура, °C', 'Вологість, %', 'pH', 'Азот, мг/кг',
                         'Поза нормою, %', 'Вода, м³', 'Добрива, л'])
        for row in daily_report(filters):
            writer.writerow(row[:3] + [csv_number(value) for value in row[3:]])
        return response
