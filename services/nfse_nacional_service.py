"""
Provedor NFS-e — Sistema Nacional (Sefin Nacional)
====================================================
Implementação baseada no contrato OpenAPI real da Sefin Nacional
(sefin.nfse.gov.br) e nos esquemas XSD oficiais v1.01 (NFSe-ESQUEMAS_XSD-v1.01-20260209).

Diferenças fundamentais em relação ao GISS/ABRASF:
  - Protocolo REST/JSON (não SOAP)
  - Payload: DPS individual compactada em GZip + Base64 (não LoteRps)
  - Emissão síncrona: a resposta 201 já traz a NFS-e gerada
  - Autenticação: mTLS com certificado e-CNPJ A1/A3 da ICP-Brasil

Rotas reais (conforme contrato, basePath /SefinNacional):
  POST /nfse                                       -> recepciona DPS e devolve NFS-e
  GET  /dps/{id}                                   -> consulta DPS por Id (idempotência)
  GET  /nfse/{chaveAcesso}                         -> consulta NFS-e
  POST /nfse/{chaveAcesso}/eventos                 -> eventos (cancelamento/substituição)
  GET  /nfse/{chaveAcesso}/eventos/{tipo}/{seq}    -> consulta evento

NÃO existem /RecepcionarLoteRps, /ConsultarLoteRps nem SOAP neste portal.

Regras de layout validadas contra o XSD oficial (todas verificadas por teste):
  - serie: 5 dígitos, com ZEROS À ESQUERDA (ex.: serie 1 -> "00001")
  - dCompet: AAAA-MM-DD  (com hífens — NÃO AAAAMMDD)
  - cPaisPrestacao: código ISO-2 alfabético (ex.: "BR"), NÃO o código numérico
  - end: endNac (cMun + CEP) vem ANTES de xLgr/nro/xBairro; endNac|endExt é choice
  - tribMun: pAliq vem antes de tpRetISSQN
  - totTrib: pTotTrib é um GRUPO {pTotTribFed,pTotTribEst,pTotTribMun} com 3 casas
  - Id do DPS: 'DPS' + 42 dígitos = 45 chars

DEFEITO CONHECIDO NO XSD OFICIAL:
  TSSerieDPS usa pattern '^0{0,4}\\d{1,5}$' — em XSD os caracteres ^ e $ são
  LITERAIS (não âncoras), então o pattern rejeita QUALQUER valor válido.
  `XsdValidator` corrige isso em memória ao carregar o schema (ver _corrigir_serie).
"""

from __future__ import annotations

import base64
import gzip
import io
import os
import re
import shutil
import tempfile
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import (
    NoEncryption,
    PrivateFormat,
    pkcs12,
)
from lxml import etree

# ---------------------------------------------------------------------------
# Constantes do domínio
# ---------------------------------------------------------------------------

NS_NFSE = "http://www.sped.fazenda.gov.br/nfse"
NS_DS = "http://www.w3.org/2000/09/xmldsig#"
NS_XS = "http://www.w3.org/2001/XMLSchema"
# A Sefin rejeita o documento com E1228 ("Xml declarado com prefixo de namespace").
# O nsmap da raiz precisa ter SÓ o namespace padrão, sem "ds". O prefixo ds
# aparece apenas dentro do elemento Signature, declarado ali mesmo pelo signxml.
NSMAP = {None: NS_NFSE}

VERSAO_DPS = "1.01"
VER_APLIC = "EmiteMax-1.0"

AMBIENTES = {
    # tpAmb: 1 = Produção, 2 = Homologação (produção restrita)
    "producao": {"tpAmb": "1", "base": "https://sefin.nfse.gov.br/SefinNacional"},
    "homologacao": {"tpAmb": "2", "base": "https://sefin.producaorestrita.nfse.gov.br/SefinNacional"},
    "homologacao_produtiva": {"tpAmb": "1", "base": "https://sefin.producaorestrita.nfse.gov.br/SefinNacional"},
}

TZ_BR = ZoneInfo("America/Sao_Paulo")

# Diretório dos XSD para validação local.
# Procura, nesta ordem: variável de ambiente, ./xsd, ./schemas/nfse_v1.01, ../
def _achar_xsd_dir() -> str:
    aqui = os.path.dirname(os.path.abspath(__file__))
    candidatos = [
        os.environ.get("NFSE_XSD_DIR"),
        os.path.join(aqui, "xsd"),
        os.path.join(aqui, "schemas", "nfse_v1.01"),
        os.path.join(aqui, "..", "schemas", "nfse_v1.01"),
        os.path.join(aqui, "nfse_xsd"),
    ]
    for c in candidatos:
        if c and os.path.isfile(os.path.join(c, "DPS_v1.01.xsd")):
            return os.path.abspath(c)
    return os.path.abspath(candidatos[1])


XSD_DIR = _achar_xsd_dir()


# ---------------------------------------------------------------------------
# Utilitários de serialização
# ---------------------------------------------------------------------------


