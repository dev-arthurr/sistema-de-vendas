import threading
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.eventos.models import Evento

from .models import Compra, ErroProcessamento, Ingresso, Notificacao
from .services import CompraError, EventoIndisponivelError, criar_compra, devolver_reserva
from .tasks import emitir_ingressos, enviar_notificacao, processar_pagamento


class ComprasModelsConstraintsTestCase(TestCase):
    """Testes das constraints de integridade de Compra e Ingresso."""

    def setUp(self):
        self.evento = Evento.objects.create(
            nome="Teatro Municipal",
            local="Centro",
            data_horario=timezone.now() + timedelta(days=7),
            valor_unitario=Decimal("80.00"),
            quantidade_total=50,
            quantidade_disponivel=48,
        )
        self.compra = Compra.objects.create(
            evento=self.evento,
            nome_cliente="João Souza",
            email_cliente="joao@example.com",
            quantidade=2,
            valor_total=Decimal("160.00"),
        )

    def test_status_inicial_compra_aguardando_pagamento(self):
        self.assertEqual(self.compra.status, Compra.Status.AGUARDANDO_PAGAMENTO)

    def test_impede_ingresso_duplicado_na_mesma_compra_e_sequencia(self):
        Ingresso.objects.create(
            compra=self.compra,
            evento=self.evento,
            numero_sequencial=1,
            nome_cliente=self.compra.nome_cliente,
        )
        with self.assertRaises(IntegrityError):
            Ingresso.objects.create(
                compra=self.compra,
                evento=self.evento,
                numero_sequencial=1,
                nome_cliente=self.compra.nome_cliente,
            )


