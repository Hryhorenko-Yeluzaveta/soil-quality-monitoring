from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('farm_monitoring', '0009_sensor_calibration'),
    ]

    operations = [
        migrations.AddField(
            model_name='sensor',
            name='fault_reason',
            field=models.CharField(blank=True, max_length=100, verbose_name='Причина несправності'),
        ),
    ]