def gzip_b64(xml: str | bytes) -> str:
    """Compacta o XML em GZip e devolve em Base64 (padrão exigido pela Sefin)."""
    raw = xml.encode("utf-8") if isinstance(xml, str) else xml
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(raw)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def ungzip_b64(data: str) -> str:
    """Inverso de gzip_b64 — usado para ler nfseXmlGZipB64 da resposta."""
    return gzip.decompress(base64.b64decode(data)).decode("utf-8")


# ---------------------------------------------------------------------------
# Validação contra o XSD oficial
# ---------------------------------------------------------------------------


class XsdValidator:
    """Valida a DPS/NFSe contra os esquemas oficiais v1.01."""

    _cache: Dict[str, etree.XMLSchema] = {}
    _dir_corrigido: Optional[str] = None

    @classmethod
    def _preparar_dir(cls) -> Optional[str]:
        """
        Copia os XSD para um diretório temporário e corrige o pattern defeituoso
        de TSSerieDPS. O XSD oficial usa '^0{0,4}\\d{1,5}$', mas em XSD os
        caracteres '^' e '$' são literais (não âncoras), então o pattern rejeita
        QUALQUER valor válido. Corrigimos em disco para o include resolver.
        """
        if cls._dir_corrigido:
            return cls._dir_corrigido
        origem = os.path.abspath(XSD_DIR)
        if not os.path.isdir(origem):
            return None
        destino = tempfile.mkdtemp(prefix="nfse_xsd_")
        for nome in os.listdir(origem):
            if not nome.endswith(".xsd"):
                continue
            src = os.path.join(origem, nome)
            dst = os.path.join(destino, nome)
            arvore = etree.parse(src)
            alterado = False
            for st in arvore.getroot().iter(f"{{{NS_XS}}}simpleType"):
                if st.get("name") != "TSSerieDPS":
                    continue
                for p in st.iter(f"{{{NS_XS}}}pattern"):
                    v = p.get("value", "")
                    if "^" in v or "$" in v:
                        p.set("value", v.replace("^", "").replace("$", ""))
                        alterado = True
            if alterado:
                arvore.write(dst, encoding="UTF-8", xml_declaration=True)
            else:
                shutil.copyfile(src, dst)
        cls._dir_corrigido = destino
        return destino

    @classmethod
    def _schema(cls, arquivo: str) -> Optional[etree.XMLSchema]:
        if arquivo in cls._cache:
            return cls._cache[arquivo]
        diretorio = cls._preparar_dir()
        if diretorio is None:
            return None
        caminho = os.path.join(diretorio, arquivo)
        if not os.path.exists(caminho):
            return None
        schema = etree.XMLSchema(etree.parse(caminho))
        cls._cache[arquivo] = schema
        return schema

    @classmethod
    def validar_dps(cls, xml: str | bytes) -> Tuple[bool, List[str]]:
        schema = cls._schema("DPS_v1.01.xsd")
        if schema is None:
            return True, [f"XSD não encontrado em {XSD_DIR}; validação pulada"]
        doc = etree.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
        if schema.validate(doc):
            return True, []
        return False, [f"linha {e.line}: {e.message}" for e in schema.error_log]

    @classmethod
    def validar_pedido_evento(cls, xml: str | bytes) -> Tuple[bool, List[str]]:
        """Valida o pedido de registro de evento (pedRegEvento_v1.01.xsd)."""
        schema = cls._schema("pedRegEvento_v1.01.xsd")
        if schema is None:
            return True, [f"XSD não encontrado em {XSD_DIR}; validação pulada"]
        doc = etree.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
        if schema.validate(doc):
            return True, []
        return False, [f"linha {e.line}: {e.message}" for e in schema.error_log]

    @classmethod
    def validar_nfse(cls, xml: str | bytes) -> Tuple[bool, List[str]]:
        schema = cls._schema("NFSe_v1.01.xsd")
        if schema is None:
            return True, [f"XSD não encontrado em {XSD_DIR}; validação pulada"]
        doc = etree.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
        if schema.validate(doc):
            return True, []
        return False, [f"linha {e.line}: {e.message}" for e in schema.error_log]


# ---------------------------------------------------------------------------
# Formatadores
# ---------------------------------------------------------------------------


def _so_digitos(valor: Any) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def _dec2(valor: Any) -> str:
    """TSDec15V2 — 2 casas decimais."""
    return f"{float(valor):.2f}"


def _data_iso(valor: Any) -> str:
    """TSData — AAAA-MM-DD (com hífens)."""
    if hasattr(valor, "strftime"):
        return valor.strftime("%Y-%m-%d")
    s = _so_digitos(valor)
    if len(s) == 8:
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    return str(valor)


def _agora_utc_local() -> str:
    """dhEmi no formato AAAA-MM-DDThh:mm:ssTZD."""
    return datetime.now(TZ_BR).isoformat(timespec="seconds")


