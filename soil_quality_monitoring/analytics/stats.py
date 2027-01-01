import copy
from datetime import date, datetime, time, timedelta

from django.db.models import Avg, Count, F, Max, Min, OuterRef, Q, Subquery, Sum
from django.db.models.functions import TruncDay, TruncHour, TruncWeek
from django.utils import timezone

from actuators.models import Actuator, ActuatorCommand
from farm_monitoring.models import Crop, Measurement, Sector, Sensor

PERIODS = {
    'week': ('Тиждень', 7),
    'month': ('Місяць', 30),
    'quarter': ('3 місяці', 90),
    'half': ('Пів року', 182),
    'year': ('Рік', 365),
}
DEFAULT_PERIOD = 'half'
UNITS = {'TEMP': '°C', 'HUM': '%', 'PH': 'pH', 'NIT': 'мг/кг'}


class Filters:
    def __init__(self, params):
        self.period = params.get('period')
        self.start, self.end = self.read_dates(params)
        self.sector = Sector.objects.filter(pk=params.get('sector') or None, archived=False).first()
        self.crop = Crop.objects.filter(pk=params.get('crop') or None).first()
        self.metric = params.get('metric') if params.get('metric') in Sensor.Type.values else 'HUM'

    def read_dates(self, params):
        today = timezone.localdate()
        if self.period not in PERIODS:
            try:
                start = date.fromisoformat(params.get('start', ''))
                end = date.fromisoformat(params.get('end', ''))
                if start <= end <= today:
                    self.period = None
                    return start, end
            except ValueError:
                pass
            self.period = DEFAULT_PERIOD
        days = PERIODS[self.period][1]
        return today - timedelta(days=days - 1), today

    @property
    def days(self):
        return (self.end - self.start).days + 1

    def previous(self):
        before = copy.copy(self)
        before.end = self.start - timedelta(days=1)
        before.start = before.end - timedelta(days=self.days - 1)
        return before

    def time_range(self):
        start = timezone.make_aware(datetime.combine(self.start, time.min))
        end = timezone.make_aware(datetime.combine(self.end + timedelta(days=1), time.min))
        return start, end

    def measurements(self):
        start, end = self.time_range()
        result = Measurement.objects.filter(timestamp__gte=start, timestamp__lt=end)
        if self.sector:
            result = result.filter(sensor__sector=self.sector)
        if self.crop:
            result = result.filter(crop=self.crop)
        return result

    def commands(self):
        start, end = self.time_range()
        result = ActuatorCommand.objects.filter(executed_at__gte=start, executed_at__lt=end,
                                                finished_at__isnull=False)
        if self.sector:
            result = result.filter(actuator__sector=self.sector)
        if self.crop:
            result = result.filter(crop=self.crop)
        return result


def in_norm_condition(metric):
    condition = Q()
    for crop in Crop.objects.all():
        low, high = crop.get_norm(metric)
        condition |= Q(crop=crop, value__gte=low, value__lte=high)
    return condition


def hours_out_of_norm(measurements, metric):
    rows = measurements.filter(sensor__type=metric, crop__isnull=False)
    totals = rows.aggregate(total=Count('id'), normal=Count('id', filter=in_norm_condition(metric)),
                            first=Min('timestamp'), last=Max('timestamp'))
    if not totals['total']:
        return None
    hours = (totals['last'] - totals['first']).total_seconds() / 3600
    return (1 - totals['normal'] / totals['total']) * hours


def worst_sector(measurements, metric):
    rows = (measurements.filter(sensor__type=metric, crop__isnull=False)
            .values('sensor__sector__name')
            .annotate(total=Count('id'), normal=Count('id', filter=in_norm_condition(metric))))
    worst = max(rows, key=lambda row: 1 - row['normal'] / row['total'], default=None)
    if worst is None or worst['normal'] == worst['total']:
        return None
    return worst['sensor__sector__name']


def used(commands, actuator_type):
    return commands.filter(actuator__type=actuator_type).aggregate(total=Sum('amount'))['total'] or 0


def per_unit_of_rise(commands, actuator_type):
    value_after = Measurement.objects.filter(
        sensor=OuterRef('sensor'), timestamp__gte=OuterRef('finished_at')
    ).order_by('timestamp').values('value')[:1]
    totals = (commands.filter(actuator__type=actuator_type, start_value__isnull=False)
              .annotate(value_after=Subquery(value_after))
              .filter(value_after__isnull=False)
              .aggregate(amount=Sum('amount'), rise=Sum(F('value_after') - F('start_value'))))
    if not totals['rise'] or totals['rise'] <= 0:
        return None
    return totals['amount'] / totals['rise']


def card(title, icon, value, previous, unit, better='', note='', digits=0):
    change, mood = None, 'neutral'
    if value is not None and previous:
        change = (value - previous) if unit == '%' else (value - previous) / previous * 100
        if better and abs(change) >= 0.5:
            mood = 'good' if (change > 0) == (better == 'up') else 'bad'
    return {'title': title, 'icon': icon, 'value': value, 'unit': unit, 'format': f'{digits}g',
            'change': change, 'change_size': abs(change) if change is not None else None,
            'change_unit': 'п.п.' if unit == '%' else '%', 'mood': mood, 'note': note}


