from django.views.generic import TemplateView

from analytics.stats import OTHERS, PERIODS, Filters, metric_chart, resource_chart, summary_cards
from farm_monitoring.mixins import OperatorRequiredMixin
from farm_monitoring.models import Crop, Sector, Sensor

SECTOR_COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac']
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
            'charts': {
                'resources': resources,
                'metric': metric_chart(filters),
                'colors': colors,
                'norm_hint': not filters.sector and not filters.crop,
            },
        })
        return context
