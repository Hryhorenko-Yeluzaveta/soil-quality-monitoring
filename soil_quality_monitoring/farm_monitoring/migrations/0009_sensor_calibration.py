from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('farm_monitoring', '0008_device_storage_status'),
    ]

    operations = [
        migrations.AddField(
            model_name='sensor',
            name='calibrated_at',
            field=models.DateField(blank=True, null=True, verbose_name='Дата калібрування'),
        ),
    ]