def summary_cards(filters):
    before = filters.previous()
    now_commands, old_commands = filters.commands(), before.commands()
    metric_name = Sensor.Type(filters.metric).label.lower()
    irrigation, fertilizing = Actuator.Type.IRRIGATION, Actuator.Type.FERTILIZING

    return [
        card("Вода на полив", 'ri-drop-line',
             cubic_meters(used(now_commands, irrigation)), cubic_meters(used(old_commands, irrigation)), 'м³',
             note=fertigation_note(now_commands)),
        card("Розчин добрив", 'ri-flask-line',
             used(now_commands, fertilizing), used(old_commands, fertilizing), 'л'),
        card("Води на +1 % вологості", 'ri-contrast-drop-2-line',
             cubic_meters(per_unit_of_rise(now_commands, irrigation)),
             cubic_meters(per_unit_of_rise(old_commands, irrigation)),
             'м³', better='down', digits=1, note=fertilizer_note(now_commands)),
        card("Поза нормою", 'ri-error-warning-line',
             hours_out_of_norm(filters.measurements(), filters.metric),
             hours_out_of_norm(before.measurements(), filters.metric),
             'год', better='down', note=out_of_norm_note(filters, metric_name)),
    ]


def cubic_meters(liters):
    return None if liters is None else round(liters / 1000, 1)


def fertigation_note(commands):
    liters = used(commands.filter(with_fertilizer=True), Actuator.Type.IRRIGATION)
    if not liters:
        return ''
    return f"з них разом із добривами: {cubic_meters(liters)} м³".replace('.', ',')


def fertilizer_note(commands):
    liters = per_unit_of_rise(commands, Actuator.Type.FERTILIZING)
    if liters is None:
        return "чим менше, тим ощадніше"
    return f"добрив на +1 мг/кг азоту: {liters:.1f} л".replace('.', ',')


def out_of_norm_note(filters, metric_name):
    sector = worst_sector(filters.measurements(), filters.metric)
    note = f"{metric_name}, у середньому на сенсор"
    return f"{note}; найчастіше — {sector}" if sector and not filters.sector else note


MAIN_SECTORS = 5
OTHERS = 'Інші'


def resource_chart(filters):
    by_week = filters.days > 62
    first = filters.start - timedelta(days=filters.start.weekday()) if by_week else filters.start
    step = timedelta(days=7 if by_week else 1)
    days = []
    while first <= filters.end:
        days.append(first)
        first += step
    position = {day: index for index, day in enumerate(days)}

    rows = (filters.commands()
            .annotate(bucket=(TruncWeek if by_week else TruncDay)('executed_at'))
            .values('bucket', 'actuator__type', 'actuator__sector__name')
            .annotate(total=Sum('amount')))
    series = {Actuator.Type.IRRIGATION: {}, Actuator.Type.FERTILIZING: {}}
    for row in rows:
        values = series[row['actuator__type']].setdefault(row['actuator__sector__name'], [0] * len(days))
        values[position[row['bucket'].date()]] += round(row['total'] or 0)

    water_main = biggest(series[Actuator.Type.IRRIGATION])
    fertilizer_main = biggest(series[Actuator.Type.FERTILIZING])
    water = group_others(series[Actuator.Type.IRRIGATION], water_main)

    return {
        'labels': [day.strftime('%d.%m') for day in days],
        'step': 'тиждень' if by_week else 'день',
        'sectors': water_main + [sector for sector in fertilizer_main if sector not in water_main],
        'water': {sector: [cubic_meters(liters) for liters in values] for sector, values in water.items()},
        'fertilizer': group_others(series[Actuator.Type.FERTILIZING], fertilizer_main),
    }


def biggest(by_sector):
    return sorted(by_sector, key=lambda sector: sum(by_sector[sector]), reverse=True)[:MAIN_SECTORS]


def group_others(by_sector, main):
    result = {sector: by_sector[sector] for sector in main if sector in by_sector}
    others = [values for sector, values in by_sector.items() if sector not in main]
    if others:
        result[OTHERS] = [sum(column) for column in zip(*others)]
    return result


def metric_chart(filters):
    hourly = filters.days <= 7
    rows = (filters.measurements().filter(sensor__type=filters.metric)
            .annotate(bucket=(TruncHour if hourly else TruncDay)('timestamp')))
    stats = rows.values('bucket').annotate(average=Avg('value'), low=Min('value'), high=Max('value')).order_by('bucket')

    crops = {}
    for row in rows.filter(crop__isnull=False).values('bucket', 'crop').distinct():
        crops.setdefault(row['bucket'], set()).add(row['crop'])
    norms = {crop.pk: crop.get_norm(filters.metric) for crop in Crop.objects.all()}

    chart = {'labels': [], 'average': [], 'low': [], 'high': [], 'norm_low': [], 'norm_high': [],
             'unit': UNITS[filters.metric], 'name': Sensor.Type(filters.metric).label}
    for row in stats:
        bucket_crops = crops.get(row['bucket'], set())
        norm = norms[bucket_crops.pop()] if len(bucket_crops) == 1 else (None, None)
        chart['labels'].append(row['bucket'].strftime('%d.%m %H:00' if hourly else '%d.%m'))
        chart['average'].append(round(row['average'], 2))
        chart['low'].append(round(row['low'], 2))
        chart['high'].append(round(row['high'], 2))
        chart['norm_low'].append(norm[0])
        chart['norm_high'].append(norm[1])
    return chart


