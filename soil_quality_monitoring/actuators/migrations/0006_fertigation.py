import django.db.models.deletion
from django.db import migrations, models


def mount_dosers_on_valves(apps, schema_editor):
    Actuator = apps.get_model('actuators', 'Actuator')
    taken = set()
    for doser in Actuator.objects.filter(type='FERTILIZING', archived=False).order_by('pk'):
        valves = Actuator.objects.filter(type='IRRIGATION', archived=False, sector=doser.sector_id).exclude(pk__in=taken)
        valve = min(valves, default=None,
                    key=lambda v: (v.offset_x - doser.offset_x) ** 2 + (v.offset_y - doser.offset_y) ** 2)
        doser.mode = 'MANUAL'
        if valve is not None:
            taken.add(valve.pk)
            doser.valve = valve
            doser.offset_x, doser.offset_y = valve.offset_x, valve.offset_y
        doser.save()


class Migration(migrations.Migration):

    dependencies = [
        ('actuators', '0005_device_storage_status'),
    ]

    operations = [
        migrations.AddField(
            model_name='actuator',
            name='valve',
            field=models.ForeignKey(blank=True, help_text='Дозатор подає розчин у лінію поливу цього клапана', limit_choices_to={'archived': False, 'type': 'IRRIGATION'}, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='dosers', to='actuators.actuator', verbose_name='Встановлено на клапані'),
        ),
        migrations.AddField(
            model_name='actuatorcommand',
            name='with_fertilizer',
            field=models.BooleanField(default=False, verbose_name='Полив для внесення добрив'),
        ),
        migrations.AlterField(
            model_name='actuatorcommand',
            name='stop_reason',
            field=models.CharField(blank=True, choices=[('OPERATOR', 'Зупинено оператором'), ('NORM_REACHED', 'Досягнуто норми'), ('MAX_DURATION', 'Минув час роботи'), ('INEFFECTIVE', 'Показник не змінюється'), ('NO_ACK', 'Пристрій не підтвердив команду'), ('CONNECTION_LOST', "Втрачено зв'язок"), ('INTERRUPTED', 'Пристрій перервав роботу'), ('FROST', 'Заморозки'), ('VALVE_STOPPED', 'Полив зупинено')], max_length=20, verbose_name='Причина зупинки'),
        ),
        migrations.RunPython(mount_dosers_on_valves, migrations.RunPython.noop),
    ]
