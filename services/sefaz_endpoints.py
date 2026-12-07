"""Endereços dos webservices da SEFAZ por UF, para NF-e (mod 55) e NFC-e (mod 65).

Motivo: `services/sefaz_service.py` tinha a URL da SEFAZ-SP fixa no código.
Todo emitente fora de SP enviava o XML (com o cUF do seu estado) para o
servidor de São Paulo e a nota era recusada. Ver
`artifacts/emitemax-mt-peixaria-diagnostico.md`.

Fontes (consultadas em 02/12/2026):
    Portal Nacional da NF-e ........ www.nfe.fazenda.gov.br/portal/webServices.aspx
    Portal Nacional (homologação) .. hom.nfe.fazenda.gov.br/portal/webServices.aspx
    Portal SVRS .................... dfe-portal.svrs.rs.gov.br/NFE/Servicos
    SEFAZ-MS ....................... sefaz.ms.gov.br/documentos-fiscais-eletronicos/nf-e/
    SEFAZ-MT (NFC-e) ............... sefaz.mt.gov.br/portal/nfce?pg=cGdJbmZvcm1hY2Fv
    SEFAZ-PR ....................... sped.fazenda.pr.gov.br (Endereços 4.00)

Atenção — autorizadores compartilhados:
    SVRS  atende AC, AL, AP, CE, DF, ES, PA, PB, PI, RJ, RN, RO, RR, SC, SE, TO
    SVAN  atende MA
    Esses estados NÃO têm servidor próprio; é por isso que o mapa deles
    aponta para o mesmo host.

    Em contingência (não coberto aqui):
        SVC-AN -> AC, AL, AP, CE, DF, ES, MG, PA, PB, PI, RJ, RN, RO, RR, RS, SC, SE, SP, TO
        SVC-RS -> AM, BA, GO, MA, MS, MT, PE, PR
"""

from __future__ import annotations

from typing import Dict, Optional

# ---------------------------------------------------------------- NF-e (55)
# Estrutura: UF -> {serviço: URL}
_NFE_SP = {
    "producao": {
        "autorizacao": "https://nfe.fazenda.sp.gov.br/ws/nfeautorizacao4.asmx",
        "ret_autorizacao": "https://nfe.fazenda.sp.gov.br/ws/nferetautorizacao4.asmx",
        "consulta": "https://nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx",
        "status_servico": "https://nfe.fazenda.sp.gov.br/ws/nfestatusservico4.asmx",
        "recepcao_evento": "https://nfe.fazenda.sp.gov.br/ws/nferecepcaoevento4.asmx",
        "inutilizacao": "https://nfe.fazenda.sp.gov.br/ws/nfeinutilizacao4.asmx",
        "consulta_cadastro": "https://nfe.fazenda.sp.gov.br/ws/cadconsultacadastro4.asmx",
    },
    "homologacao": {
        "autorizacao": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfeautorizacao4.asmx",
        "ret_autorizacao": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nferetautorizacao4.asmx",
        "consulta": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfeconsultaprotocolo4.asmx",
        "status_servico": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfestatusservico4.asmx",
        "recepcao_evento": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nferecepcaoevento4.asmx",
        "inutilizacao": "https://homologacao.nfe.fazenda.sp.gov.br/ws/nfeinutilizacao4.asmx",
        "consulta_cadastro": "https://homologacao.nfe.fazenda.sp.gov.br/ws/cadconsultacadastro4.asmx",
    },
}

