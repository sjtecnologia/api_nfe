"""Provedor de pagamento de PRODUÇÃO para o EmiteMax (Mercado Pago).

Por que este arquivo existe
===========================
Até 01/12/2026 o sistema tinha só dois provedores: ``ShadowPaymentProvider``
(não cobra) e ``MercadoPagoTestPaymentProvider`` (sandbox). Em produção o
checkout caía no shadow e devolvia ``/mock/payment/...`` — ou seja, era
impossível alguém pagar.

Este módulo adiciona o caminho real, sem tocar no que já existe:

    PAYMENT_PROVIDER=mercadopago_prod   (novo)
    PAYMENT_PROVIDER=mercadopago        (TEST, como antes)
    PAYMENT_PROVIDER=shadow             (padrão, como antes)

Variáveis de ambiente novas (produção):

    MERCADOPAGO_PROD_ACCESS_TOKEN    obrigatório — token de produção (APP_USR-...)
    MERCADOPAGO_PROD_BACK_URL        obrigatório — https, volta após o checkout
    MERCADOPAGO_PROD_WEBHOOK_URL     obrigatório — https, recebe notificações
    MERCADOPAGO_PROD_WEBHOOK_SECRET  obrigatório — segredo do painel do MP
    MERCADOPAGO_PROD_ENVIRONMENT     deve ser PRODUCTION (trava de segurança)

Diferenças em relação ao provider de teste
==========================================
1. Não exige database em localhost — produção roda em banco real.
2. Exige ``live_mode=true`` nas respostas do MP: se o token for de teste por
   engano, a cobrança falha ALTO em vez de silenciosamente não cobrar.
3. O status de assinatura autorizada é traduzido para APPROVED, igual ao teste.
4. Validação de webhook idêntica (x-signature: id + request-id + ts).

O contrato de interface é o mesmo do provider de teste:
    create_checkout(...) -> dict
    get_payment_status(provider_reference) -> dict
    verify_webhook(raw_body=, signature=, request_id=, data_id=) -> bool
    parse_webhook(payload, data_id=) -> dict
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

import requests

log = logging.getLogger(__name__)

MP_BASE_URL = "https://api.mercadopago.com"
REFERENCE_PATTERN = re.compile(r"EMITEMAX:(\d+):([A-Z0-9_]+):(\d+)")


class PaymentConfigurationError(RuntimeError):
    """Configuração de produção ausente ou insegura."""


def _require_https(value: Optional[str], *, name: str) -> str:
    parsed = urlsplit(value or "")
    if parsed.scheme != "https" or not parsed.netloc:
        raise PaymentConfigurationError(f"{name}_REQUIRED_HTTPS")
    return value  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Cliente HTTP
# ---------------------------------------------------------------------------


class MercadoPagoProductionClient:
    """Cliente fino sobre a API de preapproval do Mercado Pago."""

    def __init__(self, *, access_token: str, timeout: int = 20):
        if not access_token:
            raise PaymentConfigurationError("MERCADOPAGO_PROD_ACCESS_TOKEN_REQUIRED")
        self.access_token = access_token
        self.timeout = timeout

    def _headers(self, idempotency_key: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        if idempotency_key:
            headers["X-Idempotency-Key"] = idempotency_key
        return headers

    def _request(self, method: str, path: str, **kwargs) -> Dict[str, Any]:
        url = f"{MP_BASE_URL}{path}"
        try:
            response = requests.request(
                method, url, timeout=self.timeout, **kwargs
            )
        except requests.RequestException as exc:
            log.error("mp_prod_network_error path=%s error=%s", path, type(exc).__name__)
            raise PaymentConfigurationError("MERCADOPAGO_PROD_NETWORK_ERROR") from exc

        if response.status_code >= 400:
            # Não vaza corpo cru no log: pode conter dado de pagador.
            log.error(
                "mp_prod_http_error path=%s status=%s",
                path,
                response.status_code,
            )
            raise PaymentConfigurationError(
                f"MERCADOPAGO_PROD_HTTP_{response.status_code}"
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise PaymentConfigurationError("MERCADOPAGO_PROD_INVALID_JSON") from exc

        if not isinstance(body, dict):
            raise PaymentConfigurationError("MERCADOPAGO_PROD_UNEXPECTED_BODY")

        # Trava: token de teste não cobra em produção. Falhar alto.
        if body.get("live_mode") is False:
            log.error("mp_prod_live_mode_false — token de TESTE em produção")
            raise PaymentConfigurationError("MERCADOPAGO_PROD_TEST_TOKEN_IN_PRODUCTION")

        return body

    def create_preapproval(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        key = (payload.get("metadata") or {}).get("idempotency_key") or "emitemax-checkout"
        return self._request(
            "POST", "/preapproval", headers=self._headers(key), json=payload
        )

    def get_preapproval(self, reference: str) -> Dict[str, Any]:
        return self._request(
            "GET", f"/preapproval/{reference}", headers=self._headers()
        )


# ---------------------------------------------------------------------------
# Provider
# ---------------------------------------------------------------------------


class MercadoPagoProductionProvider:
    """Cobrança real por assinatura (preapproval) no Mercado Pago."""

    name = "mercadopago_prod"

    def __init__(
        self,
        *,
        access_token: Optional[str] = None,
        back_url: Optional[str] = None,
        webhook_url: Optional[str] = None,
        client: Optional[MercadoPagoProductionClient] = None,
    ):
        environment = os.getenv("MERCADOPAGO_PROD_ENVIRONMENT", "").strip().upper()
        if environment != "PRODUCTION":
            raise PaymentConfigurationError(
                "MERCADOPAGO_PROD_ENVIRONMENT_MUST_BE_PRODUCTION"
            )

        self.access_token = access_token or os.getenv("MERCADOPAGO_PROD_ACCESS_TOKEN")
        self.back_url = _require_https(
            back_url or os.getenv("MERCADOPAGO_PROD_BACK_URL"),
            name="MERCADOPAGO_PROD_BACK_URL",
        )
        self.webhook_url = _require_https(
            webhook_url or os.getenv("MERCADOPAGO_PROD_WEBHOOK_URL"),
            name="MERCADOPAGO_PROD_WEBHOOK_URL",
        )
        self.client = client or MercadoPagoProductionClient(
            access_token=self.access_token or ""
        )

    # -- checkout -----------------------------------------------------------

    def create_checkout(
        self,
        *,
        amount: str,
        currency: str,
        idempotency_key: str,
        reference: str,
        provider_plan_id: Optional[str] = None,
        payer_email: Optional[str] = None,
        card_token_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not isinstance(card_token_id, str) or not card_token_id.strip():
            raise ValueError("CARD_TOKEN_REQUIRED")
        if not payer_email:
            raise ValueError("PAYER_EMAIL_REQUIRED")

        payload: Dict[str, Any] = {
            "payer_email": payer_email,
            "card_token_id": card_token_id,
            "status": "authorized",
            "back_url": self.back_url,
            "notification_url": self.webhook_url,
            "auto_recurring": {
                "frequency": 1,
                "frequency_type": "months",
                "transaction_amount": float(amount),
                "currency_id": currency,
            },
            "metadata": {
                "external_reference": reference,
                "idempotency_key": idempotency_key,
            },
        }
        if provider_plan_id:
            payload["preapproval_plan_id"] = provider_plan_id

        response = self.client.create_preapproval(payload)

        init_point = response.get("init_point") or response.get("sandbox_init_point") or ""
        return {
            "provider": self.name,
            "provider_reference": str(response.get("id") or reference),
            "provider_subscription_id": str(response.get("id") or ""),
            "provider_plan_id": provider_plan_id,
            "external_reference": reference,
            "status": str(response.get("status") or "PENDING").upper(),
            "redirect_url": init_point,
            "checkout_url": init_point,
        }

    # -- consulta -----------------------------------------------------------

    def get_payment_status(self, provider_reference: str) -> Dict[str, Any]:
        response = self.client.get_preapproval(provider_reference)
        return {
            "provider_reference": str(response.get("id") or provider_reference),
            "status": _normalizar_status(response.get("status")),
            "provider_subscription_id": str(response.get("id") or provider_reference),
            "provider_plan_id": response.get("preapproval_plan_id"),
            "external_reference": response.get("external_reference"),
        }

    # -- webhook ------------------------------------------------------------

    def verify_webhook(
        self,
        *,
        raw_body: bytes,
        signature: Optional[str],
        request_id: Optional[str] = None,
        data_id: Optional[str] = None,
        **_kwargs: Any,
    ) -> bool:
        """Valida ``x-signature`` conforme o protocolo do Mercado Pago.

        A assinatura não é HMAC do corpo: é ``ts`` + ``data.id`` +
        ``x-request-id``, nessa ordem, separados por ``;``.
        """
        if not signature:
            return False
        secret = os.getenv("MERCADOPAGO_PROD_WEBHOOK_SECRET")
        if not secret:
            log.error("mp_prod_webhook_secret_ausente")
            return False

        parts: Dict[str, str] = {}
        for part in signature.split(","):
            key, separator, value = part.partition("=")
            if separator:
                parts[key.strip()] = value.strip()

        timestamp = parts.get("ts")
        received = parts.get("v1")
        if not timestamp or not received:
            return False

        manifest = []
        if data_id:
            manifest.append(f"id:{str(data_id).lower()}")
        if request_id:
            manifest.append(f"request-id:{request_id}")
        manifest.append(f"ts:{timestamp}")

        expected = hmac.new(
            secret.encode(),
            (";".join(manifest) + ";").encode(),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(expected, received)

    def parse_webhook(
        self, payload: Dict[str, Any], *, data_id: Optional[str] = None, **_kwargs: Any
    ) -> Dict[str, Any]:
        resource = data_id
        if not resource:
            data = payload.get("data")
            resource = data.get("id") if isinstance(data, dict) else payload.get("id")
        if not resource:
            return {"provider_event_id": ""}

        subscription = self.client.get_preapproval(str(resource))
        reference = str(subscription.get("external_reference") or "")
        match = REFERENCE_PATTERN.fullmatch(reference)
        if not match:
            raise ValueError("PAYMENT_MAPPING_MISMATCH")

        recurring = subscription.get("auto_recurring") or {}
        return {
            "provider_event_id": str(
                payload.get("id") or payload.get("event_id") or f"{resource}:{payload.get('action', '')}"
            ),
            "event_type": str(payload.get("type") or "subscription"),
            "status": _normalizar_status(subscription.get("status")),
            "checkout_attempt_id": int(match.group(3)),
            "plan_code": match.group(2),
            "provider_plan_id": subscription.get("preapproval_plan_id"),
            "environment": "PRODUCTION",
            "amount": recurring.get("transaction_amount"),
            "currency": recurring.get("currency_id"),
            "provider_reference": str(resource),
            "provider_subscription_id": str(subscription.get("id") or resource),
            "external_reference": reference,
        }


def _normalizar_status(raw: Any) -> str:
    """``authorized`` do MP vira ``APPROVED``, que é o que libera o acesso."""
    value = str(raw or "PENDING").upper()
    return "APPROVED" if value == "AUTHORIZED" else value


# ---------------------------------------------------------------------------
# Fábrica
# ---------------------------------------------------------------------------


def build_production_payment_provider() -> MercadoPagoProductionProvider:
    """Constrói o provider de produção, falhando alto se a config estiver errada."""
    return MercadoPagoProductionProvider()
