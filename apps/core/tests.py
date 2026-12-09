from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.eventos.models import Evento


class CoreViewsTestCase(TestCase):
    """Testes básicos das rotas iniciais da aplicação."""

    def test_home_retorna_status_200(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "StagePass")

    def test_home_exibe_eventos_ativos_e_sem_guia_de_etapas(self):
        Evento.objects.create(
            nome="Festival da Cidade",
            local="Parque Municipal",
            data_horario=timezone.now() + timedelta(days=5),
            valor_unitario=Decimal("75.00"),
            quantidade_total=100,
            quantidade_disponivel=80,
            status=Evento.Status.ATIVO,
        )
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Festival da Cidade")
        self.assertNotContains(response, "Etapa 1 ativa")

    def test_healthcheck_retorna_status_ok(self):
        response = self.client.get(reverse("core:healthcheck"))
        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            response.content,
            {"status": "ok", "database": "connected"},
        )
