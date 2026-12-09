import random
import time

from celery import shared_task
from celery.exceptions import Retry
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Compra, ErroProcessamento, Ingresso, Notificacao
from .services import devolver_reserva


class FalhaTemporariaSimulada(Exception):
    """Exceção controlada para simular falhas temporárias nas filas."""


def _aguardar_simulacao(min_seg: float, max_seg: float) -> None:
    """Simula tempo de processamento respeitando intervalos configurados."""
    atraso = random.uniform(min_seg, max_seg)
    if atraso > 0:
        time.sleep(atraso)


def _verificar_falha_simulada(compra: Compra, fila: str, tentativa_atual: int) -> None:
    """Dispara falha controlada caso configurada para a fila e tentativa atual."""
    if (
        compra.simular_falha_etapa == fila
        and tentativa_atual <= compra.tentativas_falha_simuladas
    ):
        raise FalhaTemporariaSimulada(
            f"Falha temporária simulada na fila '{fila}' (tentativa {tentativa_atual})."
        )


def _tratar_erro_tarefa(
    task_self,
    compra_id: int,
    fila: str,
    exc: Exception,
    devolver_se_esgotar: bool = False,
) -> str:
    """Registra o erro, agenda retry até o limite e marca ERRO se esgotar."""
    tentativa_atual = task_self.request.retries + 1
    ErroProcessamento.objects.create(
        compra_id=compra_id,
        fila=fila,
        tentativa=tentativa_atual,
        mensagem=str(exc),
    )

    if task_self.request.retries < task_self.max_retries:
        raise task_self.retry(exc=exc, countdown=settings.CELERY_RETRY_DELAY)

    with transaction.atomic():
        compra = Compra.objects.select_for_update().get(pk=compra_id)
        compra.status = Compra.Status.ERRO
        compra.save(update_fields=["status", "atualizado_em"])
        if devolver_se_esgotar:
            devolver_reserva(compra.pk)

    return "ERRO"


@shared_task(bind=True, max_retries=3, acks_late=True, reject_on_worker_lost=True)
def processar_pagamento(self, compra_id: int) -> str:
    """Processa o pagamento de uma compra na fila 'pagamentos'."""
    try:
        with transaction.atomic():
            compra = Compra.objects.select_for_update().get(pk=compra_id)
            if compra.pagamento_processado_em is not None or compra.status not in (
                Compra.Status.AGUARDANDO_PAGAMENTO,
                Compra.Status.PROCESSANDO_PAGAMENTO,
            ):
                return "IGNORADO"

            compra.status = Compra.Status.PROCESSANDO_PAGAMENTO
            compra.save(update_fields=["status", "atualizado_em"])
            simular_recusa = compra.simular_recusa

        _aguardar_simulacao(settings.PAGAMENTO_DELAY_MIN, settings.PAGAMENTO_DELAY_MAX)

        with transaction.atomic():
            compra = Compra.objects.select_for_update().get(pk=compra_id)
            if compra.pagamento_processado_em is not None:
                return "IGNORADO"

            _verificar_falha_simulada(compra, "pagamentos", self.request.retries + 1)

            aprovado = (
                False
                if simular_recusa
                else (random.random() < settings.PAGAMENTO_TAXA_APROVACAO)
            )
            compra.pagamento_processado_em = timezone.now()

            if aprovado:
                compra.status = Compra.Status.PAGAMENTO_APROVADO
                compra.pagamento_resultado = "APROVADO"
                compra.save(
                    update_fields=[
                        "status",
                        "pagamento_resultado",
                        "pagamento_processado_em",
                        "atualizado_em",
                    ]
                )
                transaction.on_commit(lambda: emitir_ingressos.delay(compra.pk))
                return "APROVADO"

            compra.status = Compra.Status.PAGAMENTO_RECUSADO
            compra.pagamento_resultado = "RECUSADO"
            compra.save(
                update_fields=[
                    "status",
                    "pagamento_resultado",
                    "pagamento_processado_em",
                    "atualizado_em",
                ]
            )
            devolver_reserva(compra.pk)
            return "RECUSADO"
    except Retry:
        raise
    except Exception as exc:
        return _tratar_erro_tarefa(
            self,
            compra_id,
            "pagamentos",
            exc,
            devolver_se_esgotar=True,
        )


