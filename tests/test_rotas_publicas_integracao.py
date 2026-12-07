"""Testes de integração das rotas públicas — o caminho que o site percorre.

Cobrem o bug encontrado em produção em 01/12/2026: o webhook do Mercado Pago
era bloqueado por CSRF, então a confirmação de pagamento nunca chegava.

Rodar:  python3 -m pytest tests/test_rotas_publicas_integracao.py -v
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# --------------------------------------------------------------------------
# CSRF no webhook — o bug de produção
# --------------------------------------------------------------------------

def test_webhook_do_mercadopago_e_isento_de_csrf():
    """O Mercado Pago não tem sessão nem token CSRF: o webhook precisa ser isento.

    Em produção, antes da correção, o POST devolvia:
      400 {"message": "The CSRF token is missing."}
    Ou seja: nenhum pagamento seria confirmado.
    """
    os.environ.setdefault("FLASK_SECRET_KEY", "x")
    os.environ.setdefault("DATABASE_URL", "sqlite:///./t_csrf.db")

    import app as appmod

    from routes.commercial_public_routes import mercadopago_webhook

    # a função precisa estar na lista de isenções do CSRFProtect.
    # o Flask-WTF guarda o nome qualificado: "routes.modulo.funcao"
    isentos = getattr(appmod.csrf, "_exempt_views", set())
    alvo = f"{mercadopago_webhook.__module__}.{mercadopago_webhook.__name__}"
    assert alvo in isentos, (
        f"o webhook não está isento de CSRF (esperava {alvo} em {isentos}) — "
        "o Mercado Pago não conseguirá confirmar pagamentos"
    )


def test_webhook_passa_do_csrf_e_chega_na_trava_de_flag(monkeypatch):
    """Sem a flag ligada, a resposta é 503 PAYMENT_WEBHOOK_DISABLED — não 400 CSRF.

    503 significa "chegou na regra de negócio". 400 de CSRF significa "nem entrou".
    """
    os.environ.setdefault("FLASK_SECRET_KEY", "x")
    os.environ.setdefault("DATABASE_URL", "sqlite:///./t_csrf2.db")
    monkeypatch.setenv("FEATURE_NEW_BILLING_CHECKOUT_ENABLED", "false")

    import app as appmod

    cliente = appmod.app.test_client()
    resposta = cliente.post(
        "/api/public/commercial/webhooks/mercadopago",
        json={"type": "subscription", "data": {"id": "1"}},
    )
    texto = resposta.get_data(as_text=True)

    assert "CSRF" not in texto, "o webhook continua barrado por CSRF"
    assert resposta.status_code in (401, 403, 503), (
        f"esperava trava de negócio, veio {resposta.status_code}"
    )


# --------------------------------------------------------------------------
# Checkout: provider de produção
# --------------------------------------------------------------------------

def test_checkout_aceita_mercadopago_prod():
    """A rota pública aceita o provider de produção (corrigido em 01/12/2026)."""
    import inspect
    from routes import commercial_public_routes as cpr

    fonte = inspect.getsource(cpr)
    assert "mercadopago_prod" in fonte


def test_webhook_aceita_mercadopago_prod():
    """O webhook também precisa aceitar o provider de produção."""
    import inspect
    from routes import commercial_public_routes as cpr

    fonte = inspect.getsource(cpr.mercadopago_webhook)
    assert "mercadopago_prod" in fonte


# --------------------------------------------------------------------------
# Rota de planos — contrato com o site
# --------------------------------------------------------------------------

def test_rota_de_planos_devolve_o_que_o_site_precisa():
    """O site monta a página de preços com esta resposta."""
    os.environ.setdefault("FLASK_SECRET_KEY", "x")
    os.environ.setdefault("DATABASE_URL", "sqlite:///./t_plans.db")

    import app as appmod

    cliente = appmod.app.test_client()
    resposta = cliente.get("/api/public/commercial/plans")
    assert resposta.status_code == 200

    dados = resposta.get_json()
    for campo in ("plans", "features", "new_sales_version_codes"):
        assert campo in dados, f"a resposta não tem {campo}"

    assert len(dados["plans"]) > 0
    plano = dados["plans"][0]
    for campo in ("code", "name", "price", "currency"):
        assert campo in plano, f"o plano não tem {campo}"


def test_planos_trazem_limites_de_nota():
    """O site precisa mostrar quanto cada plano inclui."""
    os.environ.setdefault("FLASK_SECRET_KEY", "x")
    os.environ.setdefault("DATABASE_URL", "sqlite:///./t_plans2.db")

    import app as appmod

    cliente = appmod.app.test_client()
    dados = cliente.get("/api/public/commercial/plans").get_json()

    for plano in dados["plans"]:
        assert "nfe_policy" in plano
        assert "currency" in plano


# --------------------------------------------------------------------------
# Segurança das respostas públicas
# --------------------------------------------------------------------------

def test_planos_nao_vazam_informacao_interna():
    """A rota pública não pode expor plano fechado nem nota interna."""
    os.environ.setdefault("FLASK_SECRET_KEY", "x")
    os.environ.setdefault("DATABASE_URL", "sqlite:///./t_plans3.db")

    import app as appmod

    cliente = appmod.app.test_client()
    texto = cliente.get("/api/public/commercial/plans").get_data(as_text=True)

    # o plano legado é fechado para novas vendas: não aparece
    assert "LEGACY_60" not in texto
    # não vaza nome de tabela nem caminho de arquivo
    assert "billing_shadow" not in texto
    assert "/home/" not in texto
