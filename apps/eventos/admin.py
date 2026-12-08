from django.contrib import admin

from .models import Evento


@admin.register(Evento)
class EventoAdmin(admin.ModelAdmin):
    list_display = (
        "nome",
        "local",
        "data_horario",
        "valor_unitario",
        "quantidade_disponivel",
        "quantidade_total",
        "status",
    )
    list_filter = ("status", "data_horario")
    search_fields = ("nome", "local")
