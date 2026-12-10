from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.compras.models import Compra, ErroProcessamento, Ingresso
from apps.eventos.models import Evento


class DashboardTestCase(TestCase):
    """Testes dos indicadores administrativos e do simulador de demanda."""

    def setUp(self):
        self.evento = Evento.objects.create(
            nome="Festival Escalabilidade",
            local="Arena StagePass",
            data_horario=timezone.now() + timedelta(days=14),
            valor_unitario=Decimal("100.00"),
            quantidade_total=200,
            quantidade_disponivel=200,
            status=Evento.Status.ATIVO,
        )

    def test_dashboard_e_api_exibem_todos_os_indicadores(self):
        compra_pendente = Compra.objects.create(
            evento=self.evento,
            nome_cliente="Pendente",
            email_cliente="pendente@example.com",
            quantidade=1,
            valor_total=Decimal("100.00"),
            status=Compra.Status.AGUARDANDO_PAGAMENTO,
        )
        compra_concluida = Compra.objects.create(
            evento=self.evento,
            nome_cliente="Concluída",
            email_cliente="concluida@example.com",
            quantidade=2,
            valor_total=Decimal("200.00"),
            status=Compra.Status.CONCLUIDO,
            pagamento_resultado="APROVADO",
        )
        Ingresso.objects.create(
            compra=compra_concluida,
            evento=self.evento,
            numero_sequencial=1,
            nome_cliente="Concluída",
        )
        Ingresso.objects.create(
            compra=compra_concluida,
            evento=self.evento,
            numero_sequencial=2,
            nome_cliente="Concluída",
        )
        Compra.objects.create(
            evento=self.evento,
            nome_cliente="Recusada",
            email_cliente="recusada@example.com",
            quantidade=1,
            valor_total=Decimal("100.00"),
            status=Compra.Status.PAGAMENTO_RECUSADO,
            pagamento_resultado="RECUSADO",
            reserva_devolvida=True,
        )
        compra_erro = Compra.objects.create(
            evento=self.evento,
            nome_cliente="Com Erro",
            email_cliente="erro@example.com",
            quantidade=1,
            valor_total=Decimal("100.00"),
            status=Compra.Status.ERRO,
        )
        ErroProcessamento.objects.create(
            compra=compra_erro,
            fila="pagamentos",
            tentativa=1,
            mensagem="Falha simulada",
        )
        ErroProcessamento.objects.create(
            compra=compra_pendente,
            fila="pagamentos",
            tentativa=1,
            mensagem="Retry temporário",
        )

        resp_html = self.client.get(reverse("dashboard:index"))
        self.assertEqual(resp_html.status_code, 200)
        self.assertContains(resp_html, "Painel Administrativo")

        resp_api = self.client.get(reverse("dashboard:metrics_api"))
        self.assertEqual(resp_api.status_code, 200)
        self.assertEqual(resp_api.headers.get("Cache-Control"), "no-store")
        data = resp_api.json()
        metricas = data["metricas"]

        self.assertEqual(metricas["total_eventos"], 1)
        self.assertEqual(metricas["total_compras"], 4)
        self.assertEqual(metricas["compras_pendentes"], 1)
        self.assertEqual(metricas["compras_concluidas"], 1)
        self.assertEqual(metricas["pagamentos_aprovados"], 1)
        self.assertEqual(metricas["pagamentos_recusados"], 1)
        self.assertEqual(metricas["ingressos_emitidos"], 2)
        self.assertEqual(metricas["compras_com_falhas"], 2)
        self.assertEqual(len(data["compras"]), 4)

    @patch("apps.compras.tasks.processar_pagamento.delay")
    def test_simulador_gera_10_solicitacoes_respeitando_disponibilidade(self, _mock_delay):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("dashboard:simular"),
                data={
                    "evento_id": self.evento.pk,
                    "quantidade_solicitacoes": 10,
                    "ingressos_por_compra": 1,
                },
                follow=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Compra.objects.filter(evento=self.evento).count(), 10)
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.quantidade_disponivel, 190)

    @patch("apps.compras.tasks.processar_pagamento.delay")
    def test_simulador_respeita_limite_de_estoque_e_nao_negativa(self, _mock_delay):
        evento_pequeno = Evento.objects.create(
            nome="Show Limitado",
            local="Sala VIP",
            data_horario=timezone.now() + timedelta(days=5),
            valor_unitario=Decimal("50.00"),
            quantidade_total=5,
            quantidade_disponivel=5,
            status=Evento.Status.ATIVO,
        )

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("dashboard:simular"),
                data={
                    "evento_id": evento_pequeno.pk,
                    "quantidade_solicitacoes": 10,
                    "ingressos_por_compra": 1,
                },
                follow=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Simulação parcial: 5 criada(s) e 5 rejeitada(s)")
        self.assertEqual(Compra.objects.filter(evento=evento_pequeno).count(), 5)
        evento_pequeno.refresh_from_db()
        self.assertEqual(evento_pequeno.quantidade_disponivel, 0)
        self.assertEqual(evento_pequeno.status, Evento.Status.ESGOTADO)

    def test_simulador_rejeita_quantidade_invalida(self):
        response = self.client.post(
            reverse("dashboard:simular"),
            data={
                "evento_id": self.evento.pk,
                "quantidade_solicitacoes": 25,
                "ingressos_por_compra": 1,
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "10, 50 ou 100")
        self.assertEqual(Compra.objects.count(), 0)



@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    PAGAMENTO_DELAY_MIN=0,
    PAGAMENTO_DELAY_MAX=0,
    EMISSAO_DELAY_MIN=0,
    EMISSAO_DELAY_MAX=0,
    NOTIFICACAO_DELAY_MIN=0,
    NOTIFICACAO_DELAY_MAX=0,
    PAGAMENTO_TAXA_APROVACAO=1.0,
)
class BenchmarkCommandTestCase(TransactionTestCase):
    """Testa a execução e limpeza automática do comando benchmark_escalabilidade."""

    @patch(
        "apps.dashboard.management.commands.benchmark_escalabilidade.Command._consultar_fila_pagamentos",
        return_value={"messages_ready": 0, "messages_unacknowledged": 0, "consumers": 1},
    )
    def test_benchmark_executa_e_limpa_dados_temporarios(self, _mock_rmq):
        saida = StringIO()
        call_command("benchmark_escalabilidade", quantidade=2, timeout=30, stdout=saida)
        texto = saida.getvalue()
        self.assertIn("RESULTADO DO BENCHMARK DE ESCALABILIDADE", texto)
        self.assertIn("2 concluídas", texto)
        self.assertEqual(Evento.objects.filter(nome__startswith="[Benchmark]").count(), 0)
        self.assertEqual(Compra.objects.count(), 0)
