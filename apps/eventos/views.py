from django.contrib import messages
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render

from .forms import EventoForm
from .models import Evento


def evento_list(request):
    """Lista os eventos cadastrados, com filtro opcional por status."""
    status_filtro = request.GET.get("status", "").strip()
    eventos = Evento.objects.all()
    if status_filtro:
        eventos = eventos.filter(status=status_filtro)

    context = {
        "eventos": eventos,
        "status_filtro": status_filtro,
        "status_choices": Evento.Status.choices,
    }
    return render(request, "eventos/evento_list.html", context)


def evento_detail(request, pk):
    """Exibe os detalhes do evento e a quantidade de compras vinculadas."""
    evento = get_object_or_404(Evento, pk=pk)
    total_compras = evento.compras.count()
    return render(
        request,
        "eventos/evento_detail.html",
        {"evento": evento, "total_compras": total_compras},
    )


def evento_create(request):
    """Cadastra um novo evento."""
    if request.method == "POST":
        form = EventoForm(request.POST)
        if form.is_valid():
            evento = form.save()
            messages.success(request, f"Evento '{evento.nome}' cadastrado com sucesso.")
            return redirect("eventos:list")
    else:
        form = EventoForm()

    return render(
        request,
        "eventos/evento_form.html",
        {"form": form, "titulo": "Novo Evento", "texto_botao": "Cadastrar"},
    )


def evento_update(request, pk):
    """Edita um evento existente preservando as reservas atuais."""
    evento = get_object_or_404(Evento, pk=pk)
    if request.method == "POST":
        form = EventoForm(request.POST, instance=evento)
        if form.is_valid():
            evento = form.save()
            messages.success(request, f"Evento '{evento.nome}' atualizado com sucesso.")
            return redirect("eventos:detail", pk=evento.pk)
    else:
        form = EventoForm(instance=evento)

    return render(
        request,
        "eventos/evento_form.html",
        {
            "form": form,
            "evento": evento,
            "titulo": f"Editar Evento: {evento.nome}",
            "texto_botao": "Salvar alterações",
        },
    )


def evento_delete(request, pk):
    """Exclui um evento caso não existam compras vinculadas."""
    evento = get_object_or_404(Evento, pk=pk)
    if request.method == "POST":
        nome = evento.nome
        try:
            evento.delete()
            messages.success(request, f"Evento '{nome}' excluído com sucesso.")
            return redirect("eventos:list")
        except ProtectedError:
            messages.error(
                request,
                "Não é possível excluir este evento pois já existem compras vinculadas.",
            )
            return redirect("eventos:detail", pk=evento.pk)

    return render(
        request,
        "eventos/evento_confirm_delete.html",
        {"evento": evento, "total_compras": evento.compras.count()},
    )
