from datetime import date, timedelta

from django.http import QueryDict
from django.test import TestCase, override_settings
from django.utils import timezone

from actuators.models import ActuatorCommand
from actuators.tests.utils import create_actuator
from analytics.stats import (Filters, actuator_stats, daily_report, deviations, group_others, hours_out_of_norm,
                             metric_chart, per_unit_of_rise, resource_chart, used)
from farm_monitoring.models import Measurement
from farm_monitoring.tests.utils import (create_crop, create_employee, create_operator, create_sector,
                                         create_sensor)


@override_settings(GOOGLE_MAPS_API_KEY='')
class AnalyticsPageTest(TestCase):
    def test_operator_sees_page_and_employee_does_not(self):
        self.client.force_login(create_operator())
        self.assertEqual(self.client.get('/analytics/').status_code, 200)

        self.client.force_login(create_employee())
        self.assertEqual(self.client.get('/analytics/').status_code, 403)

    def test_export_csv(self):
        self.client.force_login(create_operator())
        response = self.client.get('/analytics/export/?period=week')
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertTrue(response.content.decode('utf-8').startswith('\ufeffДата;Сектор'))

        self.client.force_login(create_employee())
        self.assertEqual(self.client.get('/analytics/export/').status_code, 403)

    def test_page_works_with_filters(self):
        self.client.force_login(create_operator())
        response = self.client.get('/analytics/?start=2026-08-01&end=2026-08-31&metric=NIT&sector=999')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['filters'].start, date(2026, 8, 1))


class FiltersTest(TestCase):
    def test_default_period_and_previous_period(self):
        filters = Filters(QueryDict(''))
        self.assertEqual(filters.end, timezone.localdate())
        self.assertEqual(filters.days, 182)

        before = filters.previous()
        self.assertEqual(before.end, filters.start - timedelta(days=1))
        self.assertEqual(before.days, filters.days)

    def test_wrong_dates_fall_back_to_default_period(self):
        filters = Filters(QueryDict('start=2026-09-01&end=2026-08-01'))
        self.assertEqual(filters.period, 'half')


