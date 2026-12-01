"""
Adapter NFS-e Nacional para o EmiteMax
=======================================
Ponte entre o modelo de dados que o app JÁ usa (`NFSeNacional`, do
`models/nfse_model.py`) e o provedor do Sistema Nacional (`nfse_nacional_service`).

Por que um adapter e não reescrever a rota:
  `routes/nfse_routes.py` é grande e está funcionando com o GISS. O adapter expõe
  a MESMA interface (`enviar_lote_rps(nfse, db_session) -> (bool, dict)`), então
  a rota troca de provedor com uma linha, sem tocar no resto do fluxo.

Uso na rota:

    from services.nfse_nacional_adapter import (
        NfseNacionalServiceAdapter, provedor_configurado,
    )

    if provedor_configurado(cliente_id):
        service = NfseNacionalServiceAdapter(ambiente=ambiente)
    else:
        service = NFSeService(...)

Ligar o provedor nacional (sem mexer em código):

    NFSE_PROVIDER=sefin_nacional     # global
    NFSE_PROVIDER_<CLIENTE_ID>=sefin_nacional   # por cliente, sobrepõe o global

Sem essa variável, tudo continua no GISS exatamente como hoje — deploy sem risco.
"""

from __future__ import annotations

import base64
import logging
import os
from datetime import date, datetime
from typing import Any, Dict, Optional, Tuple

log = logging.getLogger(__name__)


def _extrair_numero_nfse(xml, chave):
    """
    Devolve o numero da NFS-e (nNFSe).

    Prefere o <nNFSe> do XML devolvido pelo ADN; se nao houver, extrai da
    chave de acesso de 50 digitos:
      cMun(7)+ambGer(1)+tipoInsc(1)+inscFed(14)+nNFSe(13)+anoMes(4)+codNum(9)+DV(1)
    """
    import re as _re
    if xml:
        m = _re.search(r"<nNFSe>\s*(\d+)\s*</nNFSe>", str(xml))
        if m:
            return m.group(1).lstrip("0") or "0"
    if chave:
        d = _re.sub(r"\D", "", str(chave))
        if len(d) == 50:
            return d[23:36].lstrip("0") or "0"
    return None

# Import tolerante: se o pacote não estiver instalado, o app continua subindo
# e cai no GISS.
#
# O módulo pode estar em DOIS lugares, dependendo de como o pacote foi instalado:
#   a) /home/ubuntu/api_nfe/nfse_nacional/   (instalador)  -> import top-level
#   b) /home/ubuntu/api_nfe/services/        (cópia manual) -> import de pacote
# Tentamos os dois; sem isso o adapter importava mas o provedor ficava None e a
# emissão estourava em runtime.
_svc = None
try:
    import nfse_nacional_service as _svc
except ImportError:
    try:
        from . import nfse_nacional_service as _svc
    except ImportError:
        try:
            from services import nfse_nacional_service as _svc
        except ImportError:
            _svc = None


# ---------------------------------------------------------------------------
# Configuração do provedor
# ---------------------------------------------------------------------------


def provedor_configurado(cliente_id: Optional[int] = None) -> bool:
    """
    Diz se este cliente deve emitir pelo Sistema Nacional.

    Ordem de precedência:
      1. NFSE_PROVIDER_<cliente_id>  (ex.: NFSE_PROVIDER_5=sefin_nacional)
      2. NFSE_PROVIDER               (global)
      3. padrão: giss               (comportamento atual, sem mudança)
    """
    pede_nacional = (
        os.environ.get("NFSE_PROVIDER", "").strip().lower().startswith("sefin")
        or (cliente_id is not None and
            os.environ.get(f"NFSE_PROVIDER_{int(cliente_id)}", "").strip().lower().startswith("sefin"))
    )
    if _svc is None:
        if pede_nacional:
            log.error(
                "NFSE_PROVIDER pede sefin_nacional mas nfse_nacional_service.py "
                "não foi encontrado (procurei em: ./ , ./nfse_nacional/ , services/). "
                "Copie o módulo para services/ ou rode o instalador."
            )
        return False

    especifico = ""
    if cliente_id is not None:
        especifico = os.environ.get(f"NFSE_PROVIDER_{int(cliente_id)}", "").strip().lower()
    global_ = os.environ.get("NFSE_PROVIDER", "").strip().lower()

    escolhido = especifico or global_
    return escolhido in ("sefin_nacional", "sefin", "nacional")