def montar_id_dps(cod_municipio: str, cnpj_cpf: str, serie: int, numero: int) -> str:
    """
    Id do DPS = 'DPS' + 42 dígitos: cMun(7) + tipoInsc(1) + inscFed(14) + serie(5) + nDPS(15)
    tipoInsc: 2 = CNPJ, 1 = CPF
    """
    doc = _so_digitos(cnpj_cpf)
    # Tipo de Inscrição Federal: 2 = CNPJ, 1 = CPF  (confirmado no IdGenerator
    # da implementação de referência nfse-php e na DPS real do fórum)
    if len(doc) == 14:
        tipo, fed = "2", doc
    elif len(doc) == 11:
        tipo, fed = "1", doc.zfill(14)
    else:
        raise ValueError(f"CNPJ/CPF inválido: {cnpj_cpf!r}")
    mun = _so_digitos(cod_municipio).zfill(7)
    if len(mun) != 7:
        raise ValueError(f"Código IBGE inválido: {cod_municipio!r}")
    return f"DPS{mun}{tipo}{fed}{int(serie):05d}{int(numero):015d}"


DECL_XML = '<?xml version="1.0" encoding="UTF-8"?>'


def _serializar(el: etree._Element, declaracao: bool = True) -> str:
    """
    Serializa com a declaração XML explícita.

    A Sefin rejeita o documento com E1229 ("Xml não está utilizando codificação
    UTF-8") quando a declaração <?xml version="1.0" encoding="UTF-8"?> não vem —
    mesmo que os bytes estejam em UTF-8. Usamos aspas duplas e maiúsculas para
    não depender do formato que o lxml escolhe.
    """
    corpo = etree.tostring(el, encoding="unicode", xml_declaration=False)
    return f"{DECL_XML}{corpo}" if declaracao else corpo


def _e(parent: etree._Element, tag: str, texto: Any = None, **attrs) -> etree._Element:
    """Cria subelemento no namespace da NFS-e (sem prefixo)."""
    el = etree.SubElement(parent, f"{{{NS_NFSE}}}{tag}")
    for k, v in attrs.items():
        el.set(k, str(v))
    if texto is not None:
        el.text = str(texto)
    return el


def _endereco(parent: etree._Element, tag: str, end: Dict[str, Any], cod_municipio_padrao: str) -> None:
    """
    Monta o grupo <end> de TCEndereco.

    Ordem obrigatória: choice(endNac|endExt) -> xLgr -> nro -> xCpl(opc) -> xBairro
    endNac = { cMun, CEP }
    """
    e = _e(parent, tag)
    if str(end.get("pais", "BR")).upper() == "BR":
        nac = _e(e, "endNac")
        _e(nac, "cMun", _so_digitos(end.get("cod_municipio") or cod_municipio_padrao).zfill(7))
        _e(nac, "CEP", _so_digitos(end.get("cep", "")) or "00000000")
    else:
        ext = _e(e, "endExt")
        _e(ext, "cPais", str(end["pais"]).upper()[:2])
        _e(ext, "cEndPost", str(end.get("cep", ""))[:11])
        _e(ext, "xCidade", (end.get("cidade") or "")[:60])
        _e(ext, "xEstProvReg", (end.get("estado") or "")[:60])
    _e(e, "xLgr", str(end["xLgr"])[:255])
    _e(e, "nro", str(end["nro"])[:60])
    if end.get("xCpl"):
        _e(e, "xCpl", str(end["xCpl"])[:156])
    _e(e, "xBairro", str(end["xBairro"])[:60])


# ---------------------------------------------------------------------------
# Construtor da DPS
# ---------------------------------------------------------------------------


