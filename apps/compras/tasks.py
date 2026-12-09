import random
import time

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Compra, Ingresso, Notificacao
from .services import devolver_reserva


def _aguardar_simulacao(min_seg: float, max_seg: float) -> None:
    """Simula tempo de processamento respeitando intervalos configurados."""
    atraso = random.uniform(min_seg, max_seg)
    if atraso > 0:
        time.sleep(atraso)


@shared_task
def processar_pagamento(compra_id: int) -> str:
    """Processa o pagamento de uma compra na fila 'pagamentos'."""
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

    aprovado = False if simular_recusa else (random.random() < settings.PAGAMENTO_TAXA_APROVACAO)

    with transaction.atomic():
        compra = Compra.objects.select_for_update().get(pk=compra_id)
        if compra.pagamento_processado_em is not None:
            return "IGNORADO"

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


@shared_task
def emitir_ingressos(compra_id: int) -> str:
    """Emite os ingressos individuais da compra na fila 'ingressos'."""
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


@shared_task
def enviar_notificacao(compra_id: int) -> str:
    """Registra a confirmação simulada ao cliente na fila 'notificacoes'."""
    with transaction.atomic():
        compra = Compra.objects.select_for_update().get(pk=compra_id)
        if compra.status != Compra.Status.AGUARDANDO_NOTIFICACAO:
            return "IGNORADO"

    _aguardar_simulacao(settings.NOTIFICACAO_DELAY_MIN, settings.NOTIFICACAO_DELAY_MAX)

    with transaction.atomic():
        compra = Compra.objects.select_for_update().select_related("evento").get(pk=compra_id)
        if compra.status == Compra.Status.CONCLUIDO:
            return "IGNORADO"
        if compra.status != Compra.Status.AGUARDANDO_NOTIFICACAO:
            return "IGNORADO"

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
