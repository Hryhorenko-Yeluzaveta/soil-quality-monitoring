from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('actuators', '0004_frost_stop_reason'),
    ]

    operations = [
        migrations.AlterField(
            model_name='actuator',
            name='status',
            field=models.CharField(choices=[('ONLINE', "На зв'язку"), ('OFFLINE', "Немає зв'язку"), ('FAULTY', 'Несправний'), ('STORAGE', 'Зимове зберігання')], default='OFFLINE', max_length=10, verbose_name="Стан зв'язку"),
        ),
    ]
