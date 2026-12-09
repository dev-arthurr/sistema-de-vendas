import threading
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.eventos.models import Evento

from .models import Compra, Ingresso
from .services import CompraError, EventoIndisponivelError, criar_compra, devolver_reserva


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
