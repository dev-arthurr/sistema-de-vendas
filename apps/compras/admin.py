from django.contrib import admin

from .models import Compra, ErroProcessamento, Ingresso, Notificacao


@admin.register(Compra)
class CompraAdmin(admin.ModelAdmin):
    list_display = ("id", "codigo", "evento", "nome_cliente", "quantidade", "valor_total", "status", "criado_em")
    list_filter = ("status", "evento")
    search_fields = ("codigo", "nome_cliente", "email_cliente")


@admin.register(Ingresso)
class IngressoAdmin(admin.ModelAdmin):
    list_display = ("codigo", "compra", "evento", "numero_sequencial", "nome_cliente", "status", "emitido_em")
    list_filter = ("status", "evento")
    search_fields = ("codigo", "nome_cliente")


@admin.register(Notificacao)
class NotificacaoAdmin(admin.ModelAdmin):
    list_display = ("compra", "destinatario", "status", "enviado_em")
    list_filter = ("status",)


@admin.register(ErroProcessamento)
class ErroProcessamentoAdmin(admin.ModelAdmin):
    list_display = ("compra", "fila", "tentativa", "criado_em")
    list_filter = ("fila",)
