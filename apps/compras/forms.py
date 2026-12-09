from django import forms

from apps.eventos.models import Evento


class CompraForm(forms.Form):
    """Formulário para solicitação de compra de ingressos."""

    FILA_FALHA_CHOICES = [
        ("", "Nenhuma"),
        ("pagamentos", "Fila: pagamentos"),
        ("ingressos", "Fila: ingressos"),
        ("notificacoes", "Fila: notificacoes"),
    ]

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
    simular_recusa = forms.BooleanField(
        label="Simular pagamento recusado",
        required=False,
    )
    simular_falha_etapa = forms.ChoiceField(
        label="Simular falha temporária na fila",
        required=False,
        choices=FILA_FALHA_CHOICES,
    )
    tentativas_falha_simuladas = forms.IntegerField(
        label="Qtd. de falhas antes de recuperar",
        required=False,
        min_value=0,
        max_value=5,
        initial=0,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["evento"].queryset = Evento.objects.filter(
            status=Evento.Status.ATIVO,
            quantidade_disponivel__gt=0,
        )

    def clean(self):
        cleaned_data = super().clean()
        fila = cleaned_data.get("simular_falha_etapa") or ""
        tentativas = cleaned_data.get("tentativas_falha_simuladas") or 0
        if fila and tentativas == 0:
            cleaned_data["tentativas_falha_simuladas"] = 2
        elif not fila:
            cleaned_data["tentativas_falha_simuladas"] = 0
        return cleaned_data