_NFE_AM = {
    "producao": {
        "autorizacao": "https://nfe.sefaz.am.gov.br/services2/services/NfeAutorizacao4",
        "ret_autorizacao": "https://nfe.sefaz.am.gov.br/services2/services/NfeRetAutorizacao4",
        "consulta": "https://nfe.sefaz.am.gov.br/services2/services/NfeConsulta4",
        "status_servico": "https://nfe.sefaz.am.gov.br/services2/services/NfeStatusServico4",
        "recepcao_evento": "https://nfe.sefaz.am.gov.br/services2/services/RecepcaoEvento4",
        "inutilizacao": "https://nfe.sefaz.am.gov.br/services2/services/NfeInutilizacao4",
        "consulta_cadastro": "https://nfe.sefaz.am.gov.br/services2/services/CadConsultaCadastro4",
    },
    "homologacao": {
        "autorizacao": "https://homnfe.sefaz.am.gov.br/services2/services/NfeAutorizacao4",
        "ret_autorizacao": "https://homnfe.sefaz.am.gov.br/services2/services/NfeRetAutorizacao4",
        "consulta": "https://homnfe.sefaz.am.gov.br/services2/services/NfeConsulta4",
        "status_servico": "https://homnfe.sefaz.am.gov.br/services2/services/NfeStatusServico4",
        "recepcao_evento": "https://homnfe.sefaz.am.gov.br/services2/services/RecepcaoEvento4",
        "inutilizacao": "https://homnfe.sefaz.am.gov.br/services2/services/NfeInutilizacao4",
        "consulta_cadastro": "https://homnfe.sefaz.am.gov.br/services2/services/CadConsultaCadastro4",
    },
}

_NFE_BA = {
    "producao": {
        "autorizacao": "https://nfe.sefaz.ba.gov.br/webservices/NFeAutorizacao4/NFeAutorizacao4.asmx",
        "ret_autorizacao": "https://nfe.sefaz.ba.gov.br/webservices/NFeRetAutorizacao4/NFeRetAutorizacao4.asmx",
        "consulta": "https://nfe.sefaz.ba.gov.br/webservices/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
        "status_servico": "https://nfe.sefaz.ba.gov.br/webservices/NFeStatusServico4/NFeStatusServico4.asmx",
        "recepcao_evento": "https://nfe.sefaz.ba.gov.br/webservices/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
        "inutilizacao": "https://nfe.sefaz.ba.gov.br/webservices/NFeInutilizacao4/NFeInutilizacao4.asmx",
        "consulta_cadastro": "https://nfe.sefaz.ba.gov.br/webservices/CadConsultaCadastro4/CadConsultaCadastro4.asmx",
    },
    "homologacao": {
        "autorizacao": "https://hnfe.sefaz.ba.gov.br/webservices/NFeAutorizacao4/NFeAutorizacao4.asmx",
        "ret_autorizacao": "https://hnfe.sefaz.ba.gov.br/webservices/NFeRetAutorizacao4/NFeRetAutorizacao4.asmx",
        "consulta": "https://hnfe.sefaz.ba.gov.br/webservices/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
        "status_servico": "https://hnfe.sefaz.ba.gov.br/webservices/NFeStatusServico4/NFeStatusServico4.asmx",
        "recepcao_evento": "https://hnfe.sefaz.ba.gov.br/webservices/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
        "inutilizacao": "https://hnfe.sefaz.ba.gov.br/webservices/NFeInutilizacao4/NFeInutilizacao4.asmx",
        "consulta_cadastro": "https://hnfe.sefaz.ba.gov.br/webservices/CadConsultaCadastro4/CadConsultaCadastro4.asmx",
    },
}

_NFE_GO = {
    "producao": {
        "autorizacao": "https://nfe.sefaz.go.gov.br/nfe/services/NFeAutorizacao4",
        "ret_autorizacao": "https://nfe.sefaz.go.gov.br/nfe/services/NFeRetAutorizacao4",
        "consulta": "https://nfe.sefaz.go.gov.br/nfe/services/NFeConsultaProtocolo4",
        "status_servico": "https://nfe.sefaz.go.gov.br/nfe/services/NFeStatusServico4",
        "recepcao_evento": "https://nfe.sefaz.go.gov.br/nfe/services/NFeRecepcaoEvento4",
        "inutilizacao": "https://nfe.sefaz.go.gov.br/nfe/services/NFeInutilizacao4",
        "consulta_cadastro": "https://nfe.sefaz.go.gov.br/nfe/services/CadConsultaCadastro4",
    },
    "homologacao": {
        "autorizacao": "https://homolog.sefaz.go.gov.br/nfe/services/NFeAutorizacao4",
        "ret_autorizacao": "https://homolog.sefaz.go.gov.br/nfe/services/NFeRetAutorizacao4",
        "consulta": "https://homolog.sefaz.go.gov.br/nfe/services/NFeConsultaProtocolo4",
        "status_servico": "https://homolog.sefaz.go.gov.br/nfe/services/NFeStatusServico4",
        "recepcao_evento": "https://homolog.sefaz.go.gov.br/nfe/services/NFeRecepcaoEvento4",
        "inutilizacao": "https://homolog.sefaz.go.gov.br/nfe/services/NFeInutilizacao4",
        "consulta_cadastro": "https://homolog.sefaz.go.gov.br/nfe/services/CadConsultaCadastro4",
    },
}

