from django import forms
from django.core.exceptions import ValidationError

from .models import Evento


class EventoForm(forms.ModelForm):
    """Formulário de criação e edição de eventos preservando reservas existentes."""

    class Meta:
        model = Evento
        fields = [
            "nome",
            "descricao",
            "local",
            "data_horario",
            "valor_unitario",
            "quantidade_total",
            "status",
        ]
        widgets = {
            "descricao": forms.Textarea(attrs={"rows": 3}),
            "data_horario": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["data_horario"].input_formats = ["%Y-%m-%dT%H:%M"]
        if self.instance.pk:
            self._reservados = (
                self.instance.quantidade_total - self.instance.quantidade_disponivel
            )
        else:
            self._reservados = 0

    def clean_quantidade_total(self):
        quantidade_total = self.cleaned_data["quantidade_total"]
        if self.instance.pk and quantidade_total < self._reservados:
            raise ValidationError(
                f"A quantidade total não pode ser menor que os {self._reservados} "
                "ingressos já reservados."
            )
        return quantidade_total

    def save(self, commit=True):
        evento = super().save(commit=False)
        if self.instance.pk:
            evento.quantidade_disponivel = evento.quantidade_total - self._reservados
        else:
            evento.quantidade_disponivel = evento.quantidade_total
        if commit:
            evento.save()
        return evento
