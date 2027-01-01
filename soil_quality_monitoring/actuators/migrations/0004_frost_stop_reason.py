from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('actuators', '0003_actuatorcommand_crop'),
    ]

    operations = [
        migrations.AlterField(
            model_name='actuatorcommand',
            name='stop_reason',
            field=models.CharField(blank=True, choices=[('OPERATOR', 'Зупинено оператором'), ('NORM_REACHED', 'Досягнуто норми'), ('MAX_DURATION', 'Минув час роботи'), ('INEFFECTIVE', 'Показник не змінюється'), ('NO_ACK', 'Пристрій не підтвердив команду'), ('CONNECTION_LOST', "Втрачено зв'язок"), ('INTERRUPTED', 'Пристрій перервав роботу'), ('FROST', 'Заморозки')], max_length=20, verbose_name='Причина зупинки'),
        ),
    ]
