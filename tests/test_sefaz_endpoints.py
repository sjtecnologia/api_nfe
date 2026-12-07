"""Testes de services/sefaz_endpoints.py — tabela de URLs por UF.

O bug que estes testes travam: o SefazService enviava TODO emitente para a
SEFAZ de São Paulo, então uma nota de MT era recusada. Se alguém voltar a
fixar a URL em SP, o teste de MT quebra.
"""

import pytest

from services.sefaz_endpoints import (
    NFE_POR_UF,
    NFCE_POR_UF,
    UFNaoSuportadaError,
    nome_autorizador,
    normalizar_uf,
    ufs_suportadas_nfe,
    ufs_suportadas_nfce,
    urls_nfce,
    urls_nfe,
)

TODAS_AS_UFS = [
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS",
    "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC",
    "SE", "SP", "TO",
]

SERVICOS_NFE = {
    "autorizacao", "ret_autorizacao", "consulta", "status_servico",
    "recepcao_evento", "inutilizacao", "consulta_cadastro",
}


class TestCobertura:
    def test_todas_as_27_ufs_tem_nfe(self):
        """Nenhum estado pode ficar de fora: era o bug original."""
        faltando = [uf for uf in TODAS_AS_UFS if uf not in NFE_POR_UF]
        assert not faltando, f"UFs sem NF-e: {faltando}"

    def test_cada_uf_tem_todos_os_servicos_nos_dois_ambientes(self):
        for uf in TODAS_AS_UFS:
            for ambiente in ("producao", "homologacao"):
                urls = NFE_POR_UF[uf][ambiente]
                faltando = SERVICOS_NFE - set(urls)
                assert not faltando, f"{uf}/{ambiente} sem {faltando}"

    def test_todas_as_urls_sao_https(self):
        """Certificado A1 só funciona sobre TLS; http seria recusado."""
        for uf in TODAS_AS_UFS:
            for ambiente in ("producao", "homologacao"):
                for servico, url in NFE_POR_UF[uf][ambiente].items():
                    assert url.startswith("https://"), (
                        f"{uf}/{ambiente}/{servico} não é https: {url}"
                    )

    def test_producao_e_homologacao_diferentes(self):
        """Se os dois ambientes apontarem para o mesmo host, é erro de cópia."""
        for uf in TODAS_AS_UFS:
            prod = NFE_POR_UF[uf]["producao"]["autorizacao"]
            hom = NFE_POR_UF[uf]["homologacao"]["autorizacao"]
            assert prod != hom, f"{uf}: produção e homologação iguais"


class TestMT:
    """O caso concreto que motivou o conserto."""

    def test_mt_vai_para_servidor_de_mato_grosso(self):
        urls = urls_nfe("MT", "producao")
        assert "mt.gov.br" in urls["autorizacao"]
        assert "sp.gov.br" not in urls["autorizacao"]

    def test_mt_homologacao(self):
        urls = urls_nfe("MT", "homologacao")
        assert urls["autorizacao"].startswith("https://homologacao.sefaz.mt.gov.br/")

    def test_mt_caminho_v2(self):
        """MT usa /nfews/v2/ — diferente do /ws/ de SP."""
        assert "/nfews/v2/services/NfeAutorizacao4" in urls_nfe("MT")["autorizacao"]

    def test_nfce_mt_producao(self):
        urls = urls_nfce("MT", "producao")
        assert "nfce.sefaz.mt.gov.br/nfcews" in urls["autorizacao"]

    def test_nfce_mt_homologacao(self):
        urls = urls_nfce("MT", "homologacao")
        assert "homologacao.sefaz.mt.gov.br/nfcews" in urls["autorizacao"]


class TestSPNaoRegrediu:
    def test_sp_continua_com_url_de_sp(self):
        urls = urls_nfe("SP", "producao")
        assert urls["autorizacao"] == (
            "https://nfe.fazenda.sp.gov.br/ws/nfeautorizacao4.asmx"
        )

    def test_sp_homologacao(self):
        urls = urls_nfe("SP", "homologacao")
        assert urls["autorizacao"] == (
            "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfeautorizacao4.asmx"
        )


class TestAutorizadoresCompartilhados:
    def test_svrs_para_santa_catarina(self):
        assert "svrs.rs.gov.br" in urls_nfe("SC")["autorizacao"]

    def test_svrs_para_tocantins(self):
        assert "svrs.rs.gov.br" in urls_nfe("TO")["autorizacao"]

    def test_svan_para_maranhao(self):
        assert "sefazvirtual.fazenda.gov.br" in urls_nfe("MA")["autorizacao"]

    def test_rs_tem_servidor_proprio_nao_svrs(self):
        assert "sefazrs.rs.gov.br" in urls_nfe("RS")["autorizacao"]

    def test_nome_autorizador(self):
        assert nome_autorizador("MT") == "MT"
        assert nome_autorizador("SC") == "SVRS"
        assert nome_autorizador("MA") == "SVAN"
        assert nome_autorizador("XX") == "desconhecido"


