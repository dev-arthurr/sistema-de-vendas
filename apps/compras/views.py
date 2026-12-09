from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from apps.eventos.models import Evento

from .forms import CompraForm
from .models import Compra
from .services import CompraError, criar_compra


def vitrine_compra(request):
    """Exibe os eventos disponíveis e processa solicitações de compra."""
    eventos = Evento.objects.filter(
        status__in=[Evento.Status.ATIVO, Evento.Status.ESGOTADO]
    )

    if request.method == "POST":
        form = CompraForm(request.POST)
        if form.is_valid():
            try:
                compra = criar_compra(
                    evento_id=form.cleaned_data["evento"].pk,
                    nome_cliente=form.cleaned_data["nome_cliente"],
                    email_cliente=form.cleaned_data["email_cliente"],
                    quantidade=form.cleaned_data["quantidade"],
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
        evento_id = request.GET.get("evento")
        if evento_id and evento_id.isdigit():
            initial["evento"] = int(evento_id)
        form = CompraForm(initial=initial)

    return render(
        request,
        "compras/vitrine.html",
        {"eventos": eventos, "form": form},
    )


def compra_detail(request, codigo):
    """Exibe o resumo e o status atual de uma compra."""
    compra = get_object_or_404(
        Compra.objects.select_related("evento"),
        codigo=codigo,
    )
    return render(
        request,
        "compras/compra_detail.html",
        {"compra": compra},
    )


def compra_list(request):
    """Lista as compras recentes registradas no sistema."""
    compras = Compra.objects.select_related("evento")[:50]
    return render(
        request,
        "compras/compra_list.html",
        {"compras": compras},
    )
