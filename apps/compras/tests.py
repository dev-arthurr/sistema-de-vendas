from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from apps.eventos.models import Evento

from .models import Compra, Ingresso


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