class TestErros:
    def test_uf_invalida(self):
        with pytest.raises(UFNaoSuportadaError):
            urls_nfe("XX")

    def test_uf_vazia(self):
        with pytest.raises(UFNaoSuportadaError):
            urls_nfe("")

    def test_ambiente_invalido(self):
        with pytest.raises(ValueError):
            urls_nfe("MT", "teste")

    def test_nfce_de_uf_nao_confirmada_falha_alto(self):
        """Melhor quebrar aqui do que mandar a nota para o servidor errado."""
        with pytest.raises(UFNaoSuportadaError):
            urls_nfce("SP")

    def test_listas_de_ufs(self):
        assert len(ufs_suportadas_nfe()) == 27
        assert ufs_suportadas_nfce() == ["MS", "MT"]


class TestNormalizacao:
    @pytest.mark.parametrize("entrada,esperado", [
        ("mt", "MT"), ("MT", "MT"), (" Mt ", "MT"),
        ("", None), (None, None), ("Mato Grosso", None), ("M", None),
    ])
    def test_normalizar(self, entrada, esperado):
        assert normalizar_uf(entrada) == esperado

    def test_urls_aceita_minuscula(self):
        assert urls_nfe("mt") == urls_nfe("MT")


class TestRetornoCopia:
    def test_nao_expoe_o_dict_interno(self):
        """Quem alterar o retorno não pode corromper o mapa global."""
        urls = urls_nfe("MT")
        urls["autorizacao"] = "https://errado.example.com"
        assert "mt.gov.br" in NFE_POR_UF["MT"]["producao"]["autorizacao"]

    def test_nfce_nao_expoe_dict_interno(self):
        urls = urls_nfce("MT")
        urls["autorizacao"] = "x"
        assert "nfce.sefaz.mt.gov.br" in NFCE_POR_UF["MT"]["producao"]["autorizacao"]


class TestSefazServiceUsaUF:
    """O conserto de verdade: SefazService não pode mais fixar SP."""

    def test_sefaz_service_mt_usa_servidor_mt(self):
        from services.sefaz_service import SefazService
        s = SefazService(ambiente="producao", uf="MT")
        assert "mt.gov.br" in s.urls["autorizacao"]
        assert "sp.gov.br" not in s.urls["autorizacao"]

    def test_sefaz_service_mt_homologacao(self):
        from services.sefaz_service import SefazService
        s = SefazService(ambiente="homologacao", uf="MT")
        assert s.urls["autorizacao"].startswith(
            "https://homologacao.sefaz.mt.gov.br/"
        )

    def test_sefaz_service_sem_uf_mantem_sp(self):
        """Compatibilidade: chamadas antigas sem UF não podem quebrar."""
        from services.sefaz_service import SefazService
        s = SefazService(ambiente="producao")
        assert "nfe.fazenda.sp.gov.br" in s.urls["autorizacao"]

    def test_sefaz_service_urls_override_tem_prioridade(self):
        """Contingência SVC continua funcionando por cima da tabela."""
        from services.sefaz_service import SefazService
        override = {"autorizacao": "https://svc.exemplo/x.asmx"}
        s = SefazService(ambiente="producao", uf="MT", urls_override=override)
        assert s.urls["autorizacao"] == "https://svc.exemplo/x.asmx"

    def test_sefaz_service_uf_invalida_falha(self):
        from services.sefaz_service import SefazService
        with pytest.raises(ValueError):
            SefazService(ambiente="producao", uf="ZZ")


class TestUFDaChave:
    def test_uf_da_chave_mt(self):
        from services.sefaz_endpoints import uf_da_chave
        assert uf_da_chave("51" + "0" * 42) == "MT"

    def test_uf_da_chave_sp(self):
        from services.sefaz_endpoints import uf_da_chave
        assert uf_da_chave("35" + "0" * 42) == "SP"

    def test_uf_da_chave_invalida(self):
        from services.sefaz_endpoints import uf_da_chave
        assert uf_da_chave("") is None
        assert uf_da_chave("123") is None
        assert uf_da_chave("abc") is None

    def test_uf_da_chave_ignora_formatacao(self):
        from services.sefaz_endpoints import uf_da_chave
        chave = "51" + "9" * 42
        formatada = " ".join(chave[i:i+4] for i in range(0, 44, 4))
        assert uf_da_chave(formatada) == "MT"

    def test_todas_as_ufs_tem_codigo_ibge(self):
        from services.sefaz_endpoints import IBGE_PARA_UF
        siglas = set(IBGE_PARA_UF.values())
        assert siglas == set(TODAS_AS_UFS)
