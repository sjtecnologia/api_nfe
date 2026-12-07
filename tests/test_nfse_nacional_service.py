"""Testes da NFS-e Nacional (Sefin Nacional).

Cobrem o que pode quebrar em produção sem precisar de rede nem certificado:
  - formato do Id do DPS (45 caracteres)
  - série com zeros à esquerda
  - dCompet como AAAA-MM-DD
  - validação da DPS contra o XSD oficial v1.01
  - regras da Sefin que geram rejeição (E0120/E0121/E0128, E0424, E0712)
  - escolha de ambiente e tpAmb
  - seleção do provedor por variável de ambiente

Rodar:  python3 -m pytest tests/test_nfse_nacional_service.py -v
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services import nfse_nacional_service as svc  # noqa: E402


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def dados_minimos(**overrides):
    """DPS válida mínima, com tpEmit=1 (o próprio prestador emite)."""
    base = {
        "ambiente": "homologacao",
        "serie": 1,
        "numero": 1,
        "data_competencia": "2026-12-01",
        "cod_municipio_emissor": "3549805",
        "prestador": {
            "cnpj": "12345678000199",
            "email": "teste@exemplo.com.br",
            "telefone": "17997526150",
            "op_simples_nacional": 3,
            "regime_apuracao_simples": 1,
            "regime_especial": 0,
        },
        "tomador": {
            "cnpj": "98765432000188",
            "nome": "CLIENTE TESTE LTDA",
        },
        "servico": {
            "codigo_tributacao_nacional": "010101",
            "descricao": "Servico de teste",
            "codigo_municipio_prestacao": "3549805",
            "pais_prestacao": "BR",
        },
        "valores": {
            "valor_servico": 100.00,
            "issqn_tributavel": 1,
            "retencao_issqn": 1,
            "aliquota": 5.00,
        },
    }
    base.update(overrides)
    return base


# --------------------------------------------------------------------------
# Id do DPS
# --------------------------------------------------------------------------

def test_id_dps_tem_45_caracteres():
    """Id = 'DPS' + 42 dígitos."""
    id_dps = svc.montar_id_dps("3549805", "12345678000199", 1, 1)
    assert len(id_dps) == 45
    assert id_dps.startswith("DPS")
    assert id_dps[3:].isdigit()


def test_id_dps_cnpj_usa_tipo_2():
    id_dps = svc.montar_id_dps("3549805", "12345678000199", 1, 1)
    # cMun(7) + tipoInsc(1) + inscFed(14)
    assert id_dps[3:10] == "3549805"
    assert id_dps[10] == "2"
    assert id_dps[11:25] == "12345678000199"


def test_id_dps_cpf_usa_tipo_1_e_preenche_14():
    id_dps = svc.montar_id_dps("3549805", "12345678901", 1, 1)
    assert len(id_dps) == 45
    assert id_dps[10] == "1"
    # CPF de 11 dígitos vai com zeros à esquerda até 14
    assert id_dps[11:25] == "00012345678901"


def test_id_dps_documento_invalido_falha():
    with pytest.raises(ValueError):
        svc.montar_id_dps("3549805", "123", 1, 1)


def test_id_dps_municipio_vira_7_digitos():
    id_dps = svc.montar_id_dps("3550308", "12345678000199", 1, 1)
    assert id_dps[3:10] == "3550308"


# --------------------------------------------------------------------------
# Formatação de campos que a Sefin rejeita quando errados
# --------------------------------------------------------------------------

def test_serie_com_zeros_a_esquerda():
    xml, _ = svc.construir_dps(dados_minimos(serie=7))
    assert "<serie>00007</serie>" in xml


def test_dcompet_com_hifens():
    """A Sefin exige AAAA-MM-DD; AAAAMMDD é rejeitado."""
    xml, _ = svc.construir_dps(dados_minimos(data_competencia="2026-12-01"))
    assert "<dCompet>2026-12-01</dCompet>" in xml
    assert "<dCompet>20261201</dCompet>" not in xml


def test_dcompet_aceita_formato_sem_hifen():
    """Se vier AAAAMMDD, precisa ser convertido."""
    xml, _ = svc.construir_dps(dados_minimos(data_competencia="20261201"))
    assert "<dCompet>2026-12-01</dCompet>" in xml


def test_pais_prestacao_iso_2_nao_numerico():
    """cPaisPrestacao é ISO-2 alfabético ('BR'), não o código numérico (1058)."""
    dados = dados_minimos()
    dados["servico"]["pais_prestacao"] = "BR"
    xml, _ = svc.construir_dps(dados)
    assert "1058" not in xml


# --------------------------------------------------------------------------
# Validação contra o XSD oficial
# --------------------------------------------------------------------------

def test_dps_valida_contra_xsd_oficial():
    """A DPS montada precisa passar no XSD v1.01 da Sefin."""
    xml, _ = svc.construir_dps(dados_minimos())
    ok, erros = svc.XsdValidator.validar_dps(xml)
    assert ok, f"XSD rejeitou: {erros[:5]}"


def test_xsd_existe_e_carrega():
    """Os XSDs oficiais precisam estar no pacote."""
    xsd_dir = svc._achar_xsd_dir()
    assert xsd_dir, "diretório de XSD não encontrado"
    for nome in ("DPS_v1.01.xsd", "NFSe_v1.01.xsd", "evento_v1.01.xsd"):
        assert Path(xsd_dir, nome).is_file(), f"falta {nome}"


def test_correcao_do_bug_tsserie_dps():
    """O XSD oficial tem pattern quebrado em TSSerieDPS (^ e $ são literais).

    Sem a correção em memória, NENHUMA série válida passa. Este teste garante
    que a correção está ativa: uma DPS com série preenchida valida.
    """
    xml, _ = svc.construir_dps(dados_minimos(serie=123))
    ok, erros = svc.XsdValidator.validar_dps(xml)
    assert ok, f"correção do TSSerieDPS não está ativa: {erros[:3]}"


# --------------------------------------------------------------------------
# Regras da Sefin que geram rejeição
# --------------------------------------------------------------------------

def test_tpemit_1_nao_envia_im_nome_e_endereco_do_prestador():
    """E0120/E0121/E0128: com tpEmit=1 esses campos NÃO devem ir."""
    dados = dados_minimos()
    dados["prestador"]["inscricao_municipal"] = "123456"
    dados["prestador"]["nome"] = "MINHA EMPRESA LTDA"
    dados["prestador"]["endereco"] = {
        "xLgr": "Rua Teste", "nro": "100", "xBairro": "Centro",
        "cep": "15010000", "cod_municipio": "3549805",
    }
    xml, _ = svc.construir_dps(dados)
    # Nome do prestador não pode aparecer (E0121)
    assert "MINHA EMPRESA LTDA" not in xml
    # E a DPS continua válida
    ok, erros = svc.XsdValidator.validar_dps(xml)
    assert ok, erros[:3]


def test_tpemit_1_nao_envia_valor_recebido():
    """E0424: vReceb não deve ir quando o emitente é o prestador."""
    dados = dados_minimos()
    dados["valores"]["valor_recebido"] = 90.00
    xml, _ = svc.construir_dps(dados)
    assert "vReceb" not in xml
    assert "<vServ>100.00</vServ>" in xml


def test_simples_usa_ptotribsn_nao_indtottrib():
    """E0712: ME/EPP não informa indTotTrib; optante do Simples usa pTotTribSN."""
    dados = dados_minimos()
    dados["prestador"]["op_simples_nacional"] = 3  # ME/EPP do Simples
    xml, _ = svc.construir_dps(dados)
    assert "pTotTribSN" in xml
    assert "<indTotTrib>" not in xml


def test_nao_simples_pode_usar_indtottrib():
    dados = dados_minimos()
    dados["prestador"]["op_simples_nacional"] = 1  # não optante
    dados["prestador"].pop("regime_apuracao_simples", None)
    xml, _ = svc.construir_dps(dados)
    assert "<indTotTrib>0</indTotTrib>" in xml


def test_root_sem_prefixo_ds_no_namespace():
    """E1228: a raiz não pode declarar prefixo de namespace além do padrão."""
    xml, _ = svc.construir_dps(dados_minimos())
    # A raiz DPS declara apenas o namespace padrão
    raiz = xml.split(">", 1)[0] + ">"
    assert "xmlns:ds" not in raiz


# --------------------------------------------------------------------------
# Ambientes
# --------------------------------------------------------------------------

def test_ambientes_mapeados():
    assert svc.AMBIENTES["producao"]["tpAmb"] == "1"
    assert svc.AMBIENTES["homologacao"]["tpAmb"] == "2"
    assert "sefin.nfse.gov.br" in svc.AMBIENTES["producao"]["base"]
    assert "producaorestrita" in svc.AMBIENTES["homologacao"]["base"]


def test_homologacao_usa_tpamb_2():
    xml, _ = svc.construir_dps(dados_minimos(ambiente="homologacao"))
    assert "<tpAmb>2</tpAmb>" in xml


def test_producao_usa_tpamb_1():
    xml, _ = svc.construir_dps(dados_minimos(ambiente="producao"))
    assert "<tpAmb>1</tpAmb>" in xml


# --------------------------------------------------------------------------
# Seleção do provedor (adapter)
# --------------------------------------------------------------------------

def test_provedor_desligado_por_padrao(monkeypatch):
    """Sem NFSE_PROVIDER, tudo continua no GISS — deploy sem risco."""
    from services import nfse_nacional_adapter as ad
    monkeypatch.delenv("NFSE_PROVIDER", raising=False)
    monkeypatch.delenv("NFSE_PROVIDER_5", raising=False)
    assert ad.provedor_configurado(5) is False


def test_provedor_global_liga(monkeypatch):
    from services import nfse_nacional_adapter as ad
    monkeypatch.setenv("NFSE_PROVIDER", "sefin_nacional")
    assert ad.provedor_configurado(5) is True


def test_provedor_por_cliente_sobrepoe(monkeypatch):
    from services import nfse_nacional_adapter as ad
    monkeypatch.delenv("NFSE_PROVIDER", raising=False)
    monkeypatch.setenv("NFSE_PROVIDER_7", "sefin_nacional")
    assert ad.provedor_configurado(7) is True
    assert ad.provedor_configurado(8) is False