class CompraFluxoTestCase(TestCase):
    """Testes de vitrine, reserva de ingressos e devolução idempotente."""

    def setUp(self):
        self.evento = Evento.objects.create(
            nome="Show Eletrônico",
            local="Pavilhão 1",
            data_horario=timezone.now() + timedelta(days=15),
            valor_unitario=Decimal("100.00"),
            quantidade_total=10,
            quantidade_disponivel=10,
            status=Evento.Status.ATIVO,
        )

    def test_vitrine_lista_eventos_ativos(self):
        response = self.client.get(reverse("compras:vitrine"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Show Eletrônico")

    def test_compra_valida_reserva_ingressos_e_calcula_valor_total(self):
        response = self.client.post(
            reverse("compras:vitrine"),
            data={
                "nome_cliente": "Ana Paula",
                "email_cliente": "ana@example.com",
                "evento": self.evento.pk,
                "quantidade": 3,
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        compra = Compra.objects.get(email_cliente="ana@example.com")
        self.assertEqual(compra.valor_total, Decimal("300.00"))
        self.assertEqual(compra.status, Compra.Status.AGUARDANDO_PAGAMENTO)

        self.evento.refresh_from_db()
        self.assertEqual(self.evento.quantidade_disponivel, 7)
        self.assertEqual(self.evento.status, Evento.Status.ATIVO)

    def test_compra_ultima_unidade_muda_evento_para_esgotado(self):
        self.client.post(
            reverse("compras:vitrine"),
            data={
                "nome_cliente": "Carlos Lima",
                "email_cliente": "carlos@example.com",
                "evento": self.evento.pk,
                "quantidade": 10,
            },
        )
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.quantidade_disponivel, 0)
        self.assertEqual(self.evento.status, Evento.Status.ESGOTADO)

    def test_compra_acima_da_disponibilidade_falha_sem_reservar(self):
        response = self.client.post(
            reverse("compras:vitrine"),
            data={
                "nome_cliente": "Pedro Alves",
                "email_cliente": "pedro@example.com",
                "evento": self.evento.pk,
                "quantidade": 15,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Quantidade indisponível")
        self.assertFalse(Compra.objects.filter(email_cliente="pedro@example.com").exists())
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.quantidade_disponivel, 10)

    def test_compra_evento_cancelado_lanca_erro(self):
        self.evento.status = Evento.Status.CANCELADO
        self.evento.save()

        with self.assertRaises(EventoIndisponivelError):
            criar_compra(
                evento_id=self.evento.pk,
                nome_cliente="Lucas",
                email_cliente="lucas@example.com",
                quantidade=1,
            )

    def test_devolver_reserva_eh_idempotente(self):
        compra = criar_compra(
            evento_id=self.evento.pk,
            nome_cliente="Marina Costa",
            email_cliente="marina@example.com",
            quantidade=10,
            publicar_tarefa=False,
        )
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.quantidade_disponivel, 0)
        self.assertEqual(self.evento.status, Evento.Status.ESGOTADO)

        primeira_vez = devolver_reserva(compra.pk)
        segunda_vez = devolver_reserva(compra.pk)

        self.assertTrue(primeira_vez)
        self.assertFalse(segunda_vez)

        self.evento.refresh_from_db()
        self.assertEqual(self.evento.quantidade_disponivel, 10)
        self.assertEqual(self.evento.status, Evento.Status.ATIVO)


class CompraConcorrenciaTestCase(TransactionTestCase):
    """Testa compras simultâneas reais no PostgreSQL usando select_for_update."""

    def test_compras_simultaneas_nao_excedem_disponibilidade(self):
        evento = Evento.objects.create(
            nome="Festival Concorrência",
            local="Arena",
            data_horario=timezone.now() + timedelta(days=20),
            valor_unitario=Decimal("50.00"),
            quantidade_total=5,
            quantidade_disponivel=5,
            status=Evento.Status.ATIVO,
        )

        total_threads = 10
        barreira = threading.Barrier(total_threads)
        sucessos = []
        falhas = []
        trava_lista = threading.Lock()

        def tentar_comprar(indice):
            try:
                barreira.wait(timeout=10)
                compra = criar_compra(
                    evento_id=evento.pk,
                    nome_cliente=f"Cliente {indice}",
                    email_cliente=f"cliente{indice}@example.com",
                    quantidade=1,
                    publicar_tarefa=False,
                )
                with trava_lista:
                    sucessos.append(compra.pk)
            except CompraError as exc:
                with trava_lista:
                    falhas.append(str(exc))
            finally:
                connections.close_all()

        threads = [
            threading.Thread(target=tentar_comprar, args=(i,))
            for i in range(total_threads)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        evento.refresh_from_db()
        self.assertEqual(len(sucessos), 5)
        self.assertEqual(len(falhas), 5)
        self.assertEqual(Compra.objects.filter(evento=evento).count(), 5)
        self.assertEqual(evento.quantidade_disponivel, 0)
        self.assertEqual(evento.status, Evento.Status.ESGOTADO)



@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    PAGAMENTO_DELAY_MIN=0,
    PAGAMENTO_DELAY_MAX=0,
    EMISSAO_DELAY_MIN=0,
    EMISSAO_DELAY_MAX=0,
    NOTIFICACAO_DELAY_MIN=0,
    NOTIFICACAO_DELAY_MAX=0,
)
class FluxoAssincronoTestCase(TransactionTestCase):
    """Testa o encadeamento completo das tasks Celery (aprovação, recusa e rotas)."""

    def setUp(self):
        self.evento = Evento.objects.create(
            nome="Festival Assíncrono",
            local="Arena StagePass",
            data_horario=timezone.now() + timedelta(days=12),
            valor_unitario=Decimal("90.00"),
            quantidade_total=5,
            quantidade_disponivel=5,
            status=Evento.Status.ATIVO,
        )

    @override_settings(PAGAMENTO_TAXA_APROVACAO=1.0)
    def test_fluxo_completo_pagamento_aprovado(self):
        compra = criar_compra(
            evento_id=self.evento.pk,
            nome_cliente="Juliana Alves",
            email_cliente="juliana@example.com",
            quantidade=3,
            publicar_tarefa=True,
        )

        compra.refresh_from_db()
        self.assertEqual(compra.status, Compra.Status.CONCLUIDO)
        self.assertEqual(compra.pagamento_resultado, "APROVADO")
        self.assertIsNotNone(compra.pagamento_processado_em)
        self.assertEqual(Ingresso.objects.filter(compra=compra).count(), 3)
        self.assertTrue(
            Notificacao.objects.filter(
                compra=compra, status=Notificacao.Status.ENVIADA
            ).exists()
        )

    def test_fluxo_pagamento_recusado_devolve_reserva(self):
        compra = criar_compra(
            evento_id=self.evento.pk,
            nome_cliente="Roberto Dias",
            email_cliente="roberto@example.com",
            quantidade=5,
            simular_recusa=True,
            publicar_tarefa=True,
        )

        compra.refresh_from_db()
        self.evento.refresh_from_db()
        self.assertEqual(compra.status, Compra.Status.PAGAMENTO_RECUSADO)
        self.assertEqual(compra.pagamento_resultado, "RECUSADO")
        self.assertTrue(compra.reserva_devolvida)
        self.assertEqual(self.evento.quantidade_disponivel, 5)
        self.assertEqual(self.evento.status, Evento.Status.ATIVO)
        self.assertEqual(Ingresso.objects.filter(compra=compra).count(), 0)
        self.assertFalse(Notificacao.objects.filter(compra=compra).exists())

    def test_rotas_celery_usam_tres_filas_independentes(self):
        rotas = settings.CELERY_TASK_ROUTES
        self.assertEqual(
            rotas["apps.compras.tasks.processar_pagamento"]["queue"],
            "pagamentos",
        )
        self.assertEqual(
            rotas["apps.compras.tasks.emitir_ingressos"]["queue"],
            "ingressos",
        )
        self.assertEqual(
            rotas["apps.compras.tasks.enviar_notificacao"]["queue"],
            "notificacoes",
        )



@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=False,
    CELERY_RETRY_DELAY=0,
    PAGAMENTO_DELAY_MIN=0,
    PAGAMENTO_DELAY_MAX=0,
    EMISSAO_DELAY_MIN=0,
    EMISSAO_DELAY_MAX=0,
    NOTIFICACAO_DELAY_MIN=0,
    NOTIFICACAO_DELAY_MAX=0,
)
class TratamentoFalhasEIdempotenciaTestCase(TransactionTestCase):
    """Testa retries automáticos, registro de erros, ACK tardio e idempotência."""

    def setUp(self):
        self.evento = Evento.objects.create(
            nome="Show Resiliência",
            local="Palco Principal",
            data_horario=timezone.now() + timedelta(days=18),
            valor_unitario=Decimal("110.00"),
            quantidade_total=10,
            quantidade_disponivel=10,
            status=Evento.Status.ATIVO,
        )

    @override_settings(PAGAMENTO_TAXA_APROVACAO=1.0)
    def test_falha_temporaria_recupera_com_retries_automaticos(self):
        compra = criar_compra(
            evento_id=self.evento.pk,
            nome_cliente="Camila Rocha",
            email_cliente="camila@example.com",
            quantidade=2,
            simular_falha_etapa="pagamentos",
            tentativas_falha_simuladas=2,
            publicar_tarefa=True,
        )

        compra.refresh_from_db()
        self.assertEqual(compra.status, Compra.Status.CONCLUIDO)
        self.assertEqual(
            ErroProcessamento.objects.filter(compra=compra, fila="pagamentos").count(),
            2,
        )
        self.assertEqual(Ingresso.objects.filter(compra=compra).count(), 2)
        self.assertTrue(Notificacao.objects.filter(compra=compra).exists())

    @override_settings(PAGAMENTO_TAXA_APROVACAO=1.0)
    def test_falha_persistente_esgota_tres_retries_e_marca_erro(self):
        compra = criar_compra(
            evento_id=self.evento.pk,
            nome_cliente="Rafael Nunes",
            email_cliente="rafael@example.com",
            quantidade=4,
            simular_falha_etapa="pagamentos",
            tentativas_falha_simuladas=4,
            publicar_tarefa=True,
        )

        compra.refresh_from_db()
        self.evento.refresh_from_db()
        self.assertEqual(compra.status, Compra.Status.ERRO)
        self.assertEqual(
            ErroProcessamento.objects.filter(compra=compra, fila="pagamentos").count(),
            4,
        )
        self.assertTrue(compra.reserva_devolvida)
        self.assertEqual(self.evento.quantidade_disponivel, 10)
        self.assertEqual(Ingresso.objects.filter(compra=compra).count(), 0)

    @override_settings(PAGAMENTO_TAXA_APROVACAO=1.0)
    def test_reprocessamento_idempotente_nao_duplica_registros(self):
        compra = criar_compra(
            evento_id=self.evento.pk,
            nome_cliente="Beatriz Melo",
            email_cliente="beatriz@example.com",
            quantidade=3,
            publicar_tarefa=True,
        )

        self.assertEqual(processar_pagamento(compra.pk), "IGNORADO")
        self.assertEqual(emitir_ingressos(compra.pk), "IGNORADO")
        self.assertEqual(enviar_notificacao(compra.pk), "IGNORADO")

        self.assertEqual(Ingresso.objects.filter(compra=compra).count(), 3)
        self.assertEqual(Notificacao.objects.filter(compra=compra).count(), 1)

        compra_recusada = criar_compra(
            evento_id=self.evento.pk,
            nome_cliente="Diego Ferreira",
            email_cliente="diego@example.com",
            quantidade=2,
            simular_recusa=True,
            publicar_tarefa=True,
        )
        self.assertEqual(processar_pagamento(compra_recusada.pk), "IGNORADO")
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.quantidade_disponivel, 7)

    def test_configuracao_ack_tardio_e_recuperacao_worker(self):
        self.assertTrue(settings.CELERY_TASK_ACKS_LATE)
        self.assertTrue(settings.CELERY_TASK_REJECT_ON_WORKER_LOST)
        self.assertEqual(settings.CELERY_WORKER_PREFETCH_MULTIPLIER, 1)
        self.assertEqual(settings.CELERY_MAX_RETRIES, 3)



class CompraAcompanhamentoApiTestCase(TestCase):
    """Testes do endpoint JSON de status e da página de acompanhamento."""

    def setUp(self):
        self.evento = Evento.objects.create(
            nome="Festival ao Vivo",
            local="Estádio",
            data_horario=timezone.now() + timedelta(days=10),
            valor_unitario=Decimal("150.00"),
            quantidade_total=20,
            quantidade_disponivel=18,
            status=Evento.Status.ATIVO,
        )
        self.compra = Compra.objects.create(
            evento=self.evento,
            nome_cliente="Fernanda Lima",
            email_cliente="fernanda@example.com",
            quantidade=2,
            valor_total=Decimal("300.00"),
            status=Compra.Status.AGUARDANDO_PAGAMENTO,
        )

    def test_endpoint_status_retorna_json_inicial_em_andamento(self):
        response = self.client.get(
            reverse("compras:status_api", args=[self.compra.codigo])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        payload = response.json()
        self.assertEqual(payload["codigo"], str(self.compra.codigo))
        self.assertEqual(payload["status"], Compra.Status.AGUARDANDO_PAGAMENTO)
        self.assertFalse(payload["finalizado"])
        self.assertEqual(payload["ingressos"], [])
        self.assertIsNone(payload["notificacao"])
        self.assertEqual(payload["erros"], [])

    def test_endpoint_status_retorna_ingressos_notificacao_e_erros(self):
        self.compra.status = Compra.Status.CONCLUIDO
        self.compra.pagamento_resultado = "APROVADO"
        self.compra.save()

        Ingresso.objects.create(
            compra=self.compra,
            evento=self.evento,
            numero_sequencial=1,
            nome_cliente=self.compra.nome_cliente,
        )
        Ingresso.objects.create(
            compra=self.compra,
            evento=self.evento,
            numero_sequencial=2,
            nome_cliente=self.compra.nome_cliente,
        )
        Notificacao.objects.create(
            compra=self.compra,
            destinatario=self.compra.email_cliente,
            mensagem="Ingressos confirmados.",
            status=Notificacao.Status.ENVIADA,
        )
        ErroProcessamento.objects.create(
            compra=self.compra,
            fila="pagamentos",
            tentativa=1,
            mensagem="Timeout simulado",
        )

        response = self.client.get(
            reverse("compras:status_api", args=[self.compra.codigo])
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["finalizado"])
        self.assertEqual(len(payload["ingressos"]), 2)
        self.assertIsNotNone(payload["notificacao"])
        self.assertEqual(payload["notificacao"]["destinatario"], "fernanda@example.com")
        self.assertEqual(len(payload["erros"]), 1)
        self.assertEqual(payload["erros"][0]["fila"], "pagamentos")

    def test_pagina_detalhe_inclui_script_e_url_de_tracking(self):
        response = self.client.get(
            reverse("compras:detalhe", args=[self.compra.codigo])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="compra-tracker"')
        self.assertContains(
            response,
            reverse("compras:status_api", args=[self.compra.codigo]),
        )
        self.assertContains(response, "js/compra_tracking.js")
