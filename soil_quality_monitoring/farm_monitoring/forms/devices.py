from django import forms
from shapely.geometry import Point, Polygon

from farm_monitoring.models import Device


class DeviceForm(forms.ModelForm):
    def clean_serial_number(self):
        serial_number = self.cleaned_data.get('serial_number')

        for model in Device.__subclasses__():
            qs = model.objects.filter(serial_number__iexact=serial_number, archived=False)
            if model == self._meta.model and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError("Пристрій з таким серійним номером вже зареєстровано в системі.")

        return serial_number

    def clean(self):
        cleaned_data = super().clean()

        offset_x = cleaned_data.get('offset_x')
        offset_y = cleaned_data.get('offset_y')
        sector = cleaned_data.get('sector')

        if offset_x is not None and (offset_x < 0 or offset_x > 100):
            self.add_error('offset_x', "Координата X має бути в межах від 0 до 100%.")

        if offset_y is not None and (offset_y < 0 or offset_y > 100):
            self.add_error('offset_y', "Координата Y має бути в межах від 0 до 100%.")

        if sector and offset_x is not None and offset_y is not None and sector.polygon_coords:
            poly = Polygon(sector.polygon_coords)
            point = Point(offset_x, offset_y)
            if poly.is_valid and not poly.contains(point) and not poly.touches(point):
                self.add_error(
                    'offset_x',
                    f"Пристрій має бути встановлений всередині сектора «{sector.name}». "
                    f"Натисніть на мапі в межах підсвіченого полігону."
                )

        return cleaned_data
