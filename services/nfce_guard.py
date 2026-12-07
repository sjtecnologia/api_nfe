"""Trava de segurança da NFC-e — desliga o simulador até a emissão ser real.

Contexto (02/12/2026)
----------------------
`routes/nfce_routes.py` "autorizava" NFC-e sem falar com a SEFAZ:

    def enviar_nfce_sefaz(...):
        '''Modo de teste - Simula autorização da SEFAZ'''
        return {'sucesso': True,
                'protocolo': f'TEST{random.randint(100000, 999999)}'}

e `assinar_xml_nfce` devolvia o XML sem assinatura.

O risco não é comercial, é jurídico: o emitente imprime um cupom achando que
autorizou uma nota que não existe. Este módulo permite manter as telas de
consulta/histórico funcionando e bloquear apenas a EMISSÃO e o CANCELAMENTO
até existir implementação de verdade.

Ligar a emissão real:
    NFCE_EMISSAO_REAL_ENABLED=true
"""

from __future__ import annotations

import os

MENSAGEM_BLOQUEIO = (
    "A emissão de NFC-e está temporariamente desabilitada enquanto a "
    "integração com a SEFAZ é concluída. Nenhuma nota foi emitida. "
    "Use a NF-e (modelo 55) ou fale com o suporte."
)


def _env_ligada(nome: str) -> bool:
    return str(os.getenv(nome, "")).strip().lower() in ("1", "true", "yes", "on")


def emissao_real_habilitada() -> bool:
    """True apenas quando alguém decidir, explicitamente, ligar a emissão.

    O padrão é FALSO de propósito: sem a variável, o sistema não pode emitir
    uma NFC-e falsa para um cliente.
    """
    return _env_ligada("NFCE_EMISSAO_REAL_ENABLED")


def bloqueio_emissao() -> dict:
    """Resposta pronta para o usuário quando a emissão está bloqueada."""
    return {
        "sucesso": False,
        "status": "NFCE_EMISSAO_DESABILITADA",
        "erro": MENSAGEM_BLOQUEIO,
        "mensagem": MENSAGEM_BLOQUEIO,
        "emissao_real": False,
    }
