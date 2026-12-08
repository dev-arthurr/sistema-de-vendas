from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q


class Evento(models.Model):
    """Evento disponível para venda de ingressos."""

    class Status(models.TextChoices):
        ATIVO = "ATIVO", "Ativo"
        ESGOTADO = "ESGOTADO", "Esgotado"
        ENCERRADO = "ENCERRADO", "Encerrado"
        CANCELADO = "CANCELADO", "Cancelado"

    nome = models.CharField("Nome", max_length=200)
    descricao = models.TextField("Descrição", blank=True)
    local = models.CharField("Local", max_length=255)
    data_horario = models.DateTimeField("Data e horário")
    valor_unitario = models.DecimalField(
        "Valor unitário",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    quantidade_total = models.PositiveIntegerField(
        "Quantidade total de ingressos",
        validators=[MinValueValidator(1)],
    )
    quantidade_disponivel = models.PositiveIntegerField("Quantidade disponível")
    status = models.CharField(
        "Status",
        max_length=20,
        choices=Status.choices,
        default=Status.ATIVO,
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["data_horario", "nome"]
        verbose_name = "Evento"
        verbose_name_plural = "Eventos"
        constraints = [
            models.CheckConstraint(
                condition=Q(quantidade_disponivel__gte=0),
                name="evento_qtd_disponivel_nao_negativa",
            ),
            models.CheckConstraint(
                condition=Q(quantidade_disponivel__lte=F("quantidade_total")),
                name="evento_qtd_disponivel_lte_total",
            ),
            models.CheckConstraint(
                condition=Q(quantidade_total__gte=1),
                name="evento_qtd_total_positiva",
            ),
            models.CheckConstraint(
                condition=Q(valor_unitario__gte=0),
                name="evento_valor_unitario_nao_negativo",
            ),
        ]

    def __str__(self):
        return f"{self.nome} ({self.get_status_display()})"

    @property
    def quantidade_reservada(self):
        return self.quantidade_total - self.quantidade_disponivel
