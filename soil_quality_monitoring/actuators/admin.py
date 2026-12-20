from django.contrib import admin

from actuators.models import Actuator, ActuatorCommand


@admin.register(Actuator)
class ActuatorAdmin(admin.ModelAdmin):
    list_display = ('serial_number', 'type', 'sector', 'mode', 'status', 'archived')
    list_filter = ('type', 'mode', 'status')


@admin.register(ActuatorCommand)
class ActuatorCommandAdmin(admin.ModelAdmin):
    list_display = ('actuator', 'user', 'duration', 'status', 'stop_reason', 'created_at')
    list_filter = ('status', 'stop_reason')