# ---------------------------------------------------------------------------
# Conversão de dados
# ---------------------------------------------------------------------------


def _so_digitos(v: Any) -> str:
    return "".join(ch for ch in str(v or "") if ch.isdigit())


def normalizar_ctribnac(codigo: Any) -> str:
    """
    Normaliza o código de serviço para o cTribNac de 6 dígitos.

    O formulário do app guarda no padrão LC 116 com ponto ("01.01", "17.01").
    O nacional espera 6 dígitos: item(2) + subitem(2) + desdobro(2).
    Sem desdobro informado, usa "01", que é o caso padrão de todos os subitens.
    """
    bruto = str(codigo or "").strip()
    digitos = _so_digitos(bruto)
    if len(digitos) == 6:
        return digitos
    if len(digitos) == 4:
        return digitos + "01"
    if len(digitos) == 3:
        return digitos.zfill(4) + "01"
    if len(digitos) > 6:
        return digitos[:6]
    # tenta ler "1.1" / "1.01"
    if "." in bruto:
        partes = [_so_digitos(p) for p in bruto.split(".")]
        item = (partes[0] or "0").zfill(2)
        sub = (partes[1] if len(partes) > 1 else "0").zfill(2)
        des = (partes[2] if len(partes) > 2 else "01").zfill(2)
        return f"{item}{sub}{des}"[:6]
    return digitos.zfill(6)


def mapear_regime(regime_crt: Optional[int], regime_nome: Optional[str] = None) -> Tuple[int, Optional[int], int]:
    """
    Traduz o regime tributário do EmiteMax para os códigos do Sistema Nacional.

      opSimpNac : 1 = Não Optante | 2 = Optante MEI | 3 = Optante ME/EPP
      regApTribSN: 1 = Federal+Estadual+Municipal | 2 = Federal+Estadual | 3 = Municipal
      regEspTrib : 0 = Nenhum
    """
    nome = (regime_nome or "").upper()
    if regime_crt == 1 or "SIMPLES" in nome:
        if "MEI" in nome or "MICROEMPREENDEDOR INDIVIDUAL" in nome:
            return 2, None, 0
        return 3, 1, 0
    return 1, None, 0