_NFE_MG = {
    "producao": {
        "autorizacao": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeAutorizacao4",
        "ret_autorizacao": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeRetAutorizacao4",
        "consulta": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeConsultaProtocolo4",
        "status_servico": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeStatusServico4",
        "recepcao_evento": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeRecepcaoEvento4",
        "inutilizacao": "https://nfe.fazenda.mg.gov.br/nfe2/services/NFeInutilizacao4",
        "consulta_cadastro": "https://nfe.fazenda.mg.gov.br/nfe2/services/CadConsultaCadastro4",
    },
    "homologacao": {
        "autorizacao": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeAutorizacao4",
        "ret_autorizacao": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeRetAutorizacao4",
        "consulta": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeConsultaProtocolo4",
        "status_servico": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeStatusServico4",
        "recepcao_evento": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeRecepcaoEvento4",
        "inutilizacao": "https://hnfe.fazenda.mg.gov.br/nfe2/services/NFeInutilizacao4",
        "consulta_cadastro": "https://hnfe.fazenda.mg.gov.br/nfe2/services/CadConsultaCadastro4",
    },
}

_NFE_MS = {
    "producao": {
        "autorizacao": "https://nfe.sefaz.ms.gov.br/ws/NFeAutorizacao4",
        "ret_autorizacao": "https://nfe.sefaz.ms.gov.br/ws/NFeRetAutorizacao4",
        "consulta": "https://nfe.sefaz.ms.gov.br/ws/NFeConsultaProtocolo4",
        "status_servico": "https://nfe.sefaz.ms.gov.br/ws/NFeStatusServico4",
        "recepcao_evento": "https://nfe.sefaz.ms.gov.br/ws/NFeRecepcaoEvento4",
        "inutilizacao": "https://nfe.sefaz.ms.gov.br/ws/NFeInutilizacao4",
        "consulta_cadastro": "https://nfe.sefaz.ms.gov.br/ws/CadConsultaCadastro4",
    },
    "homologacao": {
        "autorizacao": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeAutorizacao4",
        "ret_autorizacao": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeRetAutorizacao4",
        "consulta": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeConsultaProtocolo4",
        "status_servico": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeStatusServico4",
        "recepcao_evento": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeRecepcaoEvento4",
        "inutilizacao": "https://hom.nfe.sefaz.ms.gov.br/ws/NFeInutilizacao4",
        "consulta_cadastro": "https://hom.nfe.sefaz.ms.gov.br/ws/CadConsultaCadastro4",
    },
}

_NFE_MT = {
    "producao": {
        "autorizacao": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeAutorizacao4",
        "ret_autorizacao": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeRetAutorizacao4",
        "consulta": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeConsulta4",
        "status_servico": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeStatusServico4",
        "recepcao_evento": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/RecepcaoEvento4",
        "inutilizacao": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/NfeInutilizacao4",
        "consulta_cadastro": "https://nfe.sefaz.mt.gov.br/nfews/v2/services/CadConsultaCadastro4",
    },
    "homologacao": {
        "autorizacao": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeAutorizacao4",
        "ret_autorizacao": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeRetAutorizacao4",
        "consulta": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeConsulta4",
        "status_servico": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeStatusServico4",
        "recepcao_evento": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/RecepcaoEvento4",
        "inutilizacao": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/NfeInutilizacao4",
        "consulta_cadastro": "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/CadConsultaCadastro4",
    },
}

