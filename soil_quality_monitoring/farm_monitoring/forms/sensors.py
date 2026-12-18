from django import forms
from shapely.geometry import Point, Polygon

from farm_monitoring.models import Sensor


class SensorCreateForm(forms.ModelForm):
    def clean_serial_number(self):
        serial_number = self.cleaned_data.get('serial_number')

        qs = Sensor.objects.filter(serial_number__iexact=serial_number, archived=False)

        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise forms.ValidationError("Сенсор з таким серійним номером вже зареєстровано в системі.")

        return serial_number

    def clean(self):
        cleaned_data = super().clean()

        offset_x = cleaned_data.get('offset_x')
        offset_y = cleaned_data.get('offset_y')
        sector = cleaned_data.get('sector')
        is_active = cleaned_data.get('is_active')

        if offset_x is not None and (offset_x < 0 or offset_x > 100):
            self.add_error('offset_x', "Координата X має бути в межах від 0 до 100%.")

        if offset_y is not None and (offset_y < 0 or offset_y > 100):
            self.add_error('offset_y', "Координата Y має бути в межах від 0 до 100%.")

        if not sector and is_active:
            self.add_error('is_active',
                           "Сенсор не може бути активним без прив'язки до сектора. Вимкніть його або оберіть сектор.")

        if sector and offset_x is not None and offset_y is not None and sector.polygon_coords:
            poly = Polygon(sector.polygon_coords)
            point = Point(offset_x, offset_y)
            if poly.is_valid and not poly.contains(point) and not poly.touches(point):
                self.add_error(
                    'offset_x',
                    f"Сенсор має бути встановлений всередині сектора «{sector.name}». "
                    f"Натисніть на мапі в межах підсвіченого полігону."
                )

        return cleaned_data

    class Meta:
        model = Sensor
        fields = ['type', 'sector', 'serial_number', 'offset_x', 'offset_y', 'is_active']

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
