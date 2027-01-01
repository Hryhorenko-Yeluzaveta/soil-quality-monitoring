from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path, include
from django.views.generic import TemplateView

from actuators import views as actuator_views
from analytics.views import AnalyticsExportView, AnalyticsView
from farm_monitoring.views import crops, api, sensors, sectors, users
from farm_monitoring.views.sectors import api_realtime_measurements

urlpatterns = [
    path('', TemplateView.as_view(template_name='index.html'), name='index'),
    path('login/', LoginView.as_view(template_name='login.html', redirect_authenticated_user=True), name='login'),
    path('logout/', LogoutView.as_view(next_page='login'), name='logout'),
    path('users/', users.UserListView.as_view(), name='users'),
    path('users/delete/<int:pk>', users.UserDeleteView.as_view(), name='user_delete'),
    path('users/create/', users.UserCreateView.as_view(), name='user_create'),
    path('users/update/<int:pk>', users.UserUpdateView.as_view(), name='user_update'),
    path('dashboard/', sectors.SectorListView.as_view(), name="dashboard"),
    # Crops urls
    path('crops/', crops.CropListView.as_view(), name='crops'),
    path('crops/create', crops.CropCreateView.as_view()),
    path('crops/update/<int:pk>', crops.CropUpdateView.as_view(), name='crop_update'),
    path('crops/delete/<int:pk>', crops.CropDeleteView.as_view(), name='crop_delete'),
    # Sensors urls
    path('sensors/', sensors.SensorListView.as_view(), name='sensors'),
    path('sensors/create', sensors.SensorCreateView.as_view()),
    path('sensors/update/<int:pk>', sensors.SensorUpdateView.as_view(), name='sensor_update'),
    path('sensors/delete/<int:pk>', sensors.SensorDeleteView.as_view(), name='sensor_delete'),
    path('sensors/storage', sensors.SensorStorageView.as_view(), name='sensor_storage_all'),
    path('sensors/storage/<int:pk>', sensors.SensorStorageView.as_view(), name='sensor_storage'),
    path('sensors/repair/<int:pk>', sensors.SensorRepairView.as_view(), name='sensor_repair'),
    path('sensors/calibration', sensors.SensorCalibrationView.as_view(), name='sensor_calibration_all'),
    path('sensors/calibration/<int:pk>', sensors.SensorCalibrationView.as_view(), name='sensor_calibration'),
    # Sector urls
    path('sectors/create', sectors.SectorCreateView.as_view(), name="sector_create"),
    path('sectors/update/<int:pk>', sectors.SectorUpdateView.as_view(), name="sector_update"),
    path('sectors/delete/<int:pk>', sectors.SectorDeleteView.as_view(), name="sector_delete"),

    path('actuators/', include('actuators.urls')),
    path('analytics/', AnalyticsView.as_view(), name='analytics'),
    path('analytics/export/', AnalyticsExportView.as_view(), name='analytics_export'),

    path('api/sensors', api.get_active_sensors, name='get_sensors'),
    path('api/actuators', actuator_views.api_actuators, name='get_actuators'),
    path('api/sectors/realtime/', api_realtime_measurements, name='api_realtime_sectors'),
    path('admin/', admin.site.urls),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
