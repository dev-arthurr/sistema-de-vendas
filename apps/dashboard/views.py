from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.compras.models import Compra
from apps.eventos.models import Evento

from .services import obter_metricas_dashboard, simular_demanda


def _serializar_compras_recentes() -> list:
    """Serializa as 50 compras mais recentes para o painel em tempo real."""
    compras = Compra.objects.select_related("evento")[:50]
    return [
        {
            "codigo": str(compra.codigo),
            "codigo_curto": str(compra.codigo)[:12],
            "url_detalhe": reverse("compras:detalhe", args=[compra.codigo]),
            "nome_cliente": compra.nome_cliente,
            "evento_nome": compra.evento.nome,
            "quantidade": compra.quantidade,
            "valor_total": f"{compra.valor_total:.2f}",
            "status": compra.status,
            "status_display": compra.get_status_display(),
            "pagamento_resultado": compra.pagamento_resultado or "-",
            "criado_em": timezone.localtime(compra.criado_em).strftime(
                "%d/%m/%Y %H:%M:%S"
            ),
        }
        for compra in compras
    ]


def dashboard_home(request):
    """Renderiza o painel administrativo com KPIs, simulador e listagem de compras."""
    metricas = obter_metricas_dashboard()
    compras = Compra.objects.select_related("evento")[:50]
    eventos_ativos = Evento.objects.filter(
        status=Evento.Status.ATIVO,
        quantidade_disponivel__gt=0,
    )

    return render(
        request,
        "dashboard/index.html",
        {
            "metricas": metricas,
            "compras": compras,
            "eventos_ativos": eventos_ativos,
            "atualizado_em": timezone.localtime(timezone.now()).strftime(
                "%d/%m/%Y %H:%M:%S"
            ),
        },
    )


def dashboard_metrics_api(request):
    """Retorna métricas e listagem de compras em JSON para atualização automática."""
    response = JsonResponse(
        {
            "metricas": obter_metricas_dashboard(),
            "atualizado_em": timezone.localtime(timezone.now()).strftime(
                "%d/%m/%Y %H:%M:%S"
            ),
            "compras": _serializar_compras_recentes(),
        }
    )
    response["Cache-Control"] = "no-store"
    return response


@require_POST
def simular_demanda_view(request):
    """Dispara simulação controlada de 10, 50 ou 100 compras simultâneas."""
    try:
        evento_id = int(request.POST.get("evento_id", ""))
        quantidade_solicitacoes = int(request.POST.get("quantidade_solicitacoes", ""))
        ingressos_por_compra = int(request.POST.get("ingressos_por_compra") or 1)
    except (TypeError, ValueError):
        messages.error(
            request,
            "Informe um evento válido e uma quantidade permitida (10, 50 ou 100).",
        )
        return redirect("dashboard:index")

    try:
        resultado = simular_demanda(
            evento_id=evento_id,
            quantidade_solicitacoes=quantidade_solicitacoes,
            ingressos_por_compra=ingressos_por_compra,
        )
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("dashboard:index")

    if resultado["criadas"] > 0 and resultado["rejeitadas"] == 0:
        messages.success(
            request,
            f"Simulação concluída: {resultado['criadas']} solicitação(ões) registrada(s) e enfileirada(s).",
        )
    elif resultado["criadas"] > 0:
        messages.warning(
            request,
            f"Simulação parcial: {resultado['criadas']} criada(s) e {resultado['rejeitadas']} rejeitada(s). "
            f"Motivo: {resultado['ultimo_erro']}",
        )
    else:
        messages.error(
            request,
            f"Nenhuma solicitação pôde ser registrada ({resultado['rejeitadas']} rejeitada(s)). "
            f"Motivo: {resultado['ultimo_erro']}",
        )

    return redirect("dashboard:index")
