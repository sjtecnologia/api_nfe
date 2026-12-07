"""Testes do provedor de pagamento de PRODUÇÃO.

Não fazem chamada de rede: o cliente HTTP é substituído por um duplo.
Cobrem o que precisa estar certo para não cobrar errado ou não cobrar:
  - exige configuração de produção (trava contra subir com token de teste)
  - live_mode=false (token de test) falha alto
  - create_checkout devolve redirect_url real, não /mock
  - authorized vira APPROVED
  - webhook: assinatura válida aceita, inválida recusa
  - parse_webhook extrai plano e tentativa do external_reference
  - checkout sem card_token é recusado

Rodar:  python3 -m pytest tests/test_mercadopago_production.py -v
"""
from __future__ import annotations

import hashlib
import hmac
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from payments import mercadopago_production as mp  # noqa: E402


# --------------------------------------------------------------------------
# Duplo do cliente HTTP
# --------------------------------------------------------------------------

class FakeClient:
    def __init__(self, *, live_mode=True, response=None, error=None):
        self.live_mode = live_mode
        self.response = response or {}
        self.error = error
        self.chamadas = []

    def create_preapproval(self, payload):
        self.chamadas.append(("create_preapproval", payload))
        if self.error:
            raise self.error
        body = dict(self.response)
        body.setdefault("live_mode", self.live_mode)
        return body

    def get_preapproval(self, reference):
        self.chamadas.append(("get_preapproval", reference))
        if self.error:
            raise self.error
        body = dict(self.response)
        body.setdefault("live_mode", self.live_mode)
        return body


CONFIG = {
    "MERCADOPAGO_PROD_ENVIRONMENT": "PRODUCTION",
    "MERCADOPAGO_PROD_ACCESS_TOKEN": "APP_USR-teste",
    "MERCADOPAGO_PROD_BACK_URL": "https://emitemax.com.br/obrigado",
    "MERCADOPAGO_PROD_WEBHOOK_URL": "https://emitemax.com.br/webhooks/mp",
    "MERCADOPAGO_PROD_WEBHOOK_SECRET": "segredo-de-teste",
}


@pytest.fixture
def env(monkeypatch):
    for k, v in CONFIG.items():
        monkeypatch.setenv(k, v)
    return CONFIG


def provider_com(fake, env):
    return mp.MercadoPagoProductionProvider(client=fake)


# --------------------------------------------------------------------------
# Configuração — travas de segurança
# --------------------------------------------------------------------------

def test_exige_environment_production(monkeypatch):
    monkeypatch.setenv("MERCADOPAGO_PROD_ENVIRONMENT", "TEST")
    with pytest.raises(mp.PaymentConfigurationError):
        mp.MercadoPagoProductionProvider(client=FakeClient())


def test_exige_back_url_https(monkeypatch):
    for k, v in CONFIG.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MERCADOPAGO_PROD_BACK_URL", "http://emitemax.com.br")
    with pytest.raises(mp.PaymentConfigurationError):
        mp.MercadoPagoProductionProvider(client=FakeClient())


def test_exige_webhook_url(monkeypatch):
    for k, v in CONFIG.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MERCADOPAGO_PROD_WEBHOOK_URL")
    with pytest.raises(mp.PaymentConfigurationError):
        mp.MercadoPagoProductionProvider(client=FakeClient())


def test_exige_access_token(monkeypatch):
    for k, v in CONFIG.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MERCADOPAGO_PROD_ACCESS_TOKEN")
    with pytest.raises(mp.PaymentConfigurationError):
        # sem client injetado, tenta construir o cliente real
        mp.MercadoPagoProductionProvider()


# --------------------------------------------------------------------------
# Checkout
# --------------------------------------------------------------------------

