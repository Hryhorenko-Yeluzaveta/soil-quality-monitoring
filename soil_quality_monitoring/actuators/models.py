from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from farm_monitoring.models import Crop, Device, Sensor, User


class Actuator(Device):
    class Type(models.TextChoices):
        IRRIGATION = 'IRRIGATION', 'Полив'
        FERTILIZING = 'FERTILIZING', 'Внесення добрив'

    class Mode(models.TextChoices):
        MANUAL = 'MANUAL', 'Ручний'
        AUTOMATIC = 'AUTOMATIC', 'Автоматичний'

    type = models.CharField(max_length=15, choices=Type.choices, verbose_name="Тип актуатора")
    mode = models.CharField(
        max_length=10,
        choices=Mode.choices,
        default=Mode.MANUAL,
        verbose_name="Режим роботи"
    )
    max_duration = models.PositiveIntegerField(
        default=30,
        help_text="у хвилинах",
        validators=[MinValueValidator(1)],
        verbose_name="Макс. тривалість роботи"
    )
    flow_rate = models.FloatField(
        default=10,
        validators=[MinValueValidator(0.01)],
        help_text="л/хв: води для поливу або розчину добрив (з паспорта пристрою)",
        verbose_name="Витрата за хвилину"
    )
    valve = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='dosers',
        limit_choices_to={'type': 'IRRIGATION', 'archived': False},
        help_text="Дозатор подає розчин у лінію поливу цього клапана",
        verbose_name="Встановлено на клапані"
    )

    def save(self, *args, **kwargs):
        if self.type == self.Type.FERTILIZING and self.valve is not None:
            self.sector = self.valve.sector
            self.offset_x, self.offset_y = self.valve.offset_x, self.valve.offset_y
        super().save(*args, **kwargs)
        if self.type == self.Type.IRRIGATION and self.pk:
            self.dosers.update(sector=self.sector, offset_x=self.offset_x, offset_y=self.offset_y)

    @property
    def doser(self):
        return self.dosers.filter(archived=False).first()

    @property
    def required_sensor_type(self):
        if self.type == self.Type.IRRIGATION:
            return Sensor.Type.HUMIDITY
        return Sensor.Type.NITROGEN

    def zone_sensor(self):
        width, height = settings.FARM_MAP_SIZE

        def distance(sensor):
            dx = (sensor.offset_x - self.offset_x) * width
            dy = (sensor.offset_y - self.offset_y) * height
            return dx * dx + dy * dy

        sensors = Sensor.objects.filter(
            sector=self.sector_id, type=self.required_sensor_type, is_active=True, archived=False,
        ).exclude(status__in=[Sensor.Status.STORAGE, Sensor.Status.FAULTY])
        return min(sensors, key=distance, default=None)

    @property
    def active_command(self):
        return self.commands.filter(
            status__in=[ActuatorCommand.Status.PENDING, ActuatorCommand.Status.RUNNING]
        ).first()

    @property
    def is_running(self):
        return self.commands.filter(status=ActuatorCommand.Status.RUNNING).exists()

    class Meta(Device.Meta):
        verbose_name = "Актуатор"
        verbose_name_plural = "Актуатори"


class ActuatorCommand(models.Model):
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Очікує підтвердження'
        RUNNING = 'RUNNING', 'Виконується'
        SUCCESS = 'SUCCESS', 'Виконано'
        FAILED = 'FAILED', 'Помилка'
        CANCELLED = 'CANCELLED', 'Скасовано'

    class StopReason(models.TextChoices):
        OPERATOR = 'OPERATOR', 'Зупинено оператором'
        NORM_REACHED = 'NORM_REACHED', 'Досягнуто норми'
        MAX_DURATION = 'MAX_DURATION', 'Минув час роботи'
        INEFFECTIVE = 'INEFFECTIVE', 'Показник не змінюється'
        NO_ACK = 'NO_ACK', 'Пристрій не підтвердив команду'
        CONNECTION_LOST = 'CONNECTION_LOST', "Втрачено зв'язок"
        INTERRUPTED = 'INTERRUPTED', "Пристрій перервав роботу"
        FROST = 'FROST', 'Заморозки'
        VALVE_STOPPED = 'VALVE_STOPPED', 'Полив зупинено'
        SENSOR_FAULTY = 'SENSOR_FAULTY', 'Сенсор несправний'

    actuator = models.ForeignKey(
        Actuator,
        on_delete=models.CASCADE,
        related_name="commands",
        verbose_name="Актуатор"
    )
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="actuator_commands",
        help_text="Порожньо, якщо команду створила система",
        verbose_name="Хто запустив"
    )
    sensor = models.ForeignKey(
        Sensor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="actuator_commands",
        help_text="Сенсор, за показником якого працює актуатор",
        verbose_name="Сенсор"
    )
    crop = models.ForeignKey(
        Crop,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="actuator_commands",
        help_text="Культура в секторі на момент запуску",
        verbose_name="Культура"
    )
    start_value = models.FloatField(null=True, blank=True, verbose_name="Показник на початку")
    with_fertilizer = models.BooleanField(default=False, verbose_name="Полив для внесення добрив")
    duration = models.PositiveIntegerField(
        help_text="у хвилинах",
        validators=[MinValueValidator(1)],
        verbose_name="Тривалість"
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
        verbose_name="Статус"
    )
    stop_reason = models.CharField(
        max_length=20,
        choices=StopReason.choices,
        blank=True,
        verbose_name="Причина зупинки"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Створено")
    executed_at = models.DateTimeField(null=True, blank=True, verbose_name="Початок роботи")
    finished_at = models.DateTimeField(null=True, blank=True, verbose_name="Завершено")
    amount = models.FloatField(
        null=True,
        blank=True,
        help_text="л води або розчину добрив",
        verbose_name="Витрачено ресурсу"
    )

    def __str__(self):
        return f"{self.actuator}: {self.get_status_display()}"

    def save(self, *args, **kwargs):
        if self._state.adding and self.crop_id is None and self.actuator.sector is not None:
            self.crop = self.actuator.sector.crop
        if self.finished_at is not None and self.amount is None:
            self.amount = self.calculate_amount()
        super().save(*args, **kwargs)

    def calculate_amount(self):
        if self.executed_at is None:
            return 0
        minutes = (self.finished_at - self.executed_at).total_seconds() / 60
        minutes = min(minutes, self.duration)
        return round(minutes * self.actuator.flow_rate, 2)

    @property
    def worked_minutes(self):
        if self.executed_at is None or self.finished_at is None:
            return None
        return round((self.finished_at - self.executed_at).total_seconds() / 60)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Команда актуатора"
        verbose_name_plural = "Команди актуаторів"
        constraints = [
            models.UniqueConstraint(
                fields=['actuator'],
                condition=models.Q(status__in=['PENDING', 'RUNNING']),
                name='one_active_command_per_actuator',
                violation_error_message="Актуатор уже виконує команду."
            )
        ]
