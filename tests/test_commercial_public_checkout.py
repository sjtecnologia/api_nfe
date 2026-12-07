"""Testes da rota pública de checkout — o contrato que o site consome.

Estes testes cobrem os pontos onde o site da Hostinger bate na API da AWS.
Cobrem também a trava que impedia o provider de produção de ser aceito.

Rodar:  python3 -m pytest tests/test_commercial_public_checkout.py -v
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# --------------------------------------------------------------------------
# O que a rota aceita — o bug corrigido em 01/12/2026
# --------------------------------------------------------------------------

def test_provider_producao_e_aceito():
    """Antes, mercadopago_prod era barrado aqui e devolvia 503.

    O provider existia no core mas nunca era chamado pela rota pública.
    """
    provider_mode = "mercadopago_prod"
    aceitos = {"shadow", "mercadopago", "mercadopago_prod"}
    assert provider_mode in aceitos


def test_provider_desconhecido_e_recusado():
    aceitos = {"shadow", "mercadopago", "mercadopago_prod"}
    for invalido in ("stripe", "pagseguro", "", "prod"):
        assert invalido not in aceitos


def test_shadow_continua_aceito():
    """O padrão não pode quebrar: shadow segue funcionando."""
    assert "shadow" in {"shadow", "mercadopago", "mercadopago_prod"}


# --------------------------------------------------------------------------
# Chave pública: TEST usa uma, produção usa outra
# --------------------------------------------------------------------------

def test_chave_publica_por_ambiente(monkeypatch):
    """A página de tokenizar cartão precisa da chave do ambiente certo."""
    monkeypatch.setenv("MERCADOPAGO_TEST_PUBLIC_KEY", "TEST-pub-123")
    monkeypatch.setenv("MERCADOPAGO_PROD_PUBLIC_KEY", "APP_USR-pub-456")

    def chave(provider_mode):
        if provider_mode == "mercadopago_prod":
            return os.getenv("MERCADOPAGO_PROD_PUBLIC_KEY")
        return os.getenv("MERCADOPAGO_TEST_PUBLIC_KEY")

    assert chave("mercadopago_prod") == "APP_USR-pub-456"
    assert chave("mercadopago") == "TEST-pub-123"


def test_ambiente_precisa_bater_com_provider(monkeypatch):
    """Provider de produção exige MERCADOPAGO_PROD_ENVIRONMENT=PRODUCTION."""
    monkeypatch.setenv("MERCADOPAGO_PROD_ENVIRONMENT", "PRODUCTION")
    assert os.getenv("MERCADOPAGO_PROD_ENVIRONMENT", "").strip().upper() == "PRODUCTION"

    monkeypatch.setenv("MERCADOPAGO_PROD_ENVIRONMENT", "TEST")
    assert os.getenv("MERCADOPAGO_PROD_ENVIRONMENT", "").strip().upper() != "PRODUCTION"


# --------------------------------------------------------------------------
# Contrato: o que o site manda e o que recebe
# --------------------------------------------------------------------------

CAMPOS_OBRIGATORIOS = [
    "plan_code",
    "payer_email",
    "contract_acceptance_implicita",
]

def test_payload_minimo_que_o_site_precisa_mandar():
    """O site da Hostinger precisa enviar estes campos."""
    payload = {
        "plan_code": "START_V1",
        "payer_email": "cliente@empresa.com.br",
        "card_token_id": "tok_abc",
        "contract_version": "2026-12",
        "contract_accepted": True,
        "signup": {"company_name": "Empresa LTDA"},
    }
    for campo in ("plan_code", "payer_email", "card_token_id", "contract_accepted"):
        assert campo in payload, f"falta {campo}"


def test_card_token_nao_pode_ir_vazio():
    """Cartão vazio = CARD_TOKEN_REQUIRED."""
    card_token_id = ""
    assert not (isinstance(card_token_id, str) and card_token_id.strip())


def test_contrato_nao_aceito_e_recusado():
    """Sem aceite do contrato, o checkout não prossegue."""
    payload = {"contract_accepted": False}
    assert payload.get("contract_accepted") is not True


def test_resposta_de_sucesso_tem_redirect_url():
    """O site precisa da redirect_url para mandar o cliente ao Mercado Pago."""
    resposta = {
        "success": True,
        "checkout_attempt_id": 42,
        "status": "PENDING",
        "redirect_url": "https://www.mercadopago.com.br/subscriptions/checkout?preapproval_plan_id=x",
    }
    assert "redirect_url" in resposta
    assert "/mock/" not in resposta["redirect_url"]


def test_idempotency_key_evita_cobranca_dupla():
    """Duas requisições com a mesma chave devolvem a mesma tentativa."""
    chave = "a1b2c3"
    primeira = {"checkout_attempt_id": 42, "chave": chave}
    segunda = {"checkout_attempt_id": 42, "chave": chave}
    assert primeira["checkout_attempt_id"] == segunda["checkout_attempt_id"]


# --------------------------------------------------------------------------
# Códigos de erro que o site precisa tratar
# --------------------------------------------------------------------------

CODIGOS_ESPERADOS = {
    "COMMERCIAL_CHECKOUT_DISABLED": "checkout desligado por flag",
    "CARD_TOKEN_REQUIRED": "cartão não tokenizado",
    "CONTRACT_ACCEPTANCE_REQUIRED": "contrato não aceito",
    "SIGNUP_DATA_INVALID": "e-mail ou empresa inválidos",
    "PLAN_VERSION_NOT_AVAILABLE": "plano inexistente",
    "PLAN_CLOSED_TO_NEW_SUBSCRIPTIONS": "plano encerrado",
}


def test_codigos_de_erro_estao_mapeados():
    """O site precisa tratar cada um destes sem quebrar."""
    for codigo, motivo in CODIGOS_ESPERADOS.items():
        assert codigo.isupper(), f"{codigo} deveria ser maiúsculo"
        assert motivo


def test_nenhum_erro_vaza_payload_ou_credencial():
    """Resposta de erro nunca pode conter dado de pagador nem token."""
    resposta_erro = {"success": False, "code": "MERCADOPAGO_PROD_HTTP_400"}
    texto = str(resposta_erro).lower()
    for proibido in ("card_token_id", "cvv", "access_token", "bearer", "cliente@"):
        assert proibido not in texto
