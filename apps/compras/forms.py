from django import forms

from apps.eventos.models import Evento


class CompraForm(forms.Form):
    """Formulário para solicitação de compra de ingressos."""

    nome_cliente = forms.CharField(label="Nome completo", max_length=200)
    email_cliente = forms.EmailField(label="E-mail")
    evento = forms.ModelChoiceField(
        label="Evento desejado",
        queryset=Evento.objects.none(),
        empty_label="Selecione um evento",
    )
    quantidade = forms.IntegerField(
        label="Quantidade de ingressos",
        min_value=1,
        initial=1,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["evento"].queryset = Evento.objects.filter(
            status=Evento.Status.ATIVO,
            quantidade_disponivel__gt=0,
        )
