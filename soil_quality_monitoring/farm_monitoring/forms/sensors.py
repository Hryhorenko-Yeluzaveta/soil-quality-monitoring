from django import forms
from django.utils import timezone

from farm_monitoring.forms.devices import DeviceForm
from farm_monitoring.models import Sensor


class SensorCreateForm(DeviceForm):
    def clean(self):
        cleaned_data = super().clean()

        if not cleaned_data.get('sector') and cleaned_data.get('is_active'):
            self.add_error('is_active',
                           "Сенсор не може бути активним без прив'язки до сектора. Вимкніть його або оберіть сектор.")

        calibrated_at = cleaned_data.get('calibrated_at')
        if calibrated_at and calibrated_at > timezone.localdate():
            self.add_error('calibrated_at', "Дата калібрування не може бути в майбутньому.")

        return cleaned_data

    class Meta:
        model = Sensor
        fields = ['type', 'sector', 'serial_number', 'offset_x', 'offset_y', 'is_active', 'calibrated_at']

        widgets = {
            'type': forms.Select(attrs={'class': 'form-control'}),
            'sector': forms.Select(attrs={'class': 'form-control'}),
            'serial_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Наприклад: SN-HUM-1'
            }),
            'offset_x': forms.HiddenInput(attrs={'id': 'id_offset_x'}),
            'offset_y': forms.HiddenInput(attrs={'id': 'id_offset_y'}),
            'is_active': forms.CheckboxInput(),
            'calibrated_at': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
        }

        error_messages = {
            'type': {
                'required': "Будь ласка, оберіть тип сенсора.",
            },
            'serial_number': {
                'required': "Серійний номер є обов'язковим.",
                'max_length': "Серійний номер занадто довгий.",
            },
            'offset_x': {
                'required': "Натисніть на мапі, щоб встановити сенсор.",
                'invalid': "Введіть коректне число."
            },
            'offset_y': {
                'required': "Натисніть на мапі, щоб встановити сенсор.",
                'invalid': "Введіть коректне число."
            }
        }


class SensorUpdateForm(SensorCreateForm):
    class Meta(SensorCreateForm.Meta):
        pass