_NFE_PE = {
    "producao": {
        "autorizacao": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeAutorizacao4",
        "ret_autorizacao": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeRetAutorizacao4",
        "consulta": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeConsultaProtocolo4",
        "status_servico": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeStatusServico4",
        "recepcao_evento": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeRecepcaoEvento4",
        "inutilizacao": "https://nfe.sefaz.pe.gov.br/nfe-service/services/NFeInutilizacao4",
        "consulta_cadastro": "https://nfe.sefaz.pe.gov.br/nfe-service/services/CadConsultaCadastro4",
    },
    "homologacao": {
        "autorizacao": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeAutorizacao4",
        "ret_autorizacao": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeRetAutorizacao4",
        "consulta": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeConsultaProtocolo4",
        "status_servico": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeStatusServico4",
        "recepcao_evento": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeRecepcaoEvento4",
        "inutilizacao": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/NFeInutilizacao4",
        "consulta_cadastro": "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/CadConsultaCadastro4",
    },
}

_NFE_PR = {
    "producao": {
        "autorizacao": "https://nfe.sefa.pr.gov.br/nfe/NFeAutorizacao4",
        "ret_autorizacao": "https://nfe.sefa.pr.gov.br/nfe/NFeRetAutorizacao4",
        "consulta": "https://nfe.sefa.pr.gov.br/nfe/NFeConsultaProtocolo4",
        "status_servico": "https://nfe.sefa.pr.gov.br/nfe/NFeStatusServico4",
        "recepcao_evento": "https://nfe.sefa.pr.gov.br/nfe/NFeRecepcaoEvento4",
        "inutilizacao": "https://nfe.sefa.pr.gov.br/nfe/NFeInutilizacao4",
        "consulta_cadastro": "https://nfe.sefa.pr.gov.br/nfe/CadConsultaCadastro4",
    },
    "homologacao": {
        "autorizacao": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeAutorizacao4",
        "ret_autorizacao": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeRetAutorizacao4",
        "consulta": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeConsultaProtocolo4",
        "status_servico": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeStatusServico4",
        "recepcao_evento": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeRecepcaoEvento4",
        "inutilizacao": "https://homologacao.nfe.sefa.pr.gov.br/nfe/NFeInutilizacao4",
        "consulta_cadastro": "https://homologacao.nfe.sefa.pr.gov.br/nfe/CadConsultaCadastro4",
    },
}

_NFE_RS = {
    "producao": {
        "autorizacao": "https://nfe.sefazrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
        "ret_autorizacao": "https://nfe.sefazrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
        "consulta": "https://nfe.sefazrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
        "status_servico": "https://nfe.sefazrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
        "recepcao_evento": "https://nfe.sefazrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
        "inutilizacao": "https://nfe.sefazrs.rs.gov.br/ws/nfeinutilizacao/nfeinutilizacao4.asmx",
        "consulta_cadastro": "https://cad.svrs.rs.gov.br/ws/cadconsultacadastro/cadconsultacadastro4.asmx",
    },
    "homologacao": {
        "autorizacao": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
        "ret_autorizacao": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
        "consulta": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
        "status_servico": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
        "recepcao_evento": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
        "inutilizacao": "https://nfe-homologacao.sefazrs.rs.gov.br/ws/nfeinutilizacao/nfeinutilizacao4.asmx",
        "consulta_cadastro": "https://cad-homologacao.svrs.rs.gov.br/ws/cadconsultacadastro/cadconsultacadastro4.asmx",
    },
}

# SVRS é o autorizador de fato para estes estados
_NFE_SVRS = {
    "producao": {
        "autorizacao": "https://nfe.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
        "ret_autorizacao": "https://nfe.svrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
        "consulta": "https://nfe.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
        "status_servico": "https://nfe.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
        "recepcao_evento": "https://nfe.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
        "inutilizacao": "https://nfe.svrs.rs.gov.br/ws/nfeinutilizacao/nfeinutilizacao4.asmx",
        "consulta_cadastro": "https://cad.svrs.rs.gov.br/ws/cadconsultacadastro/cadconsultacadastro4.asmx",
    },
    "homologacao": {
        "autorizacao": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
        "ret_autorizacao": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
        "consulta": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
        "status_servico": "https://nfe-homologacao.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
        "recepcao_evento": "https://nfe-homologacao.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
        "inutilizacao": "https://nfe-homologacao.svrs.rs.gov.br/ws/nfeinutilizacao/nfeinutilizacao4.asmx",
        "consulta_cadastro": "https://cad-homologacao.svrs.rs.gov.br/ws/cadconsultacadastro/cadconsultacadastro4.asmx",
    },
}