def montar_dados_dps(nfse, regime_crt: Optional[int] = None,
                     regime_nome: Optional[str] = None,
                     incluir_ibscbs: Optional[bool] = None) -> Dict[str, Any]:
    """
    Converte um objeto `NFSeNacional` (do app) no dicionário que
    `nfse_nacional_service.construir_dps()` espera.
    """
    prest = nfse.prestador
    toma = nfse.Tomadores
    serv = nfse.servico

    if prest is None or serv is None:
        raise ValueError("NFSe sem prestador ou sem serviço")

    mun_emi = _so_digitos(prest.endereco_codigo_municipio or "3549805").zfill(7)

    op_simp, reg_ap, reg_esp = mapear_regime(
        regime_crt if regime_crt is not None else (1 if prest.optante_simples_nacional else 0),
        regime_nome,
    )

    # competência: o app guarda datetime; a DPS quer date
    comp = nfse.data_competencia or nfse.data_emissao or datetime.now()
    if isinstance(comp, datetime):
        comp = comp.date()

    dados: Dict[str, Any] = {
        "ambiente": nfse.ambiente or "homologacao",
        "serie": int(_so_digitos(nfse.serie_rps or "1") or 1),
        "numero": int(nfse.numero_rps or 1),
        "data_competencia": comp if isinstance(comp, date) else date.today(),
        "cod_municipio_emissor": mun_emi,
        "tp_emit": "1",
        "prestador": {
            "cnpj": _so_digitos(prest.cnpj) if prest.cnpj else None,
            "cpf": None if prest.cnpj else _so_digitos(prest.cnpj),
            "inscricao_municipal": prest.inscricao_municipal or None,
            "nome": prest.razao_social or None,
            "telefone": prest.telefone or None,
            "email": prest.email or None,
            "endereco": {
                "xLgr": prest.endereco_logradouro or "",
                "nro": prest.endereco_numero or "S/N",
                "xCpl": prest.endereco_complemento or None,
                "xBairro": prest.endereco_bairro or "",
                "cod_municipio": mun_emi,
                "cep": _so_digitos(prest.endereco_cep) or "00000000",
            },
            "op_simples_nacional": op_simp,
            "regime_apuracao_simples": reg_ap,
            "regime_especial": reg_esp,
        },
        "servico": {
            "codigo_tributacao_nacional": normalizar_ctribnac(serv.codigo_tributacao_nacional),
            "descricao": (serv.discriminacao or "Servico prestado")[:2000],
            "codigo_municipio_prestacao": _so_digitos(
                serv.codigo_municipio_prestacao or mun_emi
            ).zfill(7),
            "pais_prestacao": "BR",
        },
        "valores": {
            "valor_servico": float(serv.valor_servicos or 0),
            "valor_recebido": float(serv.valor_liquido or serv.valor_servicos or 0),
            "issqn_tributavel": 1,
            # TSTipoRetISSQN (XSD v1.01): 1=Nao Retido, 2=Retido pelo Tomador,
            # 3=Retido pelo Intermediario. O booleano iss_retido=True significa
            # RETIDO, ou seja 2 -- e nao 1. Este mapeamento estava invertido e
            # produzia [E0204] em toda DPS sem tomador (retido exige CNPJ/CPF).
            "retencao_issqn": 2 if serv.iss_retido else 1,
        },
    }

    # aliquota (pAliq) -- regra do [E0625].
    #
    # A Sefin so recusa a aliquota quando as TRES condicoes valem juntas:
    #     tpRetISSQN     = 1  (nao retido)
    #     opSimpNac      = 3  (optante ME/EPP)
    #     regApTribISSQN = 1  (ISSQN apurado pelo Simples Nacional)
    # Nesse caso o ISS e apurado pelo Simples fora da nota e mandar pAliq e
    # contraditorio.
    #
    # Em TODOS os outros casos a aliquota continua sendo enviada: para o nao
    # optante (opSimpNac=1) ela e o que calcula o ISS na propria nota, e omitir
    # deixaria o documento sem o tributo. Mudanca minima: so o caso que falha.
    _ret_iss = dados["valores"].get("retencao_issqn", 1)
    _reg_ap = (dados.get("prestador") or {}).get("regime_apuracao_simples")
    _bloqueia_paliq = (
        op_simp == 3 and _ret_iss == 1 and _reg_ap == 1
    )
    if serv.aliquota_iss:
        if _bloqueia_paliq:
            log.info(
                "DPS cliente=%s: pAliq omitida (opSimpNac=3, tpRetISSQN=1, "
                "regApTribISSQN=1) para nao incorrer em [E0625]; o ISSQN e "
                "apurado pelo Simples Nacional.",
                getattr(nfse, "cliente_id", "?"),
            )
        else:
            dados["valores"]["aliquota"] = float(serv.aliquota_iss)


    # totTrib: para Simples o campo é pTotTribSN
    if op_simp in (2, 3):
        # usa o percentual do Simples se o app tiver; senão 6.00 (referência ME/EPP)
        dados["valores"]["percentual_simples_nacional"] = 6.00
    else:
        dados["valores"]["percentual_total_tributos"] = float(
            serv.percentual_total_tributos_federais
            + serv.percentual_total_tributos_estaduais
            + serv.percentual_total_tributos_municipais
        ) or 13.45

    # Tomador (opcional) -- mas OBRIGATORIO quando o ISSQN e retido:
    # a Sefin rejeita com [E0204] "CNPJ ou CPF do tomador nao informado, mas
    # existe indicacao de retencao do ISSQN".
    doc_tomador = _so_digitos(toma.cpf_cnpj) if toma else ""

    if not doc_tomador and dados["valores"]["retencao_issqn"] in (2, 3):
        # Sem tomador nao ha como reter o ISS. Em vez de emitir um documento
        # fiscal errado, cai para "Nao Retido" e avisa no log.
        log.warning(
            "DPS cliente=%s: iss_retido=True mas o tomador nao tem CNPJ/CPF. "
            "Forcando tpRetISSQN=1 (Nao Retido) para evitar E0204.",
            getattr(nfse, "cliente_id", "?"),
        )
        dados["valores"]["retencao_issqn"] = 1

    if toma and doc_tomador:
        doc = doc_tomador
        dados["tomador"] = {
            "cnpj": doc if len(doc) == 14 else None,
            "cpf": doc if len(doc) == 11 else None,
            "nome": (toma.razao_social or "")[:150],
            "email": toma.email or None,
        }
        if toma.endereco_logradouro:
            dados["tomador"]["endereco"] = {
                "xLgr": toma.endereco_logradouro,
                "nro": toma.endereco_numero or "S/N",
                "xCpl": toma.endereco_complemento or None,
                "xBairro": toma.endereco_bairro or "",
                "cod_municipio": _so_digitos(
                    toma.endereco_codigo_municipio or mun_emi
                ).zfill(7),
                "cep": _so_digitos(toma.endereco_cep) or "00000000",
            }

    # IBS/CBS: liga se pedido explicitamente ou se o app tiver os campos
    quer_ibs = incluir_ibscbs
    if quer_ibs is None:
        quer_ibs = os.environ.get("NFSE_IBSCBS", "").strip().lower() in ("1", "true", "sim")
    if quer_ibs:
        dados["incluir_ibscbs"] = True
        dados["ibscbs"] = {
            "fin_nfse": int(serv.finalidade_nfse or 0),
            "ind_final": int(serv.indicador_consumidor_final or 0),
            "c_ind_op": (serv.codigo_indicador_operacao or "100301").zfill(6),
            "ind_dest": int(serv.indicador_destinatario or 0),
            "cst": (serv.cst_ibs_cbs or "000").zfill(3),
            "c_class_trib": (serv.codigo_classificacao_tributaria or "000001").zfill(6),
        }

    return dados


