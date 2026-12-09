from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.dashboard_home, name="index"),
    path("api/metrics/", views.dashboard_metrics_api, name="metrics_api"),
    path("simular/", views.simular_demanda_view, name="simular"),
]
