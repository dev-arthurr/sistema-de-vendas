from django.contrib import messages
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.eventos.models import Evento

from .forms import CompraForm
from .models import Compra, Notificacao
from .services import CompraError, criar_compra

STATUS_FINAIS = (
    Compra.Status.CONCLUIDO,
    Compra.Status.PAGAMENTO_RECUSADO,
    Compra.Status.ERRO,
)


def vitrine_compra(request):
    """Exibe os eventos disponíveis e processa solicitações de compra."""
    busca = request.GET.get("q", "").strip()
    eventos = Evento.objects.filter(
        status__in=[Evento.Status.ATIVO, Evento.Status.ESGOTADO]
    )
    if busca:
        eventos = eventos.filter(Q(nome__icontains=busca) | Q(local__icontains=busca))

    evento_selecionado_id = request.GET.get("evento", "").strip()

    if request.method == "POST":
        form = CompraForm(request.POST)
        if form.is_valid():
            try:
                compra = criar_compra(
                    evento_id=form.cleaned_data["evento"].pk,
                    nome_cliente=form.cleaned_data["nome_cliente"],
                    email_cliente=form.cleaned_data["email_cliente"],
                    quantidade=form.cleaned_data["quantidade"],
                    simular_recusa=form.cleaned_data.get("simular_recusa", False),
                    simular_falha_etapa=form.cleaned_data.get("simular_falha_etapa", ""),
                    tentativas_falha_simuladas=form.cleaned_data.get(
                        "tentativas_falha_simuladas", 0
                    ),
                )
                messages.success(
                    request,
                    f"Compra registrada ({compra.codigo}). Ingressos reservados!",
                )
                return redirect("compras:detalhe", codigo=compra.codigo)
            except CompraError as exc:
                form.add_error(None, str(exc))
                messages.error(request, str(exc))
    else:
        initial = {}
        if evento_selecionado_id.isdigit():
            initial["evento"] = int(evento_selecionado_id)
        form = CompraForm(initial=initial)

    return render(
        request,
        "compras/vitrine.html",
        {
            "eventos": eventos,
            "form": form,
            "busca": busca,
            "evento_selecionado_id": int(evento_selecionado_id) if evento_selecionado_id.isdigit() else None,
        },
    )


def compra_detail(request, codigo):
    """Exibe o resumo, status atual, ingressos emitidos e notificação da compra."""
    compra = get_object_or_404(
        Compra.objects.select_related("evento"),
        codigo=codigo,
    )
    ingressos = compra.ingressos.all()
    notificacao = Notificacao.objects.filter(compra=compra).first()
    erros = compra.erros.all()
    return render(
        request,
        "compras/compra_detail.html",
        {
            "compra": compra,
            "compra_finalizada": compra.status in STATUS_FINAIS,
            "ingressos": ingressos,
            "notificacao": notificacao,
            "erros": erros,
        },
    )


def compra_status_api(request, codigo):
    """Retorna o andamento atual da compra em JSON para atualização em tempo real."""
    compra = get_object_or_404(
        Compra.objects.select_related("evento"),
        codigo=codigo,
    )
    ingressos = [
        {
            "numero_sequencial": ingresso.numero_sequencial,
            "codigo": str(ingresso.codigo),
            "nome_cliente": ingresso.nome_cliente,
            "emitido_em": timezone.localtime(ingresso.emitido_em).strftime("%d/%m/%Y %H:%M:%S"),
            "status": ingresso.status,
            "status_display": ingresso.get_status_display(),
        }
        for ingresso in compra.ingressos.all()
    ]

    notificacao_obj = Notificacao.objects.filter(compra=compra).first()
    notificacao = None
    if notificacao_obj:
        notificacao = {
            "destinatario": notificacao_obj.destinatario,
            "mensagem": notificacao_obj.mensagem,
            "enviado_em": timezone.localtime(notificacao_obj.enviado_em).strftime("%d/%m/%Y %H:%M:%S"),
            "status": notificacao_obj.status,
            "status_display": notificacao_obj.get_status_display(),
        }

    erros = [
        {
            "fila": erro.fila,
            "tentativa": erro.tentativa,
            "mensagem": erro.mensagem,
            "criado_em": timezone.localtime(erro.criado_em).strftime("%d/%m/%Y %H:%M:%S"),
        }
        for erro in compra.erros.all()
    ]

    response = JsonResponse(
        {
            "codigo": str(compra.codigo),
            "status": compra.status,
            "status_display": compra.get_status_display(),
            "finalizado": compra.status in STATUS_FINAIS,
            "pagamento_resultado": compra.pagamento_resultado,
            "reserva_devolvida": compra.reserva_devolvida,
            "atualizado_em": timezone.localtime(compra.atualizado_em).strftime("%d/%m/%Y %H:%M:%S"),
            "ingressos": ingressos,
            "notificacao": notificacao,
            "erros": erros,
        }
    )
    response["Cache-Control"] = "no-store"
    return response


def compra_list(request):
    """Lista as compras recentes registradas no sistema."""
    compras = Compra.objects.select_related("evento")[:50]
    return render(
        request,
        "compras/compra_list.html",
        {"compras": compras},
    )
