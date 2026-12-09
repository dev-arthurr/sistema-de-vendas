from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.core.urls")),
    path("eventos/", include("apps.eventos.urls")),
    path("compras/", include("apps.compras.urls")),
    path("dashboard/", include("apps.dashboard.urls")),
]
