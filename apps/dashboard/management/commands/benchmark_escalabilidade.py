import base64
import json
import os
import time
import urllib.error
import urllib.request
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db.models import Max
from django.utils import timezone

from apps.compras.models import Compra, Ingresso
from apps.compras.services import criar_compra
from apps.eventos.models import Evento


class Command(BaseCommand):
    help = "Executa benchmark controlado de escalabilidade na fila de pagamentos."

    def add_arguments(self, parser):
        parser.add_argument(
            "--quantidade",
            type=int,
            default=10,
            help="Quantidade de solicitações de compra simultâneas (padrão: 10).",
        )
        parser.add_argument(
            "--timeout",
            type=int,
            default=240,
            help="Tempo máximo de espera em segundos (padrão: 240).",
        )
        parser.add_argument(
            "--manter-dados",
            action="store_true",
            help="Mantém o evento e as compras criadas no banco após o benchmark.",
        )

    def _consultar_fila_pagamentos(self) -> dict | None:
        host = os.getenv("RABBITMQ_HOST", "rabbitmq")
        user = os.getenv("RABBITMQ_DEFAULT_USER", "guest")
        password = os.getenv("RABBITMQ_DEFAULT_PASS", "guest")
        url = f"http://{host}:15672/api/queues/%2F/pagamentos"
        credencial = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Basic {credencial}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=2) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            return None

    def handle(self, *args, **options):
        quantidade = options["quantidade"]
        timeout = options["timeout"]
        manter_dados = options["manter_dados"]

        if quantidade < 1:
            self.stderr.write(self.style.ERROR("A quantidade deve ser maior que zero."))
            return

        evento = Evento.objects.create(
            nome=f"[Benchmark] Teste de Escalabilidade ({quantidade}x)",
            local="Ambiente Controlado",
            data_horario=timezone.now() + timedelta(days=30),
            valor_unitario=Decimal("100.00"),
            quantidade_total=quantidade,
            quantidade_disponivel=quantidade,
            status=Evento.Status.ATIVO,
        )

        status_finais = (
            Compra.Status.CONCLUIDO,
            Compra.Status.PAGAMENTO_RECUSADO,
            Compra.Status.ERRO,
        )

        try:
            self.stdout.write(
                f"Disparando {quantidade} solicitações de compra para o evento #{evento.pk}..."
            )
            inicio = time.monotonic()

            for i in range(1, quantidade + 1):
                criar_compra(
                    evento_id=evento.pk,
                    nome_cliente=f"Benchmark #{i}",
                    email_cliente=f"benchmark{i}@stagepass.local",
                    quantidade=1,
                    publicar_tarefa=True,
                )

            tempo_enfileiramento = time.monotonic() - inicio

            pico_ready_rmq = 0
            pico_unacked_rmq = 0
            pico_aguardando_db = 0
            consumidores_pagamentos = None
            instante_fim_pagamentos = None

            while True:
                decorrido = time.monotonic() - inicio
                qs_compras = Compra.objects.filter(evento=evento)

                pendentes = qs_compras.exclude(status__in=status_finais).count()
                aguardando_pag = qs_compras.filter(
                    status=Compra.Status.AGUARDANDO_PAGAMENTO
                ).count()
                pico_aguardando_db = max(pico_aguardando_db, aguardando_pag)

                if instante_fim_pagamentos is None:
                    pag_pendentes = qs_compras.filter(
                        pagamento_processado_em__isnull=True
                    ).count()
                    if pag_pendentes == 0:
                        instante_fim_pagamentos = time.monotonic() - inicio

                dados_rmq = self._consultar_fila_pagamentos()
                if dados_rmq:
                    pico_ready_rmq = max(
                        pico_ready_rmq, int(dados_rmq.get("messages_ready", 0))
                    )
                    pico_unacked_rmq = max(
                        pico_unacked_rmq,
                        int(dados_rmq.get("messages_unacknowledged", 0)),
                    )
                    consumidores_pagamentos = int(dados_rmq.get("consumers", 0))

                if pendentes == 0:
                    break

                if decorrido >= timeout:
                    self.stderr.write(
                        self.style.WARNING(
                            f"Timeout de {timeout}s atingido com {pendentes} compra(s) pendente(s)."
                        )
                    )
                    break

                time.sleep(0.5)

            tempo_total = time.monotonic() - inicio
            qs_final = Compra.objects.filter(evento=evento)
            concluidas = qs_final.filter(status=Compra.Status.CONCLUIDO).count()
            aprovadas = qs_final.filter(pagamento_resultado="APROVADO").count()
            recusadas = qs_final.filter(pagamento_resultado="RECUSADO").count()
            erros = qs_final.filter(status=Compra.Status.ERRO).count()

            if instante_fim_pagamentos is None:
                ultimo_pag = qs_final.aggregate(m=Max("pagamento_processado_em"))["m"]
                instante_fim_pagamentos = tempo_total if ultimo_pag else 0.0

            vazao_pag_min = (
                (quantidade / instante_fim_pagamentos) * 60.0
                if instante_fim_pagamentos > 0
                else 0.0
            )
            vazao_total_min = (quantidade / tempo_total) * 60.0 if tempo_total > 0 else 0.0

            self.stdout.write("")
            self.stdout.write("=== RESULTADO DO BENCHMARK DE ESCALABILIDADE ===")
            self.stdout.write(f"Solicitações disparadas        : {quantidade}")
            self.stdout.write(
                f"Consumidores fila pagamentos   : {consumidores_pagamentos if consumidores_pagamentos is not None else 'N/D'}"
            )
            self.stdout.write(f"Tempo de enfileiramento (HTTP) : {tempo_enfileiramento:.2f}s")
            self.stdout.write(f"Tempo etapa pagamentos         : {instante_fim_pagamentos:.2f}s")
            self.stdout.write(f"Tempo total ponta a ponta      : {tempo_total:.2f}s")
            self.stdout.write(
                f"Pico fila pagamentos (RabbitMQ): {pico_ready_rmq} ready / {pico_unacked_rmq} unacked"
            )
            self.stdout.write(f"Pico aguardando pagamento (DB) : {pico_aguardando_db}")
            self.stdout.write(f"Vazão etapa pagamentos         : {vazao_pag_min:.1f} compras/min")
            self.stdout.write(f"Vazão ponta a ponta            : {vazao_total_min:.1f} compras/min")
            self.stdout.write(
                f"Resumo final                   : {concluidas} concluídas | {aprovadas} aprovadas | {recusadas} recusadas | {erros} erro(s)"
            )
            self.stdout.write(
                f"RESUMO_CSV:{quantidade},{consumidores_pagamentos},{tempo_enfileiramento:.2f},{instante_fim_pagamentos:.2f},{tempo_total:.2f},{pico_ready_rmq},{pico_aguardando_db},{vazao_pag_min:.1f},{vazao_total_min:.1f}"
            )
        finally:
            if not manter_dados:
                Ingresso.objects.filter(evento=evento).delete()
                Compra.objects.filter(evento=evento).delete()
                evento.delete()
                self.stdout.write("Dados temporários do benchmark removidos.")
