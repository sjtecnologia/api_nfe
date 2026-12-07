"""Testes de segurança do webhook de pagamento (casos de ataque).

Complementa tests/test_mercadopago_production.py com os cenários que importam
quando alguém tenta liberar acesso sem pagar.

Rodar:  python3 -m pytest tests/test_webhook_seguranca.py -v
"""
from __future__ import annotations

import hashlib
import hmac
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from payments import mercadopago_production as mp  # noqa: E402


SECRET = "segredo-de-teste-do-webhook"


class FakeClient:
    def __init__(self, response=None):
        self.response = response or {}

    def get_preapproval(self, reference):
        return dict(self.response)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("MERCADOPAGO_PROD_ENVIRONMENT", "PRODUCTION")
    monkeypatch.setenv("MERCADOPAGO_PROD_ACCESS_TOKEN", "APP_USR-teste")
    monkeypatch.setenv("MERCADOPAGO_PROD_BACK_URL", "https://emitemax.com.br/ok")
    monkeypatch.setenv("MERCADOPAGO_PROD_WEBHOOK_URL", "https://emitemax.com.br/wh")
    monkeypatch.setenv("MERCADOPAGO_PROD_WEBHOOK_SECRET", SECRET)


def provider(**kwargs):
    return mp.MercadoPagoProductionProvider(client=FakeClient(**kwargs))


def assinar(secret, data_id, request_id, ts):
    manifest = f"id:{data_id.lower()};request-id:{request_id};ts:{ts};"
    return f"ts={ts},v1=" + hmac.new(
        secret.encode(), manifest.encode(), hashlib.sha256
    ).hexdigest()


# --------------------------------------------------------------------------
# Ataques básicos
# --------------------------------------------------------------------------

def test_corpo_adulterado_com_assinatura_de_outro_id(env):
    """Trocar o data.id sem reassinar invalida — o id entra no manifesto."""
    p = provider()
    sig = assinar(SECRET, "111", "req-1", "1700000000")
    assert p.verify_webhook(raw_body=b"{}", signature=sig,
                            request_id="req-1", data_id="111")
    # mesmo payload, id diferente
    assert not p.verify_webhook(raw_body=b"{}", signature=sig,
                                request_id="req-1", data_id="999")


def test_request_id_adulterado_invalida(env):
    p = provider()
    sig = assinar(SECRET, "111", "req-1", "1700000000")
    assert not p.verify_webhook(raw_body=b"{}", signature=sig,
                                request_id="req-2", data_id="111")


def test_timestamp_adulterado_invalida(env):
    p = provider()
    sig = assinar(SECRET, "111", "req-1", "1700000000")
    # troca o ts mantendo o v1
    adulterada = sig.replace("ts=1700000000", "ts=1900000000")
    assert not p.verify_webhook(raw_body=b"{}", signature=adulterada,
                                request_id="req-1", data_id="111")


def test_segredo_errado_invalida(env):
    p = provider()
    sig = assinar("segredo-errado", "111", "req-1", "1700000000")
    assert not p.verify_webhook(raw_body=b"{}", signature=sig,
                                request_id="req-1", data_id="111")


def test_assinatura_sem_ts_recusa(env):
    p = provider()
    assert not p.verify_webhook(raw_body=b"{}", signature="v1=abc",
                                request_id="r", data_id="1")


def test_assinatura_sem_v1_recusa(env):
    p = provider()
    assert not p.verify_webhook(raw_body=b"{}", signature="ts=123",
                                request_id="r", data_id="1")


def test_assinatura_vazia_recusa(env):
    p = provider()
    for valor in ("", None, "  "):
        assert not p.verify_webhook(raw_body=b"{}", signature=valor,
                                    request_id="r", data_id="1")


def test_assinatura_lixo_recusa(env):
    p = provider()
    for valor in ("lixo", "ts=,v1=", "=,=", "ts=1,v1="):
        assert not p.verify_webhook(raw_body=b"{}", signature=valor,
                                    request_id="r", data_id="1")


# --------------------------------------------------------------------------
# Sem segredo configurado = webhook sempre recusado (fail-closed)
# --------------------------------------------------------------------------

