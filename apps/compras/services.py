from django.db import transaction

from apps.eventos.models import Evento

from .models import Compra


class CompraError(Exception):
    """Erro de regra de negócio ao registrar ou manipular uma compra."""


class EventoIndisponivelError(CompraError):
    """Evento inexistente ou indisponível para compra."""


class IngressosIndisponiveisError(CompraError):
    """Quantidade solicitada excede os ingressos disponíveis."""


def criar_compra(
    *,
    evento_id: int,
    nome_cliente: str,
    email_cliente: str,
    quantidade: int,
    simular_recusa: bool = False,
    simular_falha_etapa: str = "",
    tentativas_falha_simuladas: int = 0,
    publicar_tarefa: bool = True,
) -> Compra:
    """Reserva ingressos com lock transacional e registra a compra."""
    if quantidade < 1:
        raise CompraError("A quantidade deve ser de pelo menos 1 ingresso.")

    with transaction.atomic():
        try:
            evento = Evento.objects.select_for_update().get(pk=evento_id)
        except Evento.DoesNotExist as exc:
            raise EventoIndisponivelError("Evento não encontrado.") from exc

        if evento.status != Evento.Status.ATIVO:
            raise EventoIndisponivelError("Este evento não está disponível para venda.")

        if evento.quantidade_disponivel < quantidade:
            raise IngressosIndisponiveisError(
                f"Quantidade indisponível. Restam apenas {evento.quantidade_disponivel} ingresso(s)."
            )

        evento.quantidade_disponivel -= quantidade
        if evento.quantidade_disponivel == 0:
            evento.status = Evento.Status.ESGOTADO
        evento.save(update_fields=["quantidade_disponivel", "status", "atualizado_em"])

        valor_total = evento.valor_unitario * quantidade

        compra = Compra.objects.create(
            evento=evento,
            nome_cliente=nome_cliente.strip(),
            email_cliente=email_cliente.strip(),
            quantidade=quantidade,
            valor_total=valor_total,
            status=Compra.Status.AGUARDANDO_PAGAMENTO,
            simular_recusa=simular_recusa,
            simular_falha_etapa=simular_falha_etapa,
            tentativas_falha_simuladas=tentativas_falha_simuladas,
        )

        if publicar_tarefa:
            from .tasks import processar_pagamento

            transaction.on_commit(lambda: processar_pagamento.delay(compra.pk))

        return compra


def devolver_reserva(compra_id: int) -> bool:
    """Devolve ingressos reservados ao evento de forma idempotente."""
    with transaction.atomic():
        compra = Compra.objects.select_for_update().get(pk=compra_id)
        if compra.reserva_devolvida:
            return False

        evento = Evento.objects.select_for_update().get(pk=compra.evento_id)
        evento.quantidade_disponivel = min(
            evento.quantidade_total,
            evento.quantidade_disponivel + compra.quantidade,
        )
        if evento.status == Evento.Status.ESGOTADO and evento.quantidade_disponivel > 0:
            evento.status = Evento.Status.ATIVO
        evento.save(update_fields=["quantidade_disponivel", "status", "atualizado_em"])

        compra.reserva_devolvida = True
        compra.save(update_fields=["reserva_devolvida", "atualizado_em"])
        return True