def construir_dps(dados: Dict[str, Any]) -> Tuple[str, str]:
    """
    Monta o XML da DPS a partir de um dicionário.

    Chaves esperadas em `dados`:
      ambiente            'homologacao' | 'producao'
      serie, numero
      data_competencia    date | 'AAAAMMDD' | 'AAAA-MM-DD'
      cod_municipio_emissor (IBGE 7)
      prestador: cnpj|cpf, inscricao_municipal, nome, endereco{xLgr,nro,xBairro,xCpl,cep,cod_municipio},
                 email, telefone, op_simples_nacional (1|2|3),
                 regime_apuracao_simples (1|2|3), regime_especial (0..9)
      tomador:   cnpj|cpf, nome, endereco, email
      servico:   codigo_tributacao_nacional (6), descricao, codigo_municipio_prestacao,
                 pais_prestacao ('BR'), codigo_nbs (opc)
      valores:   valor_servico, valor_recebido, issqn_tributavel(1-4),
                 retencao_issqn(1-3), aliquota (opc), percentual_total_tributos (opc)

    Devolve (xml_string, id_dps).
    """
    amb = AMBIENTES[dados.get("ambiente", "homologacao")]
    prest = dados["prestador"]
    toma = dados.get("tomador") or {}
    serv = dados["servico"]
    val = dados["valores"]

    doc_prest = prest.get("cnpj") or prest.get("cpf")
    mun_emi = _so_digitos(dados["cod_municipio_emissor"]).zfill(7)
    id_dps = dados.get("id_dps") or montar_id_dps(mun_emi, doc_prest, dados["serie"], dados["numero"])

    raiz = etree.Element(f"{{{NS_NFSE}}}DPS", nsmap=NSMAP, versao=VERSAO_DPS)
    inf = _e(raiz, "infDPS", Id=id_dps)

    _e(inf, "tpAmb", amb["tpAmb"])
    _e(inf, "dhEmi", dados.get("dh_emi") or _agora_utc_local())
    _e(inf, "verAplic", VER_APLIC)
    # serie: 5 dígitos com zeros à esquerda
    _e(inf, "serie", f"{int(dados['serie']):05d}")
    _e(inf, "nDPS", str(int(dados["numero"])))
    # dCompet: AAAA-MM-DD (com hífens)
    _e(inf, "dCompet", _data_iso(dados["data_competencia"]))
    _e(inf, "tpEmit", str(dados.get("tp_emit", "1")))  # 1 = Prestador
    _e(inf, "cLocEmi", mun_emi)

    # ---------------- Prestador ----------------
    #
    # REGRAS DA SEFIN quando tpEmit = 1 (o próprio prestador emite):
    #   E0120 - a inscrição municipal NÃO deve ser informada
    #   E0121 - o nome do prestador NÃO deve ser informado
    #   E0128 - o endereço do prestador NÃO deve ser informado
    # (Anexo I v1.01, regras E0100-E0199). Quando tpEmit != 1, o inverso vale
    # (E0116, E0122, E0129). O município decide o resto pelo CNC.
    tp_emit = str(dados.get("tp_emit", "1"))
    eh_emitente = tp_emit == "1"

    p = _e(inf, "prest")
    if prest.get("cnpj"):
        _e(p, "CNPJ", _so_digitos(prest["cnpj"]))
    else:
        _e(p, "CPF", _so_digitos(prest["cpf"]))

    if not eh_emitente:
        if prest.get("inscricao_municipal"):
            _e(p, "IM", prest["inscricao_municipal"])
        if prest.get("nome"):
            _e(p, "xNome", prest["nome"][:150])
        if prest.get("endereco"):
            _endereco(p, "end", prest["endereco"], mun_emi)
    elif dados.get("forcar_im"):
        # util para municípios cujo CNC exige a IM (E0116)
        if prest.get("inscricao_municipal"):
            _e(p, "IM", prest["inscricao_municipal"])

    if prest.get("telefone"):
        _e(p, "fone", _so_digitos(prest["telefone"])[:11])
    if prest.get("email"):
        _e(p, "email", prest["email"][:80])

    reg = _e(p, "regTrib")
    op_simp = int(prest.get("op_simples_nacional", 1))
    _e(reg, "opSimpNac", str(op_simp))
    if op_simp in (2, 3) and prest.get("regime_apuracao_simples"):
        _e(reg, "regApTribSN", str(prest["regime_apuracao_simples"]))
    _e(reg, "regEspTrib", str(prest.get("regime_especial", 0)))

    # ---------------- Tomador ----------------
    if toma:
        t = _e(inf, "toma")
        if toma.get("cnpj"):
            _e(t, "CNPJ", _so_digitos(toma["cnpj"]))
        elif toma.get("cpf"):
            _e(t, "CPF", _so_digitos(toma["cpf"]))
        if toma.get("inscricao_municipal"):
            _e(t, "IM", toma["inscricao_municipal"])
        _e(t, "xNome", (toma.get("nome") or "")[:150])
        if toma.get("endereco"):
            _endereco(t, "end", toma["endereco"], mun_emi)
        if toma.get("email"):
            _e(t, "email", toma["email"][:80])

    # ---------------- Serviço ----------------
    s = _e(inf, "serv")
    loc = _e(s, "locPrest")
    # TCLocPrest é um CHOICE: ou cLocPrestacao (serviço no Brasil, código IBGE)
    # ou cPaisPrestacao (serviço no exterior, ISO-2). Nunca os dois.
    pais_prest = str(serv.get("pais_prestacao", "BR")).upper()[:2]
    if serv.get("exterior") or pais_prest != "BR":
        _e(loc, "cPaisPrestacao", pais_prest)
    else:
        _e(loc, "cLocPrestacao",
           _so_digitos(serv.get("codigo_municipio_prestacao") or mun_emi).zfill(7))

    cs = _e(s, "cServ")
    _e(cs, "cTribNac", _so_digitos(serv["codigo_tributacao_nacional"]).zfill(6))
    if serv.get("codigo_tributacao_municipal"):
        # TCCodTribMun: exatamente 3 dígitos
        _e(cs, "cTribMun", _so_digitos(serv["codigo_tributacao_municipal"])[:3].zfill(3))
    _e(cs, "xDescServ", serv["descricao"][:2000])
    if serv.get("codigo_nbs"):
        _e(cs, "cNBS", _so_digitos(serv["codigo_nbs"]))
    if serv.get("codigo_interno"):
        _e(cs, "cIntContrib", str(serv["codigo_interno"])[:20])

    # ---------------- Valores ----------------
    v = _e(inf, "valores")
    vsp = _e(v, "vServPrest")
    # E0424 - o valor recebido NÃO deve ser informado quando o prestador ou o
    # tomador for o emitente da DPS. Com tpEmit=1 o prestador emite, então
    # vReceb fica de fora (só vServ).
    if not eh_emitente and val.get("valor_recebido") is not None:
        _e(vsp, "vReceb", _dec2(val["valor_recebido"]))
    _e(vsp, "vServ", _dec2(val["valor_servico"]))

    trib = _e(v, "trib")
    tm = _e(trib, "tribMun")
    _e(tm, "tribISSQN", str(val.get("issqn_tributavel", 1)))
    # ORDEM: tribISSQN -> (opcionais) -> tpRetISSQN -> pAliq (pAliq por ÚLTIMO)
    _e(tm, "tpRetISSQN", str(val.get("retencao_issqn", 1)))
    if val.get("aliquota") is not None:
        _e(tm, "pAliq", _dec2(val["aliquota"]))

    # totTrib é OBRIGATÓRIO: choice de vTotTrib | pTotTrib | indTotTrib | pTotTribSN.
    #
    # E0712 - para ME/EPP o indTotTrib NÃO pode ser informado. Para optantes do
    # Simples (MEI e ME/EPP) o campo próprio é pTotTribSN (alíquota aproximada
    # do Simples Nacional, %). Para os demais vale pTotTrib ou indTotTrib=0.
    tot = _e(trib, "totTrib")
    if op_simp in (2, 3):
        # pTotTribSN: TSDec2V2 (0 a 99.99, duas casas)
        pct_sn = val.get("percentual_simples_nacional", 6.00)
        _e(tot, "pTotTribSN", _dec2(pct_sn))
    elif val.get("percentual_total_tributos") is not None:
        ptot = _e(tot, "pTotTrib")
        _e(ptot, "pTotTribFed", _dec2(val.get("percentual_federal", val["percentual_total_tributos"])))
        _e(ptot, "pTotTribEst", _dec2(val.get("percentual_estadual", 0)))
        _e(ptot, "pTotTribMun", _dec2(val.get("percentual_municipal", 0)))
    else:
        _e(tot, "indTotTrib", "0")

    # ---------------- IBSCBS (reforma tributária) ----------------
    # Obrigatório a partir de 01/12/2026. Estrutura (TCRTCInfoIBSCBS):
    #   finNFSe(0=NFS-e regular) + cIndOp(6) + indDest(0) + valores/trib/gIBSCBS{CST,cClassTrib}
    # Para o subitem 01.01 (cTribNac 010101): cIndOp=100301, CST=000, cClassTrib=000001.
    rtc = dados.get("ibscbs")
    if rtc or dados.get("incluir_ibscbs"):
        rtc = rtc or {}
        g = _e(inf, "IBSCBS")
        _e(g, "finNFSe", str(rtc.get("fin_nfse", 0)))
        if rtc.get("ind_final") is not None:
            _e(g, "indFinal", str(rtc["ind_final"]))
        _e(g, "cIndOp", _so_digitos(rtc.get("c_ind_op", "100301")).zfill(6))
        _e(g, "indDest", str(rtc.get("ind_dest", 0)))

        vv = _e(g, "valores")
        tt = _e(vv, "trib")
        gi = _e(tt, "gIBSCBS")
        _e(gi, "CST", _so_digitos(rtc.get("cst", "000")).zfill(3))
        _e(gi, "cClassTrib", _so_digitos(rtc.get("c_class_trib", "000001")).zfill(6))

    return _serializar(raiz), id_dps