def test_sem_segredo_configurado_recusa_mesmo_com_assinatura_correta(env, monkeypatch):
    monkeypatch.delenv("MERCADOPAGO_PROD_WEBHOOK_SECRET")
    p = provider()
    sig = assinar(SECRET, "111", "req-1", "1700000000")
    assert not p.verify_webhook(raw_body=b"{}", signature=sig,
                                request_id="req-1", data_id="111")


def test_segredo_vazio_recusa(env, monkeypatch):
    monkeypatch.setenv("MERCADOPAGO_PROD_WEBHOOK_SECRET", "")
    p = provider()
    sig = assinar("", "111", "req-1", "1700000000")
    assert not p.verify_webhook(raw_body=b"{}", signature=sig,
                                request_id="req-1", data_id="111")


# --------------------------------------------------------------------------
# Fail-closed em erro de rede / resposta ruim
# --------------------------------------------------------------------------

def test_erro_de_rede_nao_libera(env):
    """Falha ao consultar o MP não pode virar acesso liberado."""
    cliente = mp.MercadoPagoProductionClient(access_token="APP_USR-x")

    import requests

    def explode(*a, **k):
        raise requests.RequestException("sem rede")

    original = mp.requests.request
    mp.requests.request = explode
    try:
        with pytest.raises(mp.PaymentConfigurationError):
            cliente.get_preapproval("123")
    finally:
        mp.requests.request = original


def test_resposta_nao_dict_nao_libera(env):
    cliente = mp.MercadoPagoProductionClient(access_token="APP_USR-x")

    class Resp:
        status_code = 200

        @staticmethod
        def json():
            return ["lista", "inesperada"]

    original = mp.requests.request
    mp.requests.request = lambda *a, **k: Resp()
    try:
        with pytest.raises(mp.PaymentConfigurationError, match="UNEXPECTED_BODY"):
            cliente.get_preapproval("123")
    finally:
        mp.requests.request = original


def test_http_erro_nao_libera(env):
    cliente = mp.MercadoPagoProductionClient(access_token="APP_USR-x")

    class Resp:
        status_code = 401

        @staticmethod
        def json():
            return {"message": "invalid token", "token": "APP_USR-segredo"}

    original = mp.requests.request
    mp.requests.request = lambda *a, **k: Resp()
    try:
        with pytest.raises(mp.PaymentConfigurationError, match="HTTP_401"):
            cliente.get_preapproval("123")
    finally:
        mp.requests.request = original


# --------------------------------------------------------------------------
# Status que NÃO pode liberar acesso
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "status_mp",
    ["pending", "in_process", "rejected", "cancelled", "paused", "authorized_pending"],
)
def test_status_que_nao_libera(env, status_mp):
    """Só 'authorized' vira APPROVED. O resto não libera."""
    assert mp._normalizar_status(status_mp) != "APPROVED"


def test_authorized_libera(env):
    assert mp._normalizar_status("authorized") == "APPROVED"


def test_parse_webhook_pendente_nao_libera(env):
    fake = FakeClient(response={
        "id": "sub-1",
        "status": "pending",
        "external_reference": "EMITEMAX:1:START_V1:5",
    })
    p = mp.MercadoPagoProductionProvider(client=fake)
    out = p.parse_webhook({"id": "e"}, data_id="sub-1")
    assert out["status"] == "PENDING"
    assert out["status"] != "APPROVED"


# --------------------------------------------------------------------------
# Referência externa forjada
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "referencia",
    ["", "lixo", "EMITEMAX:abc:START_V1:5", "EMITEMAX:1:start_v1:5",
     "EMITEMAX:1:START_V1:abc", "OUTRO:1:START_V1:5"],
)
def test_referencia_externa_invalida_levanta(env, referencia):
    fake = FakeClient(response={"id": "s", "status": "authorized",
                                "external_reference": referencia})
    p = mp.MercadoPagoProductionProvider(client=fake)
    with pytest.raises(ValueError, match="PAYMENT_MAPPING_MISMATCH"):
        p.parse_webhook({"id": "e"}, data_id="s")


def test_referencia_valida_aceita(env):
    fake = FakeClient(response={"id": "s", "status": "authorized",
                                "external_reference": "EMITEMAX:42:PREMIUM_V1:7"})
    p = mp.MercadoPagoProductionProvider(client=fake)
    out = p.parse_webhook({"id": "e"}, data_id="s")
    assert out["checkout_attempt_id"] == 7
    assert out["plan_code"] == "PREMIUM_V1"
    assert out["status"] == "APPROVED"
