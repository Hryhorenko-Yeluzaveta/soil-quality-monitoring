from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('farm_monitoring', '0007_crop_season_months'),
    ]

    operations = [
        migrations.AlterField(
            model_name='sensor',
            name='status',
            field=models.CharField(choices=[('ONLINE', "На зв'язку"), ('OFFLINE', "Немає зв'язку"), ('FAULTY', 'Несправний'), ('STORAGE', 'Зимове зберігання')], default='OFFLINE', max_length=10, verbose_name="Стан зв'язку"),
        ),
    ]
