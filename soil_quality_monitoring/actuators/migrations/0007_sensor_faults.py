from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('actuators', '0006_fertigation'),
    ]

    operations = [
        migrations.AlterField(
            model_name='actuatorcommand',
            name='stop_reason',
            field=models.CharField(blank=True, choices=[('OPERATOR', 'Зупинено оператором'), ('NORM_REACHED', 'Досягнуто норми'), ('MAX_DURATION', 'Минув час роботи'), ('INEFFECTIVE', 'Показник не змінюється'), ('NO_ACK', 'Пристрій не підтвердив команду'), ('CONNECTION_LOST', "Втрачено зв'язок"), ('INTERRUPTED', 'Пристрій перервав роботу'), ('FROST', 'Заморозки'), ('VALVE_STOPPED', 'Полив зупинено'), ('SENSOR_FAULTY', 'Сенсор несправний')], max_length=20, verbose_name='Причина зупинки'),
        ),
    ]