# SVAN atende apenas o Maranhão
_NFE_SVAN = {
    "producao": {
        "autorizacao": "https://sefazvirtual.fazenda.gov.br/NFeAutorizacao4/NFeAutorizacao4.asmx",
        "ret_autorizacao": "https://sefazvirtual.fazenda.gov.br/NFeRetAutorizacao4/NFeRetAutorizacao4.asmx",
        "consulta": "https://sefazvirtual.fazenda.gov.br/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
        "status_servico": "https://sefazvirtual.fazenda.gov.br/NFeStatusServico4/NFeStatusServico4.asmx",
        "recepcao_evento": "https://sefazvirtual.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
        "inutilizacao": "https://sefazvirtual.fazenda.gov.br/NFeInutilizacao4/NFeInutilizacao4.asmx",
        "consulta_cadastro": "https://sefazvirtual.fazenda.gov.br/CadConsultaCadastro4/CadConsultaCadastro4.asmx",
    },
    "homologacao": {
        "autorizacao": "https://hom.sefazvirtual.fazenda.gov.br/NFeAutorizacao4/NFeAutorizacao4.asmx",
        "ret_autorizacao": "https://hom.sefazvirtual.fazenda.gov.br/NFeRetAutorizacao4/NFeRetAutorizacao4.asmx",
        "consulta": "https://hom.sefazvirtual.fazenda.gov.br/NFeConsultaProtocolo4/NFeConsultaProtocolo4.asmx",
        "status_servico": "https://hom.sefazvirtual.fazenda.gov.br/NFeStatusServico4/NFeStatusServico4.asmx",
        "recepcao_evento": "https://hom.sefazvirtual.fazenda.gov.br/NFeRecepcaoEvento4/NFeRecepcaoEvento4.asmx",
        "inutilizacao": "https://hom.sefazvirtual.fazenda.gov.br/NFeInutilizacao4/NFeInutilizacao4.asmx",
        "consulta_cadastro": "https://hom.sefazvirtual.fazenda.gov.br/CadConsultaCadastro4/CadConsultaCadastro4.asmx",
    },
}

# UF -> bloco de URLs (NF-e)
NFE_POR_UF: Dict[str, Dict[str, Dict[str, str]]] = {
    "SP": _NFE_SP,
    "AM": _NFE_AM,
    "BA": _NFE_BA,
    "GO": _NFE_GO,
    "MG": _NFE_MG,
    "MS": _NFE_MS,
    "MT": _NFE_MT,
    "PE": _NFE_PE,
    "PR": _NFE_PR,
    "RS": _NFE_RS,
    # SVRS — autorizador próprio dos estados abaixo
    "AC": _NFE_SVRS,
    "AL": _NFE_SVRS,
    "AP": _NFE_SVRS,
    "CE": _NFE_SVRS,
    "DF": _NFE_SVRS,
    "ES": _NFE_SVRS,
    "PA": _NFE_SVRS,
    "PB": _NFE_SVRS,
    "PI": _NFE_SVRS,
    "RJ": _NFE_SVRS,
    "RN": _NFE_SVRS,
    "RO": _NFE_SVRS,
    "RR": _NFE_SVRS,
    "SC": _NFE_SVRS,
    "SE": _NFE_SVRS,
    "TO": _NFE_SVRS,
    # SVAN
    "MA": _NFE_SVAN,
}

