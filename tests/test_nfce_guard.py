"""Testes da trava de segurança da NFC-e.

O que estava errado (até 02/12/2026):
    enviar_nfce_sefaz() devolvia {'sucesso': True, 'protocolo': 'TEST123456'}
    sem falar com a SEFAZ, e assinar_xml_nfce() devolvia o XML sem assinatura.
    O emitente imprimia um cupom de uma nota que nunca existiu.

Estes testes garantem que isso não volta.
"""

import pytest

from services import nfce_guard


class TestGuard:
    def test_padrao_e_desligado(self, monkeypatch):
        monkeypatch.delenv("NFCE_EMISSAO_REAL_ENABLED", raising=False)
        assert nfce_guard.emissao_real_habilitada() is False

    @pytest.mark.parametrize("valor", ["true", "TRUE", "1", "yes", "on", " True "])
    def test_ligar_com_variacoes(self, monkeypatch, valor):
        monkeypatch.setenv("NFCE_EMISSAO_REAL_ENABLED", valor)
        assert nfce_guard.emissao_real_habilitada() is True

    @pytest.mark.parametrize("valor", ["false", "0", "no", "", "talvez"])
    def test_nao_liga_com_valores_estranhos(self, monkeypatch, valor):
        monkeypatch.setenv("NFCE_EMISSAO_REAL_ENABLED", valor)
        assert nfce_guard.emissao_real_habilitada() is False

    def test_bloqueio_nao_diz_sucesso(self):
        info = nfce_guard.bloqueio_emissao()
        assert info["sucesso"] is False
        assert info["status"] == "NFCE_EMISSAO_DESABILITADA"
        assert info["emissao_real"] is False

    def test_mensagem_avisa_que_nada_foi_emitido(self):
        msg = nfce_guard.bloqueio_emissao()["mensagem"]
        assert "Nenhuma nota foi emitida" in msg


class TestSimuladorRemovido:
    def test_enviar_nfce_sefaz_nunca_retorna_sucesso(self):
        from routes.nfce_routes import enviar_nfce_sefaz
        r = enviar_nfce_sefaz("<xml/>", {}, {})
        assert r["sucesso"] is False
        assert r["status"] == "NFCE_NAO_IMPLEMENTADA"

    def test_enviar_nao_inventa_protocolo(self):
        """O protocolo falso ('TEST' + random) era o pior sintoma."""
        from routes.nfce_routes import enviar_nfce_sefaz
        r = enviar_nfce_sefaz("<xml/>", {}, {})
        assert "protocolo" not in r
        assert "chave_acesso" not in r

    def test_enviar_nao_usa_random(self):
        """Duas chamadas seguidas não podem produzir 'autorizações' diferentes."""
        from routes.nfce_routes import enviar_nfce_sefaz
        a = enviar_nfce_sefaz("<xml/>", {}, {})
        b = enviar_nfce_sefaz("<xml/>", {}, {})
        assert a == b

    def test_assinar_xml_nfce_falha_alto(self):
        """Antes devolvia o XML sem assinatura e fingia que estava ok."""
        from routes.nfce_routes import assinar_xml_nfce
        with pytest.raises(NotImplementedError):
            assinar_xml_nfce("<xml/>", {})

    def test_emitente_com_uf_nao_muda_o_resultado(self):
        """Não existe caminho em que 'dá certo' hoje."""
        from routes.nfce_routes import enviar_nfce_sefaz
        for uf in ("MT", "SP", "MS", "SC"):
            r = enviar_nfce_sefaz("<xml/>", {"uf": uf, "uf_codigo": 51}, {})
            assert r["sucesso"] is False


class TestEndpointsNfce:
    def test_nfce_sem_endpoint_confirmado_falha(self):
        """Sem endereço confirmado, falhar é melhor que enviar errado."""
        from services.sefaz_endpoints import UFNaoSuportadaError, urls_nfce
        with pytest.raises(UFNaoSuportadaError):
            urls_nfce("SP")

    def test_mt_e_ms_tem_endpoint(self):
        from services.sefaz_endpoints import urls_nfce
        assert "nfce.sefaz.mt.gov.br" in urls_nfce("MT")["autorizacao"]
        assert "nfce.sefaz.ms.gov.br" in urls_nfce("MS")["autorizacao"]
