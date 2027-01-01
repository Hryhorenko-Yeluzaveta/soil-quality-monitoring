from datetime import timedelta

from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone
from shapely.geometry import Polygon, box
from shapely.ops import polylabel

class User(AbstractUser):
    ROLE_ADMIN = 'ADMIN'
    ROLE_OPERATOR = 'OPERATOR'
    ROLE_EMPLOYEE = 'EMPLOYEE'

    ROLE_CHOICES = [
        (ROLE_ADMIN, 'Адміністратор'),
        (ROLE_OPERATOR, 'Оператор'),
        (ROLE_EMPLOYEE, 'Співробітник'),
    ]

    role = models.CharField(
        max_length=10,
        choices=ROLE_CHOICES,
        default=ROLE_EMPLOYEE,
        verbose_name='Роль'
    )

    class Meta:
        verbose_name = 'Користувач'
        verbose_name_plural = 'Користувачі'

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"

    def is_admin(self):
        return self.role == self.ROLE_ADMIN or self.is_superuser

    def is_employee(self):
        return self.role == self.ROLE_EMPLOYEE

    def can_control_actuators(self):
        return self.role == self.ROLE_OPERATOR or self.is_admin()

    def can_see_analytics(self):
        return self.role == self.ROLE_OPERATOR or self.is_admin()

MONTHS = [
    (1, 'Січень'), (2, 'Лютий'), (3, 'Березень'), (4, 'Квітень'), (5, 'Травень'), (6, 'Червень'),
    (7, 'Липень'), (8, 'Серпень'), (9, 'Вересень'), (10, 'Жовтень'), (11, 'Листопад'), (12, 'Грудень'),
]


class Crop(models.Model):
    class Category(models.TextChoices):
        BERRIES = 'Berries', 'Ягоди'
        FRUITS = 'Fruits', 'Фрукти'
        GRAINS = 'Grains', 'Зернові'
        VEGETABLES = 'Vegetables', 'Овочі'
        FORAGE = 'Forage', 'Кормові'

    category = models.CharField(choices=Category.choices, max_length=50, default=Category.VEGETABLES, verbose_name="Категорія")
    name = models.CharField(max_length=50, verbose_name="Назва культури")
    image = models.ImageField(blank=True, upload_to="crops", verbose_name="Зображення")
    archived = models.BooleanField(default=False, verbose_name="Заархівовано")
    min_humidity = models.FloatField(
        verbose_name="Мін. вологість",
        help_text="в %",
        validators=[MinValueValidator(0.0, message="Не може бути менше 0."),
                    MaxValueValidator(100.0, message="Не може бути більше 100.")]
    )
    max_humidity = models.FloatField(
        verbose_name="Макс. вологість",
        help_text="в %",
        validators=[MinValueValidator(0.0, message="Не може бути менше 0."),
                    MaxValueValidator(100.0, message="Не може бути більше 100.")]
    )
    min_temperature = models.FloatField(
        verbose_name="Мін. температура",
        help_text="°C"
    )
    max_temperature = models.FloatField(
        verbose_name="Макс. температура",
        help_text="°C"
    )
    min_ph = models.FloatField(
        verbose_name="Мін. pH",
        validators=[MinValueValidator(0.0, message="Не може бути менше 0."),
                    MaxValueValidator(14.0, message="pH не може бути більше 14.")]
    )
    max_ph = models.FloatField(
        verbose_name="Макс. pH",
        validators=[MinValueValidator(0.0, message="Не може бути менше 0."),
                    MaxValueValidator(14.0, message="pH не може бути більше 14.")]
    )
    min_nitrogen = models.FloatField(
        verbose_name="Мін. вміст азоту",
        help_text="мг/кг",
        validators = [MinValueValidator(0.0, message="Не може бути менше 0.")]
    )
    max_nitrogen = models.FloatField(
        verbose_name="Макс. вміст азоту",
        help_text="мг/кг",
        validators = [MinValueValidator(0.0, message="Не може бути менше 0.")]
    )

    sowing_month = models.PositiveSmallIntegerField(choices=MONTHS, default=5, verbose_name="Місяць посіву")
    harvest_month = models.PositiveSmallIntegerField(choices=MONTHS, default=9, verbose_name="Місяць збору")

    def get_norm(self, sensor_type):
        norms = {
            'TEMP': (self.min_temperature, self.max_temperature),
            'HUM': (self.min_humidity, self.max_humidity),
            'PH': (self.min_ph, self.max_ph),
            'NIT': (self.min_nitrogen, self.max_nitrogen),
        }
        return norms[sensor_type]

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "Культура"
        verbose_name_plural = "Культури"

