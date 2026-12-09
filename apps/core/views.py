from django.db import connection
from django.db.models import Sum
from django.http import JsonResponse
from django.shortcuts import render

from apps.compras.models import Compra
from apps.eventos.models import Evento


def home(request):
    """Renderiza a página inicial com resumo real e próximos eventos disponíveis."""
    eventos_ativos = Evento.objects.filter(status=Evento.Status.ATIVO)
    proximos_eventos = list(
        eventos_ativos.filter(quantidade_disponivel__gt=0).order_by("data_horario")[:6]
    )
    total_ingressos_disponiveis = (
        eventos_ativos.aggregate(total=Sum("quantidade_disponivel"))["total"] or 0
    )

    context = {
        "proximos_eventos": proximos_eventos,
        "evento_destaque": proximos_eventos[0] if proximos_eventos else None,
        "total_eventos_ativos": eventos_ativos.count(),
        "total_ingressos_disponiveis": total_ingressos_disponiveis,
        "total_compras": Compra.objects.count(),
    }
    return render(request, "core/home.html", context)


def healthcheck(request):
    """Verifica a saúde da aplicação e a conexão com o banco de dados."""
    try:
        connection.ensure_connection()
        return JsonResponse({"status": "ok", "database": "connected"})
    except Exception as exc:
        return JsonResponse(
            {"status": "error", "database": "disconnected", "detail": str(exc)},
            status=503,
        )