def test_checkout_devolve_url_real_e_nao_mock(env):
    fake = FakeClient(response={"id": "2c938084", "status": "authorized",
                                "init_point": "https://www.mercadopago.com.br/subscriptions/checkout?preapproval_plan_id=2c938084"})
    p = provider_com(fake, env)
    out = p.create_checkout(
        amount="60.00", currency="BRL", idempotency_key="idem-1",
        reference="EMITEMAX:1:START_V1:42", payer_email="a@b.com",
        card_token_id="tok-123", provider_plan_id="plan-1",
    )
    assert "/mock/" not in out["redirect_url"]
    assert out["redirect_url"].startswith("https://")
    assert out["status"] == "AUTHORIZED"
    assert out["provider"] == "mercadopago_prod"


def test_checkout_exige_card_token(env):
    p = provider_com(FakeClient(), env)
    with pytest.raises(ValueError, match="CARD_TOKEN_REQUIRED"):
        p.create_checkout(
            amount="60.00", currency="BRL", idempotency_key="idem-2",
            reference="EMITEMAX:1:START_V1:42", payer_email="a@b.com",
            card_token_id="",
        )


def test_checkout_exige_payer_email(env):
    p = provider_com(FakeClient(), env)
    with pytest.raises(ValueError, match="PAYER_EMAIL_REQUIRED"):
        p.create_checkout(
            amount="60.00", currency="BRL", idempotency_key="idem-3",
            reference="EMITEMAX:1:START_V1:42", payer_email="",
            card_token_id="tok-123",
        )


def test_payload_leva_metadados_e_recorrencia(env):
    fake = FakeClient(response={"id": "x", "status": "authorized", "init_point": "https://mp/x"})
    p = provider_com(fake, env)
    p.create_checkout(
        amount="99.00", currency="BRL", idempotency_key="idem-4",
        reference="EMITEMAX:1:ESSENCIAL_V1:7", payer_email="a@b.com",
        card_token_id="tok", provider_plan_id="plan-1",
    )
    _, payload = fake.chamadas[0]
    assert payload["metadata"]["external_reference"] == "EMITEMAX:1:ESSENCIAL_V1:7"
    assert payload["metadata"]["idempotency_key"] == "idem-4"
    assert payload["auto_recurring"]["transaction_amount"] == 99.0
    assert payload["auto_recurring"]["frequency_type"] == "months"
    assert payload["notification_url"].startswith("https://")


# --------------------------------------------------------------------------
# Trava do token de teste
# --------------------------------------------------------------------------

def test_live_mode_false_falha_alto(env):
    """Token de TESTE em produção não pode cobrar em silêncio: tem que estourar."""
    cliente = mp.MercadoPagoProductionClient(access_token="APP_USR-teste")

    # simula a resposta HTTP do MP com live_mode=false (token de teste)
    class Resp:
        status_code = 200

        @staticmethod
        def json():
            return {"id": "x", "live_mode": False}

    import payments.mercadopago_production as _mp
    original = _mp.requests.request
    _mp.requests.request = lambda *a, **k: Resp()
    try:
        with pytest.raises(mp.PaymentConfigurationError, match="TEST_TOKEN_IN_PRODUCTION"):
            cliente.create_preapproval({"metadata": {"idempotency_key": "k"}})
    finally:
        _mp.requests.request = original


# --------------------------------------------------------------------------
# Status
# --------------------------------------------------------------------------

def test_authorized_vira_approved():
    assert mp._normalizar_status("authorized") == "APPROVED"
    assert mp._normalizar_status("AUTHORIZED") == "APPROVED"


def test_status_desconhecido_passa_maiusculo():
    assert mp._normalizar_status("pending") == "PENDING"
    assert mp._normalizar_status(None) == "PENDING"


def test_get_payment_status(env):
    fake = FakeClient(response={"id": "sub-1", "status": "authorized",
                                "preapproval_plan_id": "plan-1",
                                "external_reference": "EMITEMAX:1:START_V1:9"})
    p = provider_com(fake, env)
    out = p.get_payment_status("sub-1")
    assert out["status"] == "APPROVED"
    assert out["provider_plan_id"] == "plan-1"


# --------------------------------------------------------------------------
# Webhook
# --------------------------------------------------------------------------