def actuator_stats(filters):
    commands = filters.commands()
    total = commands.count()
    if not total:
        return None

    statuses = dict(commands.values_list('status').annotate(count=Count('id')))
    average = commands.aggregate(time=Avg(F('finished_at') - F('executed_at')))['time']
    reasons = [
        {'name': ActuatorCommand.StopReason(row['stop_reason']).label, 'count': row['count'],
         'share': row['count'] / total * 100}
        for row in commands.exclude(stop_reason='').values('stop_reason').annotate(count=Count('id')).order_by('-count')
    ]

    problems = (commands.values('actuator', 'actuator__serial_number', 'actuator__sector__name')
                .annotate(launches=Count('id'),
                          failed=Count('id', filter=Q(status=ActuatorCommand.Status.FAILED)))
                .filter(failed__gt=0).order_by('-failed')[:5])
    for row in problems:
        reason = (commands.filter(actuator=row['actuator'], status=ActuatorCommand.Status.FAILED)
                  .values('stop_reason').annotate(count=Count('id')).order_by('-count').first())
        row['reason'] = ActuatorCommand.StopReason(reason['stop_reason']).label if reason['stop_reason'] else '—'

    return {
        'total': total,
        'success_share': statuses.get(ActuatorCommand.Status.SUCCESS, 0) / total * 100,
        'failed': statuses.get(ActuatorCommand.Status.FAILED, 0),
        'cancelled': statuses.get(ActuatorCommand.Status.CANCELLED, 0),
        'automatic_share': commands.filter(user__isnull=True).count() / total * 100,
        'average_minutes': average.total_seconds() / 60 if average else None,
        'reasons': reasons,
        'problems': list(problems),
    }


def deviations(filters, limit=10):
    metric = filters.metric
    out_of_norm = ~in_norm_condition(metric)
    rows = (filters.measurements().filter(sensor__type=metric, crop__isnull=False)
            .values('sensor__serial_number', 'sensor__sector__name', 'crop', 'crop__name')
            .annotate(total=Count('id'), wrong=Count('id', filter=out_of_norm),
                      low=Min('value'), high=Max('value'),
                      first=Min('timestamp'), last=Max('timestamp'), last_wrong=Max('timestamp', filter=out_of_norm))
            .filter(wrong__gt=0))
    norms = {crop.pk: crop.get_norm(metric) for crop in Crop.objects.all()}

    result = []
    for row in rows:
        hours = (row['last'] - row['first']).total_seconds() / 3600
        row['hours'] = row['wrong'] / row['total'] * hours
        row['norm_low'], row['norm_high'] = norms[row['crop']]
        result.append(row)
    result.sort(key=lambda row: row['hours'], reverse=True)
    return result[:limit]


def daily_report(filters):
    in_norm = Q()
    for metric in Sensor.Type.values:
        in_norm |= Q(sensor__type=metric) & in_norm_condition(metric)

    measurements = (filters.measurements().filter(sensor__sector__isnull=False)
                    .annotate(day=TruncDay('timestamp'))
                    .values('day', 'sensor__sector__name', 'crop__name', 'sensor__type')
                    .annotate(average=Avg('value'), total=Count('id'), normal=Count('id', filter=in_norm)))
    commands = (filters.commands().filter(actuator__sector__isnull=False)
                .annotate(day=TruncDay('executed_at'))
                .values('day', 'actuator__sector__name', 'crop__name', 'actuator__type')
                .annotate(amount=Sum('amount')))

    days = {}
    for row in measurements:
        key = (row['day'].date(), row['sensor__sector__name'], row['crop__name'])
        day = days.setdefault(key, {'total': 0, 'normal': 0})
        day[row['sensor__type']] = row['average']
        if row['crop__name']:
            day['total'] += row['total']
            day['normal'] += row['normal']
    for row in commands:
        key = (row['day'].date(), row['actuator__sector__name'], row['crop__name'])
        days.setdefault(key, {'total': 0, 'normal': 0})[row['actuator__type']] = row['amount'] or 0

    rows = []
    for (day, sector, crop), values in sorted(days.items(), key=lambda item: (item[0][0], item[0][1], item[0][2] or '')):
        rows.append([
            day.strftime('%d.%m.%Y'), sector, crop or '—',
            *[values.get(metric) for metric in Sensor.Type.values],
            100 - values['normal'] / values['total'] * 100 if values['total'] else None,
            values.get(Actuator.Type.IRRIGATION, 0) / 1000,
            values.get(Actuator.Type.FERTILIZING, 0),
        ])
    return rows
