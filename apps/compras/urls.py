from django.urls import path

from . import views

app_name = "compras"

urlpatterns = [
    path("", views.vitrine_compra, name="vitrine"),
    path("lista/", views.compra_list, name="lista"),
    path("<uuid:codigo>/", views.compra_detail, name="detalhe"),
    path("<uuid:codigo>/status/", views.compra_status_api, name="status_api"),
]