def _assinatura(secret, data_id, request_id, ts):
    manifest = f"id:{data_id.lower()};request-id:{request_id};ts:{ts};"
    return f"ts={ts},v1=" + hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()


def test_webhook_assinatura_valida(env):
    p = provider_com(FakeClient(), env)
    sig = _assinatura("segredo-de-teste", "12345", "req-1", "1700000000")
    assert p.verify_webhook(raw_body=b"{}", signature=sig, request_id="req-1", data_id="12345")


def test_webhook_assinatura_invalida(env):
    p = provider_com(FakeClient(), env)
    sig = _assinatura("outro-segredo", "12345", "req-1", "1700000000")
    assert not p.verify_webhook(raw_body=b"{}", signature=sig, request_id="req-1", data_id="12345")


def test_webhook_sem_segredo_recusa(env, monkeypatch):
    monkeypatch.delenv("MERCADOPAGO_PROD_WEBHOOK_SECRET")
    p = provider_com(FakeClient(), env)
    assert not p.verify_webhook(raw_body=b"{}", signature="ts=1,v1=x", data_id="1")


def test_webhook_sem_assinatura_recusa(env):
    p = provider_com(FakeClient(), env)
    assert not p.verify_webhook(raw_body=b"{}", signature=None, data_id="1")


# --------------------------------------------------------------------------
# parse_webhook
# --------------------------------------------------------------------------

def test_parse_webhook_extrai_plano_e_tentativa(env):
    fake = FakeClient(response={
        "id": "sub-7", "status": "authorized",
        "external_reference": "EMITEMAX:1:START_V1:42",
        "preapproval_plan_id": "plan-1",
        "auto_recurring": {"transaction_amount": 60.0, "currency_id": "BRL"},
    })
    p = provider_com(fake, env)
    out = p.parse_webhook({"id": "evt-1", "type": "subscription"}, data_id="sub-7")
    assert out["status"] == "APPROVED"
    assert out["plan_code"] == "START_V1"
    assert out["checkout_attempt_id"] == 42
    assert out["environment"] == "PRODUCTION"
    assert out["amount"] == 60.0


def test_parse_webhook_referencia_invalida_levanta(env):
    fake = FakeClient(response={"id": "sub-8", "status": "authorized",
                                "external_reference": "lixo"})
    p = provider_com(fake, env)
    with pytest.raises(ValueError, match="PAYMENT_MAPPING_MISMATCH"):
        p.parse_webhook({"id": "evt"}, data_id="sub-8")


# --------------------------------------------------------------------------
# Integração com o checkout existente
# --------------------------------------------------------------------------

def test_checkout_escolhe_provider_producao(monkeypatch, env):
    """PAYMENT_PROVIDER=mercadopago_prod deve instanciar o provider real."""
    from services import commercial_checkout as cc

    monkeypatch.setenv("PAYMENT_PROVIDER", "mercadopago_prod")

    # evita construir o cliente HTTP real
    import payments.mercadopago_production as prod
    monkeypatch.setattr(
        prod, "build_production_payment_provider",
        lambda: prod.MercadoPagoProductionProvider(client=FakeClient()),
    )

    svc = cc.CommercialCheckoutService(db=None)
    assert svc.provider.name == "mercadopago_prod"


def test_checkout_padrao_continua_shadow(monkeypatch):
    """Sem variável, nada muda: o padrão segue shadow."""
    from services import commercial_checkout as cc

    monkeypatch.delenv("PAYMENT_PROVIDER", raising=False)
    monkeypatch.delenv("MERCADOPAGO_ENVIRONMENT", raising=False)
    svc = cc.CommercialCheckoutService(db=None)
    assert svc.provider.name == "shadow"


def test_is_mercadopago_reconhece_os_dois():
    from services.commercial_checkout import _is_mercadopago

    class P:
        def __init__(self, name):
            self.name = name

    assert _is_mercadopago(P("mercadopago"))
    assert _is_mercadopago(P("mercadopago_prod"))
    assert not _is_mercadopago(P("shadow"))
