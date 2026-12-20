from django.urls import path

from actuators import views

urlpatterns = [
    path('', views.ActuatorListView.as_view(), name='actuators'),
    path('create', views.ActuatorCreateView.as_view(), name='actuator_create'),
    path('update/<int:pk>', views.ActuatorUpdateView.as_view(), name='actuator_update'),
    path('delete/<int:pk>', views.ActuatorDeleteView.as_view(), name='actuator_delete'),
]
