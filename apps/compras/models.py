import uuid
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class Compra(models.Model):
    """Solicitação de compra de ingressos vinculada a um evento."""

    class Status(models.TextChoices):
        AGUARDANDO_PAGAMENTO = "AGUARDANDO_PAGAMENTO", "Aguardando pagamento"
        PROCESSANDO_PAGAMENTO = "PROCESSANDO_PAGAMENTO", "Processando pagamento"
        PAGAMENTO_APROVADO = "PAGAMENTO_APROVADO", "Pagamento aprovado"
        PAGAMENTO_RECUSADO = "PAGAMENTO_RECUSADO", "Pagamento recusado"
        EMITINDO_INGRESSOS = "EMITINDO_INGRESSOS", "Emitindo ingressos"
        AGUARDANDO_NOTIFICACAO = "AGUARDANDO_NOTIFICACAO", "Aguardando notificação"
        CONCLUIDO = "CONCLUIDO", "Concluído"
        ERRO = "ERRO", "Erro"

    codigo = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    evento = models.ForeignKey(
        "eventos.Evento",
        on_delete=models.PROTECT,
        related_name="compras",
    )
    nome_cliente = models.CharField("Nome completo", max_length=200)
    email_cliente = models.EmailField("E-mail")
    quantidade = models.PositiveIntegerField(
        "Quantidade",
        validators=[MinValueValidator(1)],
    )
    valor_total = models.DecimalField(
        "Valor total",
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    status = models.CharField(
        "Status",
        max_length=30,
        choices=Status.choices,
        default=Status.AGUARDANDO_PAGAMENTO,
    )
    pagamento_resultado = models.CharField(max_length=20, blank=True, default="")
    pagamento_processado_em = models.DateTimeField(null=True, blank=True)
    reserva_devolvida = models.BooleanField(default=False)
    simular_recusa = models.BooleanField(default=False)
    simular_falha_etapa = models.CharField(max_length=20, blank=True, default="")
    tentativas_falha_simuladas = models.PositiveIntegerField(default=0)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-criado_em"]
        verbose_name = "Compra"
        verbose_name_plural = "Compras"
        constraints = [
            models.CheckConstraint(
                condition=Q(quantidade__gte=1),
                name="compra_quantidade_positiva",
            ),
            models.CheckConstraint(
                condition=Q(valor_total__gte=0),
                name="compra_valor_total_nao_negativo",
            ),
        ]

    def __str__(self):
        return f"Compra {self.codigo} - {self.nome_cliente} ({self.status})"


class Ingresso(models.Model):
    """Ingresso individual emitido após aprovação do pagamento."""

    class Status(models.TextChoices):
        EMITIDO = "EMITIDO", "Emitido"
        UTILIZADO = "UTILIZADO", "Utilizado"
        CANCELADO = "CANCELADO", "Cancelado"

    codigo = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    compra = models.ForeignKey(
        Compra,
        on_delete=models.CASCADE,
        related_name="ingressos",
    )
    evento = models.ForeignKey(
        "eventos.Evento",
        on_delete=models.PROTECT,
        related_name="ingressos",
    )
    numero_sequencial = models.PositiveIntegerField()
    nome_cliente = models.CharField(max_length=200)
    emitido_em = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.EMITIDO,
    )

    class Meta:
        ordering = ["numero_sequencial"]
        verbose_name = "Ingresso"
        verbose_name_plural = "Ingressos"
        constraints = [
            models.UniqueConstraint(
                fields=["compra", "numero_sequencial"],
                name="ingresso_unico_por_compra_sequencia",
            ),
        ]

    def __str__(self):
        return f"Ingresso #{self.numero_sequencial} - {self.codigo}"


class Notificacao(models.Model):
    """Registro de notificação enviada ao cliente após emissão."""

    class Status(models.TextChoices):
        PENDENTE = "PENDENTE", "Pendente"
        ENVIADA = "ENVIADA", "Enviada"
        FALHA = "FALHA", "Falha"

    compra = models.OneToOneField(
        Compra,
        on_delete=models.CASCADE,
        related_name="notificacao",
    )
    destinatario = models.EmailField()
    mensagem = models.TextField()
    enviado_em = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ENVIADA,
    )

    class Meta:
        ordering = ["-enviado_em"]
        verbose_name = "Notificação"
        verbose_name_plural = "Notificações"

    def __str__(self):
        return f"Notificação {self.destinatario} ({self.status})"


class ErroProcessamento(models.Model):
    """Log de erros ocorridos durante o processamento assíncrono."""

    compra = models.ForeignKey(
        Compra,
        on_delete=models.CASCADE,
        related_name="erros",
    )
    fila = models.CharField(max_length=30)
    tentativa = models.PositiveIntegerField(default=1)
    mensagem = models.TextField()
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em"]
        verbose_name = "Erro de processamento"
        verbose_name_plural = "Erros de processamento"

    def __str__(self):
        return f"Erro [{self.fila}] tentativa {self.tentativa} - Compra {self.compra_id}"
