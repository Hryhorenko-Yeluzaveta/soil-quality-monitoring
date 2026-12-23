from django.urls import path

from actuators import views

urlpatterns = [
    path('', views.ActuatorListView.as_view(), name='actuators'),
    path('create', views.ActuatorCreateView.as_view(), name='actuator_create'),
    path('update/<int:pk>', views.ActuatorUpdateView.as_view(), name='actuator_update'),
    path('delete/<int:pk>', views.ActuatorDeleteView.as_view(), name='actuator_delete'),
    path('<int:pk>/start', views.start_view, name='actuator_start'),
    path('<int:pk>/stop', views.stop_view, name='actuator_stop'),
    path('<int:pk>/repair', views.ActuatorRepairView.as_view(), name='actuator_repair'),
    path('state', views.api_actuators_state, name='actuators_state'),
]