class StatsTest(TestCase):
    def setUp(self):
        self.crop = create_crop(min_humidity=40, max_humidity=70)
        self.sector = create_sector(crop=self.crop)
        self.sensor = create_sensor('SN-HUM-1', 'HUM', sector=self.sector)
        self.actuator = create_actuator(sector=self.sector, flow_rate=10)
        self.now = timezone.now()

    def measure(self, value, minutes_ago):
        Measurement.objects.create(sensor=self.sensor, value=value,
                                   timestamp=self.now - timedelta(minutes=minutes_ago))

    def test_hours_out_of_norm_counts_only_measurements_with_crop(self):
        for value, hours_ago in ((50, 4), (30, 3), (80, 2), (60, 1), (65, 0)):
            self.measure(value, hours_ago * 60)
        self.measure(10, 300)
        Measurement.objects.filter(value=10).update(crop=None)

        self.assertAlmostEqual(hours_out_of_norm(Measurement.objects.all(), 'HUM'), 1.6)
        self.assertIsNone(hours_out_of_norm(Measurement.objects.all(), 'NIT'))

    def test_water_used_and_liters_per_percent(self):
        command = ActuatorCommand.objects.create(
            actuator=self.actuator, sensor=self.sensor, duration=30, start_value=35,
            status=ActuatorCommand.Status.SUCCESS,
            executed_at=self.now - timedelta(minutes=30), finished_at=self.now - timedelta(minutes=10))
        self.measure(39, 5)
        self.measure(45, 1)
        commands = ActuatorCommand.objects.all()

        self.assertEqual(command.crop, self.crop)
        self.assertEqual(used(commands, 'IRRIGATION'), 200)
        self.assertEqual(per_unit_of_rise(commands, 'IRRIGATION'), 50)
        self.assertIsNone(per_unit_of_rise(commands, 'FERTILIZING'))

    def test_chart_data(self):
        hour_start = self.now - timedelta(hours=1)
        hour_start = hour_start.replace(minute=0, second=0, microsecond=0)
        Measurement.objects.create(sensor=self.sensor, value=30, timestamp=hour_start + timedelta(minutes=10))
        Measurement.objects.create(sensor=self.sensor, value=50, timestamp=hour_start + timedelta(minutes=20))
        ActuatorCommand.objects.create(
            actuator=self.actuator, duration=30, status=ActuatorCommand.Status.SUCCESS,
            executed_at=self.now - timedelta(minutes=50), finished_at=self.now - timedelta(minutes=40))
        filters = Filters(QueryDict('period=week'))

        resources = resource_chart(filters)
        self.assertEqual(len(resources['labels']), 7)
        self.assertEqual(sum(resources['water'][self.sector.name]), 0.1)

        metric = metric_chart(filters)
        self.assertEqual(metric['low'], [30])
        self.assertEqual(metric['high'], [50])
        self.assertEqual(metric['norm_low'], [40])

    def command(self, status, reason='', user=None):
        return ActuatorCommand.objects.create(
            actuator=self.actuator, duration=30, status=status, stop_reason=reason, user=user,
            executed_at=self.now - timedelta(minutes=50), finished_at=self.now - timedelta(minutes=40))

    def test_actuator_stats(self):
        self.assertIsNone(actuator_stats(Filters(QueryDict('period=week'))))

        Status, Reason = ActuatorCommand.Status, ActuatorCommand.StopReason
        self.command(Status.SUCCESS, Reason.NORM_REACHED)
        self.command(Status.SUCCESS, Reason.NORM_REACHED)
        self.command(Status.FAILED, Reason.INEFFECTIVE)
        self.command(Status.CANCELLED, Reason.OPERATOR, user=create_operator())

        stats = actuator_stats(Filters(QueryDict('period=week')))
        self.assertEqual(stats['total'], 4)
        self.assertEqual(stats['success_share'], 50)
        self.assertEqual(stats['automatic_share'], 75)
        self.assertEqual(stats['average_minutes'], 10)
        self.assertEqual(stats['reasons'][0]['name'], 'Досягнуто норми')
        self.assertEqual(stats['problems'][0]['failed'], 1)
        self.assertEqual(stats['problems'][0]['reason'], 'Показник не змінюється')

    def test_deviations(self):
        for value, hours_ago in ((50, 4), (30, 3), (80, 2), (60, 1), (65, 0)):
            self.measure(value, hours_ago * 60)

        row = deviations(Filters(QueryDict('period=week')))[0]
        self.assertEqual(row['sensor__serial_number'], 'SN-HUM-1')
        self.assertEqual((row['low'], row['high']), (30, 80))
        self.assertEqual((row['norm_low'], row['norm_high']), (40, 70))
        self.assertAlmostEqual(row['hours'], 1.6)

        self.assertEqual(deviations(Filters(QueryDict('period=week&metric=NIT'))), [])

    def test_daily_report(self):
        self.measure(30, 2)
        self.measure(50, 1)
        self.command(ActuatorCommand.Status.SUCCESS)

        rows = daily_report(Filters(QueryDict('period=week')))
        self.assertEqual(len(rows), 1)
        day, sector, crop, temperature, humidity, ph, nitrogen, out_of_norm, water, fertilizer = rows[0]
        self.assertEqual((sector, crop), (self.sector.name, self.crop.name))
        self.assertIsNone(temperature)
        self.assertEqual(humidity, 40)
        self.assertEqual(out_of_norm, 50)
        self.assertEqual(water, 0.1)
        self.assertEqual(fertilizer, 0)


class GroupOthersTest(TestCase):
    def test_small_sectors_go_to_others(self):
        by_sector = {'A': [1, 2], 'B': [3, 4], 'C': [5, 6]}
        self.assertEqual(group_others(by_sector, ['B']), {'B': [3, 4], 'Інші': [6, 8]})