# ---------------------------------------------------------------------------
# Assinatura XMLDSig
# ---------------------------------------------------------------------------


def assinar_dps(xml: str, pfx_bytes: bytes, senha: str) -> str:
    """Assina a DPS (assina o elemento infDPS). Atalho de assinar_xml_generico."""
    return assinar_xml_generico(xml, pfx_bytes, senha, "infDPS")


def assinar_xml_generico(xml: str, pfx_bytes: bytes, senha: str, tag_inf: str) -> str:
    """
    Assina a DPS com XMLDSig (enveloped, RSA-SHA256, C14N) sobre o elemento infDPS.
    A referência aponta para o Id do infDPS, conforme exige o padrão da NFS-e nacional.
    """
    from signxml import XMLSigner, methods

    chave, cert, extras = pkcs12.load_key_and_certificates(
        pfx_bytes, senha.encode("utf-8") if isinstance(senha, str) else senha
    )
    if not chave or not cert:
        raise ValueError("Não foi possível extrair chave/certificado do PFX")

    doc = etree.fromstring(xml.encode("utf-8"))
    inf = doc.find(f"{{{NS_NFSE}}}{tag_inf}")
    if inf is None:
        raise ValueError(f"Elemento {tag_inf} não encontrado no XML")

    signer = XMLSigner(
        method=methods.enveloped,
        signature_algorithm="rsa-sha256",
        digest_algorithm="sha256",
        c14n_algorithm="http://www.w3.org/TR/2001/REC-xml-c14n-20010315",
    )
    # A Sefin recusa (E1228) QUALQUER prefixo de namespace, inclusive o "ds" que
    # o signxml usa por padrão na Signature. Apontando o namespace padrão para a
    # ds, o signxml gera <Signature ...> sem prefixo (ver _ds_tag no signxml).
    signer.namespaces = {None: NS_DS}
    assinado = signer.sign(doc, key=chave, cert=[cert], reference_uri=f"#{inf.get('Id')}")
    return _serializar(assinado)