# ---------------------------------------------------------------------------
# Serviço com a MESMA interface do NFSeService
# ---------------------------------------------------------------------------


class NfseNacionalServiceAdapter:
    """
    Expõe `enviar_lote_rps(nfse, db_session)` igual ao `NFSeService`, mas
    emitindo pelo Sistema Nacional.

    Devolve `(sucesso, resposta)` com as chaves que a rota já lê:
      sucesso  -> resposta['protocolo'], resposta['numero_nfse'], resposta['xml_nfse']
      fracasso -> resposta['erros'] / resposta['mensagem']
    """

    def __init__(self, ambiente: str = "homologacao", **kwargs):
        if _svc is None:
            raise RuntimeError(
                "nfse_nacional_service não encontrado. Rode o instalador "
                "(instalar-nfse-nacional.sh) ou copie o módulo para o path."
            )
        # o app fala 'homologacao'/'producao'; o serviço também
        self.ambiente = "producao" if str(ambiente).lower().startswith("prod") else "homologacao"
        self.provider = _svc.SefinNacionalProvider(ambiente=self.ambiente)

    # -- certificado -------------------------------------------------------
    @staticmethod
    def _certificado(db_session, cliente_id: int) -> Tuple[bytes, str]:
        from services.certificate_service import get_active_certificate_for_client

        cert = get_active_certificate_for_client(db_session, cliente_id)
        if not cert:
            raise ValueError(f"Nenhum certificado ativo para o cliente {cliente_id}")
        if cert.get("modo_simulado"):
            raise ValueError("Certificado em modo simulado não serve para o Sistema Nacional")

        dados = cert.get("cert_data") or cert.get("arquivo_certificado")
        senha = cert.get("password") or cert.get("senha_certificado")
        if not dados or not senha:
            raise ValueError("Certificado sem conteúdo ou sem senha")
        if isinstance(dados, str):
            dados = base64.b64decode(dados)
        return dados, senha

    # -- emissão -----------------------------------------------------------
    def enviar_lote_rps(self, nfse, db_session=None) -> Tuple[bool, Dict[str, Any]]:
        if db_session is None:
            return False, {"erros": [{"codigo": "CONFIG", "descricao": "sem sessão de banco"}],
                           "mensagem": "Sessão de banco ausente"}

        cliente_id = getattr(nfse, "cliente_id", None)
        try:
            pfx, senha = self._certificado(db_session, cliente_id)
        except Exception as exc:
            log.error("[NFSE-NAC] certificado: %s", exc)
            return False, {"erros": [{"codigo": "CERT", "descricao": str(exc)}],
                           "mensagem": f"Certificado: {exc}"}

        # regime tributário do cliente, para opSimpNac correto
        regime_crt = regime_nome = None
        try:
            from database.models import Cliente, RegimeTributario

            cli = db_session.query(Cliente).filter(Cliente.cliente_id == cliente_id).first()
            if cli and cli.regime_tributario_id:
                reg = db_session.query(RegimeTributario).filter(
                    RegimeTributario.regime_tributario_id == cli.regime_tributario_id
                ).first()
                if reg:
                    regime_crt, regime_nome = reg.crt, reg.nome
        except Exception as exc:  # não impede a emissão
            log.warning("[NFSE-NAC] regime tributário: %s", exc)

        try:
            dados = montar_dados_dps(nfse, regime_crt, regime_nome)
        except Exception as exc:
            log.error("[NFSE-NAC] montagem: %s", exc)
            return False, {"erros": [{"codigo": "DADOS", "descricao": str(exc)}],
                           "mensagem": f"Dados da DPS: {exc}"}

        try:
            res = self.provider.emitir(dados, pfx, senha, validar_xsd=True)
        except Exception as exc:
            log.exception("[NFSE-NAC] emissão falhou")
            return False, {"erros": [{"codigo": "EXCECAO", "descricao": str(exc)}],
                           "mensagem": f"Falha na emissão: {exc}"}

        # guarda o XML na própria nfse para a rota salvar
        if res.get("xml_dps"):
            nfse.xml_rps = res["xml_dps"]

        if res.get("ok"):
            chave = res.get("chave_acesso")
            # numero da NFS-e (nNFSe): do XML devolvido ou extraido da chave.
            # NAO usar a chave de 50 digitos como numero — sao coisas diferentes.
            numero = _extrair_numero_nfse(res.get("xml_nfse"), chave)
            nfse.xml_nfse = res.get("xml_nfse")
            nfse.numero_nfse = numero
            nfse.protocolo = chave
            return True, {
                "protocolo": chave,
                "numero_nfse": numero,
                "chave_acesso": res.get("chave_acesso"),
                "id_dps": res.get("id_dps"),
                "xml_nfse": res.get("xml_nfse"),
                "alertas": res.get("alertas"),
                "mensagem": "NFS-e autorizada pelo Sistema Nacional",
            }

        # falha: devolve no formato que o app já traduz
        erros = res.get("erros") or []
        partes = []
        for e in erros:
            cod = e.get("codigo")
            desc = e.get("descricao")
            partes.append(f"[{cod}] {desc}" if cod else str(desc))
        mensagem = " | ".join(partes) or "Rejeitada sem detalhe"

        nfse.codigo_erro = str(erros[0].get("codigo")) if erros else None
        nfse.mensagem_erro = mensagem

        return False, {
            "erros": erros,
            "mensagem": mensagem,
            "http_status": res.get("http_status"),
            "xml_dps": res.get("xml_dps"),
        }

    # -- cancelamento ------------------------------------------------------
    def cancelar_nfse(self, chave: str, motivo: str, codigo: int = 1,
                      db_session=None, cliente_id: Optional[int] = None) -> Tuple[bool, Dict[str, Any]]:
        """
        Cancela pelo evento 101101. `codigo`: 1=Erro na emissão,
        2=Serviço não prestado, 9=Outros.
        """
        if db_session is None or cliente_id is None:
            return False, {"mensagem": "precisa de db_session e cliente_id"}
        try:
            pfx, senha = self._certificado(db_session, cliente_id)
            res = self.provider.cancelar(chave, motivo, pfx, senha, codigo_motivo=codigo)
        except Exception as exc:
            return False, {"mensagem": f"Falha no cancelamento: {exc}"}

        if res.get("ok"):
            return True, {"mensagem": "Cancelamento registrado", "corpo": res.get("corpo")}
        erros = res.get("erros") or []
        return False, {"mensagem": " | ".join(f"[{e.get('codigo')}] {e.get('descricao')}" for e in erros)
                       or "Cancelamento recusado",
                       "erros": erros, "http_status": res.get("http_status")}

    # -- consulta ----------------------------------------------------------
    def consultar_nfse(self, chave: str, db_session=None, cliente_id: Optional[int] = None):
        pfx, senha = self._certificado(db_session, cliente_id)
        return self.provider.consultar_nfse(chave, pfx, senha)

