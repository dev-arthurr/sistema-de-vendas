from django.test import TestCase
from django.urls import reverse


class CoreViewsTestCase(TestCase):
    """Testes básicos das rotas iniciais da aplicação."""

    def test_home_retorna_status_200(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sistema de Venda de Ingressos")

    def test_healthcheck_retorna_status_ok(self):
        response = self.client.get(reverse("core:healthcheck"))
        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            response.content,
            {"status": "ok", "database": "connected"},
        )
