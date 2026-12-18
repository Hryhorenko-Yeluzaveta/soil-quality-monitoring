import json

from django import forms
from shapely.geometry import Polygon

from farm_monitoring.models import Sector


class SectorCreateForm(forms.ModelForm):
    polygon_coords = forms.CharField(
        widget=forms.HiddenInput(attrs={'id': 'id_polygon_coords'}),
        required=True,
        error_messages={'required': "Намалюйте сектор на мапі."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk and self.instance.polygon_coords:
            self.fields['polygon_coords'].initial = json.dumps(self.instance.polygon_coords)

    def clean_name(self):
        name = self.cleaned_data.get('name')

        qs = Sector.objects.filter(name__iexact=name, archived=False)

        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise forms.ValidationError("Ділянка з такою назвою вже існує.")

        return name

    def clean_polygon_coords(self):
        raw = self.cleaned_data.get('polygon_coords')
        if not raw:
            raise forms.ValidationError("Намалюйте сектор на мапі.")

        try:
            coords = json.loads(raw)
        except (TypeError, ValueError):
            raise forms.ValidationError("Некоректний формат координат полігону.")

        if not isinstance(coords, list) or len(coords) < 3:
            raise forms.ValidationError("Сектор повинен мати щонайменше 3 точки.")

        normalized = []
        for point in coords:
            if not (isinstance(point, (list, tuple)) and len(point) == 2):
                raise forms.ValidationError("Некоректний формат точки полігону.")
            try:
                x, y = float(point[0]), float(point[1])
            except (TypeError, ValueError):
                raise forms.ValidationError("Координати точки повинні бути числами.")
            if not (0 <= x <= 100 and 0 <= y <= 100):
                raise forms.ValidationError("Координати точки повинні бути від 0 до 100%.")
            normalized.append([x, y])

        return normalized

    def clean(self):
        cleaned_data = super().clean()
        coords = cleaned_data.get('polygon_coords')
        if not coords:
            return cleaned_data

        new_poly = Polygon(coords)
        if not new_poly.is_valid:
            self.add_error('polygon_coords', "Полігон не може перетинати самого себе.")
            return cleaned_data

        existing = Sector.objects.filter(archived=False)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)

        for other in existing:
            if not other.polygon_coords:
                continue
            other_poly = Polygon(other.polygon_coords)
            if not other_poly.is_valid:
                continue
            if new_poly.intersects(other_poly) and not new_poly.touches(other_poly):
                raise forms.ValidationError(
                    f"Помилка розміщення! Ця ділянка перетинається з існуючою ділянкою «{other.name}»."
                )

        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.polygon_coords = self.cleaned_data['polygon_coords']
        if commit:
            instance.save()
        return instance

    class Meta:
        model = Sector
        fields = ['name', 'crop', 'polygon_coords']

        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Наприклад: Сектор А-1'
            }),
        }

        error_messages = {
            'name': {
                'required': "Будь ласка, введіть назву ділянки.",
                'max_length': "Назва занадто довга (максимум 50 символів).",
            },
        }


class SectorUpdateForm(SectorCreateForm):
    pass