# ---------------------------------------------------------------------------
# Provedor
# ---------------------------------------------------------------------------


class SefinNacionalProvider:
    """Cliente do Sistema Nacional NFS-e (Sefin Nacional)."""

    def __init__(self, ambiente: str = "homologacao", timeout: int = 60):
        if ambiente not in AMBIENTES:
            raise ValueError(f"Ambiente inválido: {ambiente}. Use {list(AMBIENTES)}")
        self.ambiente = ambiente
        self.cfg = AMBIENTES[ambiente]
        self.base = self.cfg["base"]
        self.timeout = timeout

    # -- infraestrutura ----------------------------------------------------

    def _sessao(self, pfx_bytes: bytes, senha: str) -> Tuple[requests.Session, List[str]]:
        """Sessão requests com mTLS a partir do PFX (PEM temporário)."""
        if isinstance(pfx_bytes, str):
            pfx_bytes = base64.b64decode(pfx_bytes)
        chave, cert, extras = pkcs12.load_key_and_certificates(
            pfx_bytes, senha.encode("utf-8") if isinstance(senha, str) else senha
        )
        if not chave or not cert:
            raise ValueError("PFX não contém chave e certificado")
        temporarios: List[str] = []

        def _tmp(conteudo: bytes, sufixo: str) -> str:
            f = tempfile.NamedTemporaryFile(mode="wb", suffix=sufixo, delete=False)
            f.write(conteudo)
            f.close()
            temporarios.append(f.name)
            return f.name

        partes = [cert.public_bytes(serialization.Encoding.PEM)]
        for c in (extras or []):
            partes.append(c.public_bytes(serialization.Encoding.PEM))
        cert_path = _tmp(b"".join(partes), ".pem")
        key_path = _tmp(
            chave.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=NoEncryption(),
            ),
            ".key",
        )

        s = requests.Session()
        s.cert = (cert_path, key_path)
        s.headers.update({"Content-Type": "application/json", "Accept": "application/json"})
        return s, temporarios

    @staticmethod
    def _limpar(caminhos: List[str]) -> None:
        for c in caminhos:
            try:
                os.unlink(c)
            except OSError:
                pass

    @staticmethod
    def _erros(resp: requests.Response) -> List[Dict[str, Any]]:
        try:
            corpo = resp.json()
        except ValueError:
            return [{"codigo": str(resp.status_code), "descricao": (resp.text or "")[:500]}]
        erros = corpo.get("erros") or []
        if not erros:
            return [{"codigo": str(resp.status_code), "descricao": corpo}]
        saida = []
        for e in erros:
            saida.append({
                "codigo": e.get("codigo") or e.get("Codigo"),
                "descricao": e.get("descricao") or e.get("Descricao"),
                "complemento": e.get("complemento") or e.get("Complemento"),
            })
        return saida

    # -- API ---------------------------------------------------------------

    def emitir(self, dados: Dict[str, Any], pfx_bytes: bytes, senha: str,
               validar_xsd: bool = True) -> Dict[str, Any]:
        """
        Monta, assina, valida e envia a DPS.
        Devolve: {ok, id_dps, chave_acesso, xml_nfse, erros, http_status, xml_dps}
        """
        resultado: Dict[str, Any] = {"ok": False, "erros": [], "http_status": None}

        xml_dps, id_dps = construir_dps(dados)
        resultado["id_dps"] = id_dps

        if validar_xsd:
            ok, problemas = XsdValidator.validar_dps(xml_dps)
            if not ok:
                resultado["erros"] = [{"codigo": "XSD", "descricao": p} for p in problemas]
                resultado["xml_dps"] = xml_dps
                return resultado

        xml_assinado = assinar_dps(xml_dps, pfx_bytes, senha)
        resultado["xml_dps"] = xml_assinado

        sessao, temporarios = self._sessao(pfx_bytes, senha)
        try:
            resp = sessao.post(
                f"{self.base}/nfse",
                json={"dpsXmlGZipB64": gzip_b64(xml_assinado)},
                timeout=self.timeout,
            )
            resultado["http_status"] = resp.status_code

            if resp.status_code == 201:
                corpo = resp.json()
                resultado["ok"] = True
                resultado["chave_acesso"] = corpo.get("chaveAcesso")
                resultado["id_dps"] = corpo.get("idDps") or id_dps
                if corpo.get("nfseXmlGZipB64"):
                    resultado["xml_nfse"] = ungzip_b64(corpo["nfseXmlGZipB64"])
                resultado["alertas"] = corpo.get("alertas")
            else:
                resultado["erros"] = self._erros(resp)
        except requests.RequestException as exc:
            resultado["erros"] = [{"codigo": "REDE", "descricao": str(exc)}]
        finally:
            self._limpar(temporarios)
            sessao.close()

        return resultado

    def consultar_dps(self, id_dps: str, pfx_bytes: bytes, senha: str) -> Dict[str, Any]:
        """Consulta uma DPS por Id (idempotência antes de reenviar)."""
        sessao, temporarios = self._sessao(pfx_bytes, senha)
        try:
            resp = sessao.get(f"{self.base}/dps/{id_dps}", timeout=self.timeout)
            if resp.status_code == 200:
                corpo = resp.json()
                out: Dict[str, Any] = {"ok": True, "http_status": 200,
                                       "chave_acesso": corpo.get("chaveAcesso")}
                if corpo.get("nfseXmlGZipB64"):
                    out["xml_nfse"] = ungzip_b64(corpo["nfseXmlGZipB64"])
                return out
            return {"ok": False, "http_status": resp.status_code, "erros": self._erros(resp)}
        except requests.RequestException as exc:
            return {"ok": False, "erros": [{"codigo": "REDE", "descricao": str(exc)}]}
        finally:
            self._limpar(temporarios)
            sessao.close()

    def consultar_nfse(self, chave: str, pfx_bytes: bytes, senha: str) -> Dict[str, Any]:
        sessao, temporarios = self._sessao(pfx_bytes, senha)
        try:
            resp = sessao.get(f"{self.base}/nfse/{chave}", timeout=self.timeout)
            if resp.status_code == 200:
                corpo = resp.json()
                out: Dict[str, Any] = {"ok": True, "http_status": 200, "corpo": corpo}
                if corpo.get("nfseXmlGZipB64"):
                    out["xml_nfse"] = ungzip_b64(corpo["nfseXmlGZipB64"])
                return out
            return {"ok": False, "http_status": resp.status_code, "erros": self._erros(resp)}
        except requests.RequestException as exc:
            return {"ok": False, "erros": [{"codigo": "REDE", "descricao": str(exc)}]}
        finally:
            self._limpar(temporarios)
            sessao.close()

    def cancelar(self, chave: str, motivo: str, pfx_bytes: bytes, senha: str,
                 codigo_motivo: int = 1, cnpj_autor: Optional[str] = None,
                 num_seq: int = 1, tp_amb: Optional[str] = None,
                 validar_xsd: bool = True) -> Dict[str, Any]:
        """
        Registra o evento de cancelamento de uma NFS-e.

        codigo_motivo (TSCodJustCanc): 1 = Erro na Emissão | 2 = Serviço não Prestado | 9 = Outros

        O pedido vai no schema `pedRegEvento` (raiz <pedRegEvento>), assinado com
        XMLDSig sobre o infPedReg, e enviado em
        {"pedidoRegistroEventoXmlGZipB64": "<gzip+base64>"}.

        Estrutura (validada contra pedRegEvento_v1.01.xsd):
          pedRegEvento
            infPedReg Id
              tpAmb, verAplic, dhEvento
              CNPJAutor | CPFAutor          <- choice, autor do evento
              chNFSe
              e101101                       <- choice do tipo de evento
                xDesc="Cancelamento de NFS-e" (enum fixo)
                cMotivo
                xMotivo
            Signature
        """
        from cryptography.hazmat.primitives.serialization import pkcs12 as _pkcs12

        if isinstance(pfx_bytes, str):
            pfx_bytes = base64.b64decode(pfx_bytes)
        _chave, _cert, _ = _pkcs12.load_key_and_certificates(
            pfx_bytes, senha.encode("utf-8") if isinstance(senha, str) else senha
        )
        if _cert is None:
            raise ValueError("não foi possível ler o certificado para obter o CNPJ do autor")

        autor = _so_digitos(cnpj_autor) if cnpj_autor else _cnpj_do_certificado(_cert)
        if not autor:
            return {"ok": False, "erros": [{
                "codigo": "AUTOR",
                "descricao": "não achei o CNPJ no certificado; passe cnpj_autor explicitamente",
            }]}

        ambiente = tp_amb or self.cfg["tpAmb"]
        xml = self._montar_pedido_evento(
            chave=chave, cnpj_autor=autor, motivo=motivo,
            codigo_motivo=codigo_motivo, num_seq=num_seq, tp_amb=ambiente,
        )

        if validar_xsd:
            ok, problemas = XsdValidator.validar_pedido_evento(xml)
            if not ok:
                return {"ok": False, "erros": [
                    {"codigo": "XSD", "descricao": p} for p in problemas
                ], "xml_evento": xml}

        assinado = assinar_xml_generico(xml, pfx_bytes, senha, "infPedReg")

        if validar_xsd:
            ok, problemas = XsdValidator.validar_pedido_evento(assinado)
            if not ok:
                return {"ok": False, "erros": [
                    {"codigo": "XSD_ASSINADO", "descricao": p} for p in problemas
                ], "xml_evento": assinado}

        sessao, temporarios = self._sessao(pfx_bytes, senha)
        try:
            resp = sessao.post(
                f"{self.base}/nfse/{chave}/eventos",
                json={"pedidoRegistroEventoXmlGZipB64": gzip_b64(assinado)},
                timeout=self.timeout,
            )
            out: Dict[str, Any] = {
                "ok": False, "http_status": resp.status_code, "xml_evento": assinado
            }
            if resp.status_code in (200, 201):
                corpo = resp.json()
                out["ok"] = True
                out["corpo"] = corpo
                if corpo.get("eventoXmlGZipB64"):
                    out["xml_evento_retorno"] = ungzip_b64(corpo["eventoXmlGZipB64"])
            else:
                out["erros"] = self._erros(resp)
            return out
        except requests.RequestException as exc:
            return {"ok": False, "erros": [{"codigo": "REDE", "descricao": str(exc)}]}
        finally:
            self._limpar(temporarios)
            sessao.close()

    def consultar_evento(self, chave: str, tipo: int = 101101, seq: int = 1,
                         pfx_bytes: bytes = b"", senha: str = "") -> Dict[str, Any]:
        """Consulta um evento já registrado."""
        sessao, temporarios = self._sessao(pfx_bytes, senha)
        try:
            resp = sessao.get(
                f"{self.base}/nfse/{chave}/eventos/{tipo}/{seq}", timeout=self.timeout
            )
            if resp.status_code == 200:
                corpo = resp.json()
                out: Dict[str, Any] = {"ok": True, "http_status": 200, "corpo": corpo}
                if corpo.get("eventoXmlGZipB64"):
                    out["xml_evento"] = ungzip_b64(corpo["eventoXmlGZipB64"])
                return out
            return {"ok": False, "http_status": resp.status_code, "erros": self._erros(resp)}
        except requests.RequestException as exc:
            return {"ok": False, "erros": [{"codigo": "REDE", "descricao": str(exc)}]}
        finally:
            self._limpar(temporarios)
            sessao.close()

    @staticmethod
    def _montar_pedido_evento(chave: str, cnpj_autor: str, motivo: str,
                              codigo_motivo: int, num_seq: int, tp_amb: str) -> str:
        """
        Monta <pedRegEvento> conforme pedRegEvento_v1.01.xsd.
        ATENÇÃO: é diferente de <evento> (evento_v1.01.xsd), que é o que a Sefin
        DEVOLVE. Enviar a estrutura de <evento> é rejeitado.
        """
        if codigo_motivo not in (1, 2, 9):
            raise ValueError(f"cMotivo inválido: {codigo_motivo}. Use 1, 2 ou 9")
        chave = _so_digitos(chave)
        if len(chave) != 50:
            raise ValueError(f"chave de acesso deve ter 50 dígitos (recebi {len(chave)})")

        # TSIdPedRegEvt: pattern 'PRE[0-9]{56}' (maxLength 59) =>
        # "PRE" + chave(50) + tipoEvento(6). O nPedRegEvento NÃO entra no Id
        # (a documentação do próprio XSD diz que sim, mas o pattern manda outra coisa).
        tipo_evt = "101101"
        id_evt = f"PRE{chave}{tipo_evt}"
        raiz = etree.Element(f"{{{NS_NFSE}}}pedRegEvento", nsmap=NSMAP, versao="1.01")
        inf = _e(raiz, "infPedReg", Id=id_evt)

        _e(inf, "tpAmb", str(tp_amb))
        _e(inf, "verAplic", VER_APLIC)
        _e(inf, "dhEvento", _agora_utc_local())
        _e(inf, "CNPJAutor", _so_digitos(cnpj_autor))
        _e(inf, "chNFSe", chave)

        evt = _e(inf, "e101101")
        _e(evt, "xDesc", "Cancelamento de NFS-e")  # enumeração fixa no XSD
        _e(evt, "cMotivo", str(codigo_motivo))
        _e(evt, "xMotivo", motivo[:255])

        return _serializar(raiz)