# --------------------------------------------------------------- NFC-e (65)
# Só os autorizadores cujos endereços foram confirmados no portal do estado.
# Os demais emitentes de NFC-e usam o próprio autorizador da UF (mesmo host
# da NF-e, mas com /nfcews/ em vez de /nfews/); não incluídos aqui sem
# confirmação na fonte.
_NFCE_MT = {
    "producao": {
        "autorizacao": "https://nfce.sefaz.mt.gov.br/nfcews/services/NfeAutorizacao4",
        "ret_autorizacao": "https://nfce.sefaz.mt.gov.br/nfcews/services/NfeRetAutorizacao4",
        "consulta": "https://nfce.sefaz.mt.gov.br/nfcews/services/NfeConsulta4",
        "status_servico": "https://nfce.sefaz.mt.gov.br/nfcews/services/NfeStatusServico4",
        "recepcao_evento": "https://nfce.sefaz.mt.gov.br/nfcews/services/RecepcaoEvento4",
        "inutilizacao": "https://nfce.sefaz.mt.gov.br/nfcews/services/NfeInutilizacao4",
    },
    "homologacao": {
        "autorizacao": "https://homologacao.sefaz.mt.gov.br/nfcews/services/NfeAutorizacao4",
        "ret_autorizacao": "https://homologacao.sefaz.mt.gov.br/nfcews/services/NfeRetAutorizacao4",
        "consulta": "https://homologacao.sefaz.mt.gov.br/nfcews/services/NfeConsulta4",
        "status_servico": "https://homologacao.sefaz.mt.gov.br/nfcews/services/NfeStatusServico4",
        "recepcao_evento": "https://homologacao.sefaz.mt.gov.br/nfcews/services/RecepcaoEvento4",
        "inutilizacao": "https://homologacao.sefaz.mt.gov.br/nfcews/services/NfeInutilizacao4",
    },
}

_NFCE_MS = {
    "producao": {
        "autorizacao": "https://nfce.sefaz.ms.gov.br/ws/NFeAutorizacao4",
        "ret_autorizacao": "https://nfce.sefaz.ms.gov.br/ws/NFeRetAutorizacao4",
        "consulta": "https://nfce.sefaz.ms.gov.br/ws/NFeConsultaProtocolo4",
        "status_servico": "https://nfce.sefaz.ms.gov.br/ws/NFeStatusServico4",
        "recepcao_evento": "https://nfce.sefaz.ms.gov.br/ws/NFeRecepcaoEvento4",
        "inutilizacao": "https://nfce.sefaz.ms.gov.br/ws/NFeInutilizacao4",
    },
    "homologacao": {
        "autorizacao": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeAutorizacao4",
        "ret_autorizacao": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeRetAutorizacao4",
        "consulta": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeConsultaProtocolo4",
        "status_servico": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeStatusServico4",
        "recepcao_evento": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeRecepcaoEvento4",
        "inutilizacao": "https://hom.nfce.sefaz.ms.gov.br/ws/NFeInutilizacao4",
    },
}

_NFCE_SVRS = {
    "producao": {
        "autorizacao": "https://nfce.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
        "ret_autorizacao": "https://nfce.svrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
        "consulta": "https://nfce.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
        "status_servico": "https://nfce.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
        "recepcao_evento": "https://nfce.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
        "inutilizacao": "https://nfce.svrs.rs.gov.br/ws/nfeinutilizacao/nfeinutilizacao4.asmx",
    },
    "homologacao": {
        "autorizacao": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeAutorizacao/NFeAutorizacao4.asmx",
        "ret_autorizacao": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeRetAutorizacao/NFeRetAutorizacao4.asmx",
        "consulta": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeConsulta/NfeConsulta4.asmx",
        "status_servico": "https://nfce-homologacao.svrs.rs.gov.br/ws/NfeStatusServico/NfeStatusServico4.asmx",
        "recepcao_evento": "https://nfce-homologacao.svrs.rs.gov.br/ws/recepcaoevento/recepcaoevento4.asmx",
        "inutilizacao": "https://nfce-homologacao.svrs.rs.gov.br/ws/nfeinutilizacao/nfeinutilizacao4.asmx",
    },
}

# UF -> bloco de URLs (NFC-e). Ausente = não confirmado neste módulo.
NFCE_POR_UF: Dict[str, Dict[str, Dict[str, str]]] = {
    "MT": _NFCE_MT,
    "MS": _NFCE_MS,
}


# ------------------------------------------------------------------ helpers
def normalizar_uf(uf: Optional[str]) -> Optional[str]:
    """Devolve a sigla da UF em maiúsculas, ou None se não reconhecer."""
    if not uf:
        return None
    sigla = str(uf).strip().upper()
    if len(sigla) == 2 and sigla.isalpha():
        return sigla
    return None


