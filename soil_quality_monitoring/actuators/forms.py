from django import forms

from actuators.models import Actuator
from farm_monitoring.forms.devices import DeviceForm


class ActuatorForm(DeviceForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ('sector', 'offset_x', 'offset_y'):
            self.fields[name].required = False

        taken = Actuator.objects.filter(type=Actuator.Type.FERTILIZING, archived=False, valve__isnull=False)
        if self.instance.pk:
            taken = taken.exclude(pk=self.instance.pk)
        valves = Actuator.objects.filter(type=Actuator.Type.IRRIGATION, archived=False, sector__isnull=False)
        self.fields['valve'].queryset = valves.exclude(pk__in=taken.values('valve')).select_related('sector')
        self.fields['valve'].label_from_instance = lambda valve: f"{valve.serial_number} ({valve.sector})"
        self.fields['valve'].empty_label = "Оберіть клапан"

    def clean(self):
        cleaned_data = super().clean()

        if self.instance.pk and self.instance.active_command:
            raise forms.ValidationError("Актуатор зараз працює. Зупиніть його перед редагуванням.")

        actuator_type = cleaned_data.get('type')
        if actuator_type == Actuator.Type.FERTILIZING:
            self.check_doser(cleaned_data)
        elif actuator_type == Actuator.Type.IRRIGATION:
            self.check_valve(cleaned_data)

        sector = cleaned_data.get('sector')
        if cleaned_data.get('mode') == Actuator.Mode.AUTOMATIC and sector and actuator_type:
            self.check_automatic_mode(sector, actuator_type)

        return cleaned_data

    def check_doser(self, cleaned_data):
        valve = cleaned_data.get('valve')
        cleaned_data['mode'] = Actuator.Mode.MANUAL
        if self.instance.pk and self.instance.type == Actuator.Type.IRRIGATION and self.instance.doser:
            self.add_error('type', "На цьому клапані стоїть дозатор добрив, тип змінити не можна.")
        if valve is None:
            self.add_error('valve', "Оберіть клапан поливу, на якому стоїть дозатор.")
            return
        cleaned_data['sector'] = valve.sector
        cleaned_data['offset_x'], cleaned_data['offset_y'] = valve.offset_x, valve.offset_y

    def check_valve(self, cleaned_data):
        cleaned_data['valve'] = None
        if not cleaned_data.get('sector') and 'sector' not in self.errors:
            self.add_error('sector', "Будь ласка, оберіть сектор.")
        if cleaned_data.get('offset_x') is None or cleaned_data.get('offset_y') is None:
            self.add_error('offset_x', "Натисніть на мапі, щоб встановити актуатор.")

    def check_automatic_mode(self, sector, actuator_type):
        if not sector.crop:
            self.add_error('mode', "Для автоматичного режиму в секторі має бути посіяна культура.")

        sensor_type = Actuator(type=actuator_type).required_sensor_type
        if not sector.sensors.filter(type=sensor_type, is_active=True, archived=False).exists():
            self.add_error(
                'mode',
                f"Для автоматичного режиму в секторі потрібен активний сенсор типу «{sensor_type.label}»."
            )

    class Meta:
        model = Actuator
        fields = ['type', 'sector', 'valve', 'serial_number', 'mode', 'max_duration', 'flow_rate', 'offset_x', 'offset_y']

        widgets = {
            'type': forms.Select(attrs={'class': 'form-control'}),
            'sector': forms.Select(attrs={'class': 'form-control'}),
            'valve': forms.Select(attrs={'class': 'form-control'}),
            'serial_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Наприклад: AC-IRR-1'
            }),
            'mode': forms.Select(attrs={'class': 'form-control'}),
            'max_duration': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'flow_rate': forms.NumberInput(attrs={'class': 'form-control', 'min': 0.01, 'step': 0.01}),
            'offset_x': forms.HiddenInput(attrs={'id': 'id_offset_x'}),
            'offset_y': forms.HiddenInput(attrs={'id': 'id_offset_y'}),
        }

        error_messages = {
            'type': {'required': "Будь ласка, оберіть тип актуатора."},
            'sector': {'required': "Будь ласка, оберіть сектор."},
            'serial_number': {
                'required': "Серійний номер є обов'язковим.",
                'max_length': "Серійний номер занадто довгий.",
            },
            'max_duration': {
                'required': "Вкажіть максимальну тривалість роботи.",
                'min_value': "Тривалість має бути не менше 1 хвилини.",
            },
            'flow_rate': {
                'required': "Вкажіть витрату за хвилину.",
                'invalid': "Витрата має бути числом.",
                'min_value': "Витрата має бути більше нуля.",
            },
            'offset_x': {'required': "Натисніть на мапі, щоб встановити актуатор."},
        }
