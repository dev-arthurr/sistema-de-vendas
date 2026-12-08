from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.compras.models import Compra

from .models import Evento


class EventoViewsTestCase(TestCase):
    """Testes do CRUD de eventos e preservação de integridade."""

    def setUp(self):
        self.data_futura = timezone.now() + timedelta(days=10)
        self.evento = Evento.objects.create(
            nome="Festival de Rock",
            descricao="Show principal",
            local="Arena Central",
            data_horario=self.data_futura,
            valor_unitario=Decimal("120.00"),
            quantidade_total=100,
            quantidade_disponivel=100,
            status=Evento.Status.ATIVO,
        )

    def test_listagem_e_detalhe_evento(self):
        resp_list = self.client.get(reverse("eventos:list"))
        self.assertEqual(resp_list.status_code, 200)
        self.assertContains(resp_list, "Festival de Rock")

        resp_detail = self.client.get(reverse("eventos:detail", args=[self.evento.pk]))
        self.assertEqual(resp_detail.status_code, 200)
        self.assertContains(resp_detail, "Arena Central")

    def test_criar_evento_define_disponivel_igual_total(self):
        payload = {
            "nome": "Palestra Tech",
            "descricao": "Sobre mensageria",
            "local": "Auditório UGB",
            "data_horario": (timezone.now() + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M"),
            "valor_unitario": "50.00",
            "quantidade_total": 200,
            "status": Evento.Status.ATIVO,
        }
        response = self.client.post(reverse("eventos:create"), data=payload)
        self.assertRedirects(response, reverse("eventos:list"))

        criado = Evento.objects.get(nome="Palestra Tech")
        self.assertEqual(criado.quantidade_total, 200)
        self.assertEqual(criado.quantidade_disponivel, 200)

    def test_editar_evento_preserva_reservas_e_bloqueia_reducao_abaixo_do_reservado(self):
        self.evento.quantidade_disponivel = 70  # 30 ingressos reservados
        self.evento.save()

        url_edit = reverse("eventos:update", args=[self.evento.pk])

        # Tentativa inválida: reduzir total para 20 quando 30 estão reservados
        resp_invalido = self.client.post(
            url_edit,
            data={
                "nome": self.evento.nome,
                "descricao": self.evento.descricao,
                "local": self.evento.local,
                "data_horario": self.data_futura.strftime("%Y-%m-%dT%H:%M"),
                "valor_unitario": "120.00",
                "quantidade_total": 20,
                "status": Evento.Status.ATIVO,
            },
        )
        self.assertEqual(resp_invalido.status_code, 200)
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.quantidade_total, 100)

        # Edição válida: aumentar total para 120 deve manter 30 reservados (90 disponíveis)
        resp_valido = self.client.post(
            url_edit,
            data={
                "nome": "Festival de Rock Edição Especial",
                "descricao": self.evento.descricao,
                "local": self.evento.local,
                "data_horario": self.data_futura.strftime("%Y-%m-%dT%H:%M"),
                "valor_unitario": "120.00",
                "quantidade_total": 120,
                "status": Evento.Status.ATIVO,
            },
        )
        self.assertRedirects(resp_valido, reverse("eventos:detail", args=[self.evento.pk]))
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.quantidade_total, 120)
        self.assertEqual(self.evento.quantidade_disponivel, 90)

    def test_excluir_evento_sem_compras(self):
        response = self.client.post(reverse("eventos:delete", args=[self.evento.pk]))
        self.assertRedirects(response, reverse("eventos:list"))
        self.assertFalse(Evento.objects.filter(pk=self.evento.pk).exists())

    def test_impede_excluir_evento_com_compras_vinculadas(self):
        Compra.objects.create(
            evento=self.evento,
            nome_cliente="Maria Silva",
            email_cliente="maria@example.com",
            quantidade=2,
            valor_total=Decimal("240.00"),
        )
        response = self.client.post(
            reverse("eventos:delete", args=[self.evento.pk]),
            follow=True,
        )
        self.assertRedirects(response, reverse("eventos:detail", args=[self.evento.pk]))
        self.assertTrue(Evento.objects.filter(pk=self.evento.pk).exists())
        self.assertContains(response, "Não é possível excluir este evento")


class EventoConstraintsTestCase(TestCase):
    """Testes de integridade no banco para o model Evento."""

    def test_constraint_nao_permite_disponivel_maior_que_total(self):
        with self.assertRaises(IntegrityError):
            Evento.objects.create(
                nome="Evento Inválido",
                local="Local X",
                data_horario=timezone.now() + timedelta(days=2),
                valor_unitario=Decimal("10.00"),
                quantidade_total=10,
                quantidade_disponivel=15,
            )
