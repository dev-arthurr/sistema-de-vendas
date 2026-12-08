from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render


def home(request):
    """Renderiza a página inicial do sistema."""
    return render(request, "core/home.html")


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