class UFNaoSuportadaError(ValueError):
    """UF sem endereço de webservice cadastrado para o modelo pedido."""


def urls_nfe(uf: str, ambiente: str = "producao") -> Dict[str, str]:
    """URLs da NF-e (modelo 55) para a UF do emitente.

    Args:
        uf: sigla do estado do EMITENTE (é ele que determina o autorizador).
        ambiente: 'producao' ou 'homologacao'.

    Raises:
        UFNaoSuportadaError: quando a UF não está no mapa.
        ValueError: quando o ambiente não é válido.
    """
    sigla = normalizar_uf(uf)
    if sigla is None:
        raise UFNaoSuportadaError(f"UF inválida: {uf!r}")

    if sigla not in NFE_POR_UF:
        raise UFNaoSuportadaError(
            f"UF {sigla} sem endereço de NF-e cadastrado. "
            f"UFs disponíveis: {', '.join(sorted(NFE_POR_UF))}"
        )

    if ambiente not in ("producao", "homologacao"):
        raise ValueError(
            f"ambiente deve ser 'producao' ou 'homologacao', recebi {ambiente!r}"
        )

    return dict(NFE_POR_UF[sigla][ambiente])


def urls_nfce(uf: str, ambiente: str = "producao") -> Dict[str, str]:
    """URLs da NFC-e (modelo 65) para a UF do emitente.

    Levanta UFNaoSuportadaError para as UFs cujo endereço de NFC-e ainda
    não foi confirmado neste módulo — de propósito: melhor falhar alto do
    que enviar para o servidor errado.
    """
    sigla = normalizar_uf(uf)
    if sigla is None:
        raise UFNaoSuportadaError(f"UF inválida: {uf!r}")

    if sigla not in NFCE_POR_UF:
        raise UFNaoSuportadaError(
            f"UF {sigla} sem endereço de NFC-e cadastrado. "
            f"UFs confirmadas: {', '.join(sorted(NFCE_POR_UF))}"
        )

    if ambiente not in ("producao", "homologacao"):
        raise ValueError(
            f"ambiente deve ser 'producao' ou 'homologacao', recebi {ambiente!r}"
        )

    return dict(NFCE_POR_UF[sigla][ambiente])


# Código IBGE da UF -> sigla. A chave de acesso começa com este código,
# então dá para descobrir o autorizador sem consultar o banco.
IBGE_PARA_UF = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP",
    "17": "TO", "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB",
    "26": "PE", "27": "AL", "28": "SE", "29": "BA", "31": "MG", "32": "ES",
    "33": "RJ", "35": "SP", "41": "PR", "42": "SC", "43": "RS", "50": "MS",
    "51": "MT", "52": "GO", "53": "DF",
}


def uf_por_codigo_ibge(codigo: str) -> Optional[str]:
    """Converte o prefixo de 2 dígitos da chave de acesso na sigla da UF."""
    if not codigo:
        return None
    return IBGE_PARA_UF.get(str(codigo).strip()[:2])


def uf_da_chave(chave_acesso: str) -> Optional[str]:
    """Descobre a UF do emitente a partir da chave de acesso de 44 dígitos."""
    if not chave_acesso:
        return None
    limpa = "".join(ch for ch in str(chave_acesso) if ch.isdigit())
    if len(limpa) != 44:
        return None
    return uf_por_codigo_ibge(limpa[:2])


def nome_autorizador(uf: str) -> str:
    """Diz quem autoriza a NF-e daquela UF (para log e diagnóstico)."""
    sigla = normalizar_uf(uf)
    if sigla is None or sigla not in NFE_POR_UF:
        return "desconhecido"
    bloco = NFE_POR_UF[sigla]["producao"]["autorizacao"]
    if "sefazvirtual" in bloco:
        return "SVAN"
    if "svrs.rs.gov.br" in bloco and sigla not in ("RS",):
        return "SVRS"
    return sigla


def ufs_suportadas_nfe() -> list:
    return sorted(NFE_POR_UF)


def ufs_suportadas_nfce() -> list:
    return sorted(NFCE_POR_UF)
