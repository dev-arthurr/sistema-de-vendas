from django.db.models import Q

from apps.compras.models import Compra, Ingresso
from apps.compras.services import CompraError, criar_compra
from apps.eventos.models import Evento

QUANTIDADES_SIMULACAO_PERMITIDAS = (10, 50, 100)

STATUS_PENDENTES = (
    Compra.Status.AGUARDANDO_PAGAMENTO,
    Compra.Status.PROCESSANDO_PAGAMENTO,
    Compra.Status.PAGAMENTO_APROVADO,
    Compra.Status.EMITINDO_INGRESSOS,
    Compra.Status.AGUARDANDO_NOTIFICACAO,
)


def obter_metricas_dashboard() -> dict:
    """Agrega os indicadores operacionais do painel administrativo."""
    return {
        "total_eventos": Evento.objects.count(),
        "total_compras": Compra.objects.count(),
        "compras_pendentes": Compra.objects.filter(status__in=STATUS_PENDENTES).count(),
        "compras_concluidas": Compra.objects.filter(
            status=Compra.Status.CONCLUIDO
        ).count(),
        "pagamentos_aprovados": Compra.objects.filter(
            pagamento_resultado="APROVADO"
        ).count(),
        "pagamentos_recusados": Compra.objects.filter(
            pagamento_resultado="RECUSADO"
        ).count(),
        "ingressos_emitidos": Ingresso.objects.count(),
        "compras_com_falhas": Compra.objects.filter(
            Q(status=Compra.Status.ERRO) | Q(erros__isnull=False)
        )
        .distinct()
        .count(),
    }


def simular_demanda(
    *,
    evento_id: int,
    quantidade_solicitacoes: int,
    ingressos_por_compra: int = 1,
    publicar_tarefa: bool = True,
) -> dict:
    """Gera múltiplas solicitações de compra respeitando regras de negócio e estoque."""
    if quantidade_solicitacoes not in QUANTIDADES_SIMULACAO_PERMITIDAS:
        raise ValueError("A simulação permite apenas 10, 50 ou 100 solicitações.")

    if ingressos_por_compra < 1:
        raise ValueError("A quantidade de ingressos por compra deve ser pelo menos 1.")

    criadas = 0
    rejeitadas = 0
    ultimo_erro = ""

    for indice in range(1, quantidade_solicitacoes + 1):
        try:
            criar_compra(
                evento_id=evento_id,
                nome_cliente=f"Cliente Carga #{indice}",
                email_cliente=f"carga{indice}@stagepass.local",
                quantidade=ingressos_por_compra,
                publicar_tarefa=publicar_tarefa,
            )
            criadas += 1
        except CompraError as exc:
            rejeitadas += 1
            ultimo_erro = str(exc)

    return {
        "solicitadas": quantidade_solicitacoes,
        "criadas": criadas,
        "rejeitadas": rejeitadas,
        "ultimo_erro": ultimo_erro,
    }
