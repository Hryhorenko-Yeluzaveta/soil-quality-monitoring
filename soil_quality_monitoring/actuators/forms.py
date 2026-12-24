from django import forms

from actuators.models import Actuator
from farm_monitoring.forms.devices import DeviceForm


class ActuatorForm(DeviceForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['sector'].required = True

    def clean(self):
        cleaned_data = super().clean()

        if self.instance.pk and self.instance.active_command:
            raise forms.ValidationError("Актуатор зараз працює. Зупиніть його перед редагуванням.")

        sector = cleaned_data.get('sector')
        actuator_type = cleaned_data.get('type')
        if cleaned_data.get('mode') == Actuator.Mode.AUTOMATIC and sector and actuator_type:
            self.check_automatic_mode(sector, actuator_type)

        return cleaned_data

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
        fields = ['type', 'sector', 'serial_number', 'mode', 'max_duration', 'flow_rate', 'offset_x', 'offset_y']

        widgets = {
            'type': forms.Select(attrs={'class': 'form-control'}),
            'sector': forms.Select(attrs={'class': 'form-control'}),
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