class Sector(models.Model):
    name = models.CharField(max_length=50, verbose_name="Назва сектору")
    crop = models.ForeignKey(
        'Crop',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Посіяна культура",
        related_name="sectors",
        limit_choices_to = {'archived': False}
    )
    archived = models.BooleanField(default=False, verbose_name="Заархівовано")
    polygon_coords = models.JSONField(
        verbose_name="Координати полігону",
        help_text="Список точок [[x, y], ...] у відсотках 0–100 від canvas"
    )

    @property
    def centroid(self):
        coords = self.polygon_coords or []
        if not coords:
            return (50.0, 50.0)
        return (
            sum(p[0] for p in coords) / len(coords),
            sum(p[1] for p in coords) / len(coords),
        )

    def label_point(self, devices=()):
        coords = self.polygon_coords or []
        if len(coords) < 3:
            return self.centroid
        polygon = Polygon([(x * 4, y * 9) for x, y in coords])
        if not polygon.is_valid:
            return self.centroid

        free = polygon
        for x, y in devices:
            free = free.difference(box(x * 4 - 7, y * 9 - 28, x * 4 + 7, y * 9 + 28))
        pieces = [piece for piece in getattr(free, 'geoms', [free]) if piece.geom_type == 'Polygon' and not piece.is_empty]
        if not pieces:
            pieces = [polygon]

        best = max((polylabel(piece, tolerance=0.5) for piece in pieces), key=free.boundary.distance)
        center = polygon.centroid
        if free.contains(center) and free.boundary.distance(center) >= 0.7 * free.boundary.distance(best):
            best = center
        return best.x / 4, best.y / 9

    def __str__(self):
        return self.name
    class Meta:
        verbose_name = "Ділянка"
        verbose_name_plural = "Ділянки"

class Device(models.Model):
    class Status(models.TextChoices):
        ONLINE = 'ONLINE', "На зв'язку"
        OFFLINE = 'OFFLINE', "Немає зв'язку"
        FAULTY = 'FAULTY', 'Несправний'
        STORAGE = 'STORAGE', 'Зимове зберігання'

    serial_number = models.CharField(
        max_length=20,
        help_text="Format: SF-type-number",
        verbose_name="Серійний номер"
    )
    offset_x = models.FloatField(
        help_text="у %",
        validators=[MinValueValidator(0.0), MaxValueValidator(100.0)],
        verbose_name="Розташування за Х"
    )
    offset_y = models.FloatField(
        help_text="у %",
        validators=[MinValueValidator(0.0), MaxValueValidator(100.0)],
        verbose_name="Розташування за Y"
    )
    sector = models.ForeignKey(
        Sector,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="%(class)ss",
        verbose_name="Сектор",
        limit_choices_to = {'archived': False}
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.OFFLINE,
        verbose_name="Стан зв'язку"
    )
    last_seen_at = models.DateTimeField(null=True, blank=True, verbose_name="Останнє повідомлення")
    archived = models.BooleanField(default=False, verbose_name="Заархівовано")

    def mark_seen(self):
        self.last_seen_at = timezone.now()
        if self.status not in (self.Status.FAULTY, self.Status.STORAGE):
            self.status = self.Status.ONLINE
        self.save(update_fields=['last_seen_at', 'status'])

    def __str__(self):
        return self.serial_number

    class Meta:
        abstract = True
        constraints = [
            models.UniqueConstraint(
                fields=['serial_number'],
                condition=models.Q(archived=False),
                name='unique_active_%(class)s_serial'
            )
        ]

class Sensor(Device):
    class Type(models.TextChoices):
        TEMPERATURE = 'TEMP', 'Температура'
        HUMIDITY = 'HUM', 'Вологість'
        PH = 'PH', 'Кислотність'
        NITROGEN = ('NIT', 'Азот')

    type = models.CharField(
        max_length=5,
        choices=Type.choices,
        null=False,
        blank=False,
        verbose_name="Тип сенсора"
    )
    is_active = models.BooleanField(default=True, verbose_name="Активований")

    calibrated_at = models.DateField(null=True, blank=True, verbose_name="Дата калібрування")
    fault_reason = models.CharField(max_length=100, blank=True, verbose_name="Причина несправності")

    CALIBRATION_DAYS = {'PH': 90, 'NIT': 180}
    PHYSICAL_LIMITS = {'TEMP': (-40, 80), 'HUM': (0, 100), 'PH': (0, 14), 'NIT': (0, 2000)}
    STUCK_HOURS = {'TEMP': 12, 'HUM': 12, 'PH': 24, 'NIT': 24}

    def mark_faulty(self, reason):
        self.status = self.Status.FAULTY
        self.fault_reason = reason
        self.save(update_fields=['status', 'fault_reason'])

    @property
    def needs_calibration_check(self):
        return self.type in self.CALIBRATION_DAYS and self.status != self.Status.STORAGE

    @property
    def calibration_due(self):
        if not self.needs_calibration_check or self.calibrated_at is None:
            return None
        return self.calibrated_at + timedelta(days=self.CALIBRATION_DAYS[self.type])

    @property
    def calibration_overdue(self):
        if not self.needs_calibration_check:
            return False
        return self.calibrated_at is None or self.calibration_due <= timezone.localdate()

    class Meta(Device.Meta):
        verbose_name = "Сенсор"
        verbose_name_plural = "Сенсори"

class Measurement(models.Model):
    sensor = models.ForeignKey(Sensor, on_delete=models.CASCADE, related_name="measurements")
    value = models.FloatField()
    timestamp = models.DateTimeField(default=timezone.now)

    crop = models.ForeignKey(
        Crop,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="measurements",
        verbose_name="Культура"
    )

    def save(self, *args, **kwargs):
        if self._state.adding and self.crop_id is None and self.sensor.sector is not None:
            self.crop = self.sensor.sector.crop
        super().save(*args, **kwargs)

    @property
    def is_normal(self):
        if self.crop is None:
            return None
        low, high = self.crop.get_norm(self.sensor.type)
        return low <= self.value <= high

    class Meta:
        indexes = [
            models.Index(fields=["sensor", "timestamp"]),
        ]
        ordering = ["-timestamp"]
        verbose_name = "Показник"
        verbose_name_plural = "Показники"