@shared_task(bind=True, max_retries=3, acks_late=True, reject_on_worker_lost=True)
def emitir_ingressos(self, compra_id: int) -> str:
    """Emite os ingressos individuais da compra na fila 'ingressos'."""
    try:
        with transaction.atomic():
            compra = Compra.objects.select_for_update().get(pk=compra_id)
            if compra.status not in (
                Compra.Status.PAGAMENTO_APROVADO,
                Compra.Status.EMITINDO_INGRESSOS,
            ):
                return "IGNORADO"

            compra.status = Compra.Status.EMITINDO_INGRESSOS
            compra.save(update_fields=["status", "atualizado_em"])

        _aguardar_simulacao(settings.EMISSAO_DELAY_MIN, settings.EMISSAO_DELAY_MAX)

        with transaction.atomic():
            compra = Compra.objects.select_for_update().get(pk=compra_id)
            if compra.status != Compra.Status.EMITINDO_INGRESSOS:
                return "IGNORADO"

            _verificar_falha_simulada(compra, "ingressos", self.request.retries + 1)

            for seq in range(1, compra.quantidade + 1):
                Ingresso.objects.get_or_create(
                    compra=compra,
                    numero_sequencial=seq,
                    defaults={
                        "evento": compra.evento,
                        "nome_cliente": compra.nome_cliente,
                        "status": Ingresso.Status.EMITIDO,
                    },
                )

            compra.status = Compra.Status.AGUARDANDO_NOTIFICACAO
            compra.save(update_fields=["status", "atualizado_em"])
            transaction.on_commit(lambda: enviar_notificacao.delay(compra.pk))
            return "EMITIDO"
    except Retry:
        raise
    except Exception as exc:
        return _tratar_erro_tarefa(
            self,
            compra_id,
            "ingressos",
            exc,
            devolver_se_esgotar=False,
        )


@shared_task(bind=True, max_retries=3, acks_late=True, reject_on_worker_lost=True)
def enviar_notificacao(self, compra_id: int) -> str:
    """Registra a confirmação simulada ao cliente na fila 'notificacoes'."""
    try:
        with transaction.atomic():
            compra = Compra.objects.select_for_update().get(pk=compra_id)
            if compra.status != Compra.Status.AGUARDANDO_NOTIFICACAO:
                return "IGNORADO"

        _aguardar_simulacao(
            settings.NOTIFICACAO_DELAY_MIN, settings.NOTIFICACAO_DELAY_MAX
        )

        with transaction.atomic():
            compra = (
                Compra.objects.select_for_update()
                .select_related("evento")
                .get(pk=compra_id)
            )
            if compra.status == Compra.Status.CONCLUIDO:
                return "IGNORADO"
            if compra.status != Compra.Status.AGUARDANDO_NOTIFICACAO:
                return "IGNORADO"

            _verificar_falha_simulada(compra, "notificacoes", self.request.retries + 1)

            codigos = list(compra.ingressos.values_list("codigo", flat=True))
            codigos_str = ", ".join(str(c) for c in codigos)
            mensagem = (
                f"Olá {compra.nome_cliente}, sua compra para '{compra.evento.nome}' foi confirmada! "
                f"Quantidade: {compra.quantidade} ingresso(s). Códigos: {codigos_str}."
            )

            Notificacao.objects.get_or_create(
                compra=compra,
                defaults={
                    "destinatario": compra.email_cliente,
                    "mensagem": mensagem,
                    "status": Notificacao.Status.ENVIADA,
                },
            )

            compra.status = Compra.Status.CONCLUIDO
            compra.save(update_fields=["status", "atualizado_em"])
            return "CONCLUIDO"
    except Retry:
        raise
    except Exception as exc:
        return _tratar_erro_tarefa(
            self,
            compra_id,
            "notificacoes",
            exc,
            devolver_se_esgotar=False,
        )
