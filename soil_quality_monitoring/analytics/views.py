from django.views.generic import TemplateView

from analytics.stats import PERIODS, Filters, metric_chart, resource_chart, summary_cards
from farm_monitoring.mixins import OperatorRequiredMixin
from farm_monitoring.models import Crop, Sector, Sensor

SECTOR_COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17']


class AnalyticsView(OperatorRequiredMixin, TemplateView):
    template_name = 'analytics.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        filters = Filters(self.request.GET)
        sectors = Sector.objects.filter(archived=False).order_by('name')
        context.update({
            'filters': filters,
            'previous': filters.previous(),
            'cards': summary_cards(filters),
            'periods': [(code, name) for code, (name, days) in PERIODS.items()],
            'sectors': sectors,
            'crops': Crop.objects.filter(archived=False).order_by('name'),
            'metrics': Sensor.Type.choices,
            'charts': {
                'resources': resource_chart(filters),
                'metric': metric_chart(filters),
                'colors': {sector.name: SECTOR_COLORS[i % len(SECTOR_COLORS)] for i, sector in enumerate(sectors)},
                'norm_hint': not filters.sector and not filters.crop,
            },
        })
        return context
