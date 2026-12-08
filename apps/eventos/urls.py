from django.urls import path

from . import views

app_name = "eventos"

urlpatterns = [
    path("", views.evento_list, name="list"),
    path("novo/", views.evento_create, name="create"),
    path("<int:pk>/", views.evento_detail, name="detail"),
    path("<int:pk>/editar/", views.evento_update, name="update"),
    path("<int:pk>/excluir/", views.evento_delete, name="delete"),
]