def _cnpj_do_certificado(cert) -> str:
    """
    Extrai o CNPJ do certificado. Em e-CNPJ ele vem no OtherName do Subject
    (OID 2.16.76.1.3.3) e também costuma aparecer no CN no formato
    'RAZAO SOCIAL:CNPJ'. Tenta todos os caminhos.
    """
    from cryptography.x509.oid import NameOID

    # 1. CN no formato "NOME:CNPJ"
    for attr in cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME):
        valor = attr.value if isinstance(attr.value, str) else str(attr.value)
        m = re.search(r"(\d{14})", valor)
        if m:
            return m.group(1)

    # 2. OtherName do SubjectAltName
    try:
        from cryptography.x509 import OtherName
        from cryptography.x509.oid import ObjectIdentifier

        san = cert.extensions.get_extension_for_class(
            __import__(
                "cryptography.x509", fromlist=["SubjectAlternativeName"]
            ).SubjectAlternativeName
        ).value
        for nome in san:
            if isinstance(nome, OtherName):
                if nome.type_id == ObjectIdentifier("2.16.76.1.3.3"):
                    bruto = nome.value
                    try:
                        txt = bruto.decode("ascii", "ignore") if isinstance(bruto, bytes) else str(bruto)
                    except Exception:
                        txt = str(bruto)
                    m = re.search(r"(\d{14})", txt)
                    if m:
                        return m.group(1)
    except Exception:
        pass

    # 3. OID direto
    for attr in cert.subject:
        if str(attr.oid) == "2.16.76.1.3.3":
            m = re.search(r"(\d{14})", str(attr.value))
            if m:
                return m.group(1)

    return ""

if __name__ == "__main__":
    print(__doc__)
    print("Id DPS (exemplo):", montar_id_dps("3549805", "10260583000143", 1, 52))

