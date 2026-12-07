"""
DANFE - Bloco da Reforma Tributaria (NT 2026.010).

Desenha no PDF o que a biblioteca brazilfiscalreport nao faz: o bloco
"Total do IBS/CBS/IS" e os campos por item introduzidos pela NT 2026.010.

Por que existe: a versao mais recente do brazilfiscalreport (1.5.0) nao tem
uma unica referencia a IBS, CBS, cClassTrib ou pAliqEfet. Por isso o
danfe_service precisa apagar as tags <IBSCBS> antes de chamar a biblioteca,
e o papel nunca mostra a reforma. Este modulo le o XML original (com as tags)
e gera a representacao complementar.

NT 2026.010:
  - Bloco "Total do IBS/CBS/IS" imediatamente apos "Total do ICMS/IPI"
  - 8 campos de total: vCBS, vIBSUF, vIBSMun, vIS, vIBSMono, vCBSMono,
    vIBSMonoReten, vCBSMonoReten
  - Por item: cClassTrib, vBC, pIBSUF/vIBSUF, pIBSMun/vIBSMun, pCBS/vCBS,
    vBCIS/pIS/vIS
  - Aliquota efetiva (pAliqEfet) quando houver reducao de base (gRedBC)
  - CRT no quadro do emitente (C21)
"""
import os
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional
from xml.etree import ElementTree as ET

NS = 'http://www.portalfiscal.inf.br/nfe'


def _dec(valor: Any, casas: int = 2) -> Decimal:
    """Converte para Decimal sem estourar em None/texto vazio."""
    if valor is None or valor == '':
        return Decimal('0.00')
    try:
        return Decimal(str(valor)).quantize(Decimal(1).scaleb(-casas))
    except (InvalidOperation, ValueError):
        return Decimal('0.00')


def _txt(no, caminho: str) -> Optional[str]:
    """Texto de um filho, respeitando o namespace da NF-e."""
    if no is None:
        return None
    caminho_ns = '/'.join(f'{{{NS}}}{p}' for p in caminho.split('/'))
    alvo = no.find(caminho_ns)
    if alvo is None or alvo.text is None:
        return None
    return alvo.text.strip()


def _fmt(v: Decimal) -> str:
    """Formata no padrao brasileiro: 1.234,56"""
    inteiro, _, decimal = f'{v:.2f}'.partition('.')
    negativo = inteiro.startswith('-')
    if negativo:
        inteiro = inteiro[1:]
    grupos = []
    while len(inteiro) > 3:
        grupos.insert(0, inteiro[-3:])
        inteiro = inteiro[:-3]
    grupos.insert(0, inteiro)
    montado = '.'.join(grupos) + ',' + decimal
    return ('-' if negativo else '') + montado


def _fmt_pct(v: Decimal) -> str:
    return f'{v:.2f}'.replace('.', ',') + '%'


def extrair_dados_rtc(xml_content: Any) -> Dict[str, Any]:
    """
    Le o XML da NF-e e devolve tudo que a NT 2026.010 manda imprimir.

    Nunca levanta excecao: se uma secao faltar, o campo sai vazio e o
    chamador decide nao desenhar. Documento fiscal nao pode quebrar por
    tag ausente.
    """
    resultado: Dict[str, Any] = {
        'tem_rtc': False,
        'crt': None,
        'totais': {},
        'itens': [],
    }
    if xml_content is None:
        return resultado

    bruto = xml_content.encode('utf-8') if isinstance(xml_content, str) else xml_content
    try:
        raiz = ET.fromstring(bruto)
    except ET.ParseError:
        return resultado

    inf = raiz.find(f'.//{{{NS}}}infNFe')
    if inf is None:
        return resultado

    # --- CRT do emitente (C21) ---
    crt = _txt(inf, 'emit/CRT')
    if crt:
        resultado['crt'] = crt
        resultado['tem_rtc'] = True

    # --- Totais: IBSCBSTot ---
    tot = inf.find(f'{{{NS}}}total')

    # Formato da NT 2026.010 / NT 2025.002-RTC usa IBSCBSTot com gIBS/gCBS.
    ibs_tot = tot.find(f'{{{NS}}}IBSCBSTot') if tot is not None else None
    totais: Dict[str, Decimal] = {}
    if ibs_tot is not None:
        totais['vBCIBSCBS'] = _dec(_txt(ibs_tot, 'vBCIBSCBS'))
        totais['vIBSUF'] = _dec(_txt(ibs_tot, 'gIBS/gIBSUF/vIBSUF'))
        totais['vIBSMun'] = _dec(_txt(ibs_tot, 'gIBS/gIBSMun/vIBSMun'))
        totais['vIBS'] = _dec(_txt(ibs_tot, 'gIBS/vIBS'))
        totais['vCBS'] = _dec(_txt(ibs_tot, 'gCBS/vCBS'))

        # Monofasico / retencao (opcionais - so existem se a operacao tiver)
        for campo, caminho in (
            ('vIS', 'vIS'),
            ('vIBSMono', 'vIBSMono'),
            ('vCBSMono', 'vCBSMono'),
            ('vIBSMonoReten', 'vIBSMonoReten'),
            ('vCBSMonoReten', 'vCBSMonoReten'),
        ):
            bruto_campo = _txt(ibs_tot, caminho)
            if bruto_campo is not None:
                totais[campo] = _dec(bruto_campo)

        resultado['tem_rtc'] = True

    resultado['totais'] = totais

    # --- Itens: grupo IBSCBS dentro de <imposto> ---
    for det in inf.findall(f'{{{NS}}}det'):
        n_item = det.get('nItem')
        prod = det.find(f'{{{NS}}}prod')
        descricao = _txt(prod, 'xProd') or ''

        ibs_cbs = det.find(f'.//{{{NS}}}IBSCBS')
        if ibs_cbs is None:
            resultado['itens'].append({
                'nItem': n_item,
                'descricao': descricao,
                'tem_ibs_cbs': False,
            })
            continue

        # Aliquota efetiva tem precedencia quando o grupo de reducao existe.
        tem_reducao = ibs_cbs.find(f'.//{{{NS}}}gRedBC') is not None or \
                      ibs_cbs.find(f'.//{{{NS}}}gRed') is not None

        item = {
            'nItem': n_item,
            'descricao': descricao,
            'tem_ibs_cbs': True,
            'cClassTrib': _txt(ibs_cbs, 'cClassTrib'),
            'CST': _txt(ibs_cbs, 'CST'),
            'vBC': _dec(_txt(ibs_cbs, 'gIBSCBS/vBC')),
            'pIBSUF': _dec(_txt(ibs_cbs, 'gIBSCBS/gIBSUF/pIBSUF'), 4),
            'vIBSUF': _dec(_txt(ibs_cbs, 'gIBSCBS/gIBSUF/vIBSUF')),
            'pIBSMun': _dec(_txt(ibs_cbs, 'gIBSCBS/gIBSMun/pIBSMun'), 4),
            'vIBSMun': _dec(_txt(ibs_cbs, 'gIBSCBS/gIBSMun/vIBSMun')),
            'pCBS': _dec(_txt(ibs_cbs, 'gIBSCBS/gCBS/pCBS'), 4),
            'vCBS': _dec(_txt(ibs_cbs, 'gIBSCBS/gCBS/vCBS')),
            'vBCIS': _dec(_txt(ibs_cbs, 'gIBSCBS/gIS/vBCIS')),
            'pIS': _dec(_txt(ibs_cbs, 'gIBSCBS/gIS/pIS'), 4),
            'vIS': _dec(_txt(ibs_cbs, 'gIBSCBS/gIS/vIS')),
            'tem_reducao': tem_reducao,
        }

        # pAliqEfet tem precedencia sobre a aliquota nominal (regra 4.3 da NT)
        for chave, caminho in (
            ('pAliqEfetIBSUF', 'gIBSCBS/gIBSUF/gRed/pAliqEfet'),
            ('pAliqEfetIBSMun', 'gIBSCBS/gIBSMun/gRed/pAliqEfet'),
            ('pAliqEfetCBS', 'gIBSCBS/gCBS/gRed/pAliqEfet'),
        ):
            v = _txt(ibs_cbs, caminho)
            if v:
                item[chave] = _dec(v, 4)

        resultado['itens'].append(item)
        resultado['tem_rtc'] = True

    return resultado


def linhas_totais(dados: Dict[str, Any]) -> List[tuple]:
    """
    Campos do bloco "Total do IBS/CBS/IS", na ordem da NT 2026.010.

    Devolve pares (rotulo, valor_formatado). Campo sem valor no XML NAO
    entra: a NT proibe imprimir informacao inexistente (item 4.4).
    """
    t = dados.get('totais') or {}
    ordem = [
        ('cbs', 'Valor da CBS', 'vCBS'),
        ('ibsuf', 'Valor do IBS UF', 'vIBSUF'),
        ('ibsmun', 'Valor do IBS Município', 'vIBSMun'),
        ('is', 'Valor do Imposto Seletivo', 'vIS'),
        ('ibsmono', 'Valor do IBS Monofásico', 'vIBSMono'),
        ('cbsmono', 'Valor da CBS Monofásica', 'vCBSMono'),
        ('ibsmonoreten', 'Valor do IBS Monofásico por Retenção', 'vIBSMonoReten'),
        ('cbsmonoreten', 'Valor da CBS Monofásica por Retenção', 'vCBSMonoReten'),
    ]
    saida = []
    for chave, rotulo, campo in ordem:
        if campo in t:
            saida.append((rotulo, _fmt(t[campo])))
    return saida


def linhas_item(item: Dict[str, Any]) -> List[tuple]:
    """
    Campos do item conforme 4.3 da NT, ja com a regra de aliquota efetiva.

    Devolve pares (rotulo, valor). Campo ausente fica de fora.
    """
    if not item.get('tem_ibs_cbs'):
        return []

    def pct(nominal, efetiva):
        if efetiva is not None:
            return _fmt_pct(efetiva) + ' (efetiva)'
        return _fmt_pct(nominal)

    linhas = []
    if item.get('cClassTrib'):
        linhas.append(('cClassTrib', item['cClassTrib']))
    if item.get('vBC'):
        linhas.append(('BC IBS/CBS', _fmt(item['vBC'])))
    if item.get('pIBSUF') or item.get('pAliqEfetIBSUF'):
        linhas.append(('IBS UF', pct(item.get('pIBSUF'), item.get('pAliqEfetIBSUF'))))
    if item.get('vIBSUF'):
        linhas.append(('Vlr IBS UF', _fmt(item['vIBSUF'])))
    if item.get('pIBSMun') or item.get('pAliqEfetIBSMun'):
        linhas.append(('IBS Mun', pct(item.get('pIBSMun'), item.get('pAliqEfetIBSMun'))))
    if item.get('vIBSMun'):
        linhas.append(('Vlr IBS Mun', _fmt(item['vIBSMun'])))
    if item.get('pCBS') or item.get('pAliqEfetCBS'):
        linhas.append(('CBS', pct(item.get('pCBS'), item.get('pAliqEfetCBS'))))
    if item.get('vCBS'):
        linhas.append(('Vlr CBS', _fmt(item['vCBS'])))
    if item.get('vBCIS'):
        linhas.append(('BC IS', _fmt(item['vBCIS'])))
    if item.get('pIS'):
        linhas.append(('Alíq IS', _fmt_pct(item['pIS'])))
    if item.get('vIS'):
        linhas.append(('Vlr IS', _fmt(item['vIS'])))
    return linhas


def resumo_conferencia(dados: Dict[str, Any]) -> Dict[str, Any]:
    """
    Compara o totalizador com a soma dos itens.

    Serve para o log de emissao: divergencia entre IBSCBSTot e a soma de
    <IBSCBS> dos itens costuma indicar calculo errado, e a SEFAZ aceita
    mesmo assim (regra UB12-10 ainda nao valida em producao).
    """
    t = dados.get('totais') or {}
    soma = {'vIBSUF': Decimal('0.00'), 'vIBSMun': Decimal('0.00'), 'vCBS': Decimal('0.00'),
            'vIS': Decimal('0.00')}
    for item in dados.get('itens') or []:
        if not item.get('tem_ibs_cbs'):
            continue
        for chave in soma:
            soma[chave] += item.get(chave) or Decimal('0.00')

    divergencias = {}
    for chave, valor_soma in soma.items():
        if chave in t and abs(t[chave] - valor_soma) > Decimal('0.01'):
            divergencias[chave] = {
                'totalizador': str(t[chave]),
                'soma_itens': str(valor_soma),
            }
    return divergencias




# ---------------------------------------------------------------------------
# Desenho da pagina complementar (ReportLab)
# ---------------------------------------------------------------------------

# Colunas da tabela por item, na ordem da NT 2026.010 (4.3).
# (chave, titulo, largura_mm, alinhamento)
COLUNAS = [
    ('nItem', 'Item', 9, 'center'),
    ('cClassTrib', 'cClassTrib', 19, 'center'),
    ('vBC', 'BC IBS/CBS', 22, 'right'),
    ('pIBSUF', 'Alíq IBS UF', 18, 'right'),
    ('vIBSUF', 'Vlr IBS UF', 19, 'right'),
    ('pIBSMun', 'Alíq IBS Mun', 18, 'right'),
    ('vIBSMun', 'Vlr IBS Mun', 19, 'right'),
    ('pCBS', 'Alíq CBS', 17, 'right'),
    ('vCBS', 'Vlr CBS', 19, 'right'),
    ('vIS', 'Vlr IS', 15, 'right'),
]


def _valor_celula(item: Dict[str, Any], chave: str) -> str:
    """Formata uma celula da tabela, aplicando a aliquota efetiva."""
    if chave == 'nItem':
        return str(item.get('nItem') or '')
    if chave == 'cClassTrib':
        return item.get('cClassTrib') or '—'

    if chave in ('pIBSUF', 'pIBSMun', 'pCBS'):
        efetiva = item.get('pAliqEfet' + chave[1:])
        if efetiva is not None:
            return _fmt_pct(efetiva) + '*'
        nominal = item.get(chave)
        return _fmt_pct(nominal) if nominal else '—'

    valor = item.get(chave)
    if valor is None or valor == 0:
        return '—'
    return _fmt(valor)


def desenhar_complemento(
    xml_content,
    pdf_original: str,
    pdf_saida: str,
    nfe_id: Any = '',
) -> bool:
    """
    Gera um PDF com o bloco da Reforma Tributaria, para anexar ao DANFE.

    A NT 2026.010 manda esse bloco dentro da area de totais do DANFE. Enquanto
    o DANFE principal e gerado pela brazilfiscalreport (que nao suporta os
    campos), a representacao completa sai em folha complementar. E transicao,
    nao conformidade plena.

    Devolve True se o arquivo foi escrito.
    """
    dados = extrair_dados_rtc(xml_content)
    if not dados.get('tem_rtc'):
        return False

    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (KeepTogether, Paragraph,
                                        SimpleDocTemplate, Spacer, Table,
                                        TableStyle)
    except ImportError:
        return False

    totais = linhas_totais(dados)
    itens = [i for i in (dados.get('itens') or []) if i.get('tem_ibs_cbs')]
    if not totais and not itens:
        return False

    estilo = getSampleStyleSheet()
    st_titulo = ParagraphStyle('t', parent=estilo['Normal'], fontName='Helvetica-Bold',
                               fontSize=11, leading=14, spaceAfter=2)
    st_sub = ParagraphStyle('s', parent=estilo['Normal'], fontName='Helvetica',
                            fontSize=7.5, leading=9, textColor=colors.HexColor('#555555'))
    st_sec = ParagraphStyle('sec', parent=estilo['Normal'], fontName='Helvetica-Bold',
                            fontSize=9, leading=12, spaceBefore=6, spaceAfter=3)
    st_cel = ParagraphStyle('c', parent=estilo['Normal'], fontName='Helvetica', fontSize=6.5, leading=8)
    st_cel_dir = ParagraphStyle('cd', parent=st_cel, alignment=2)

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont('Helvetica', 6)
        canvas.setFillGray(0.45)
        canvas.drawString(12 * mm, 8 * mm,
                          'Folha complementar ao DANFE — IBS, CBS e IS (LC 214/2025 / NT 2026.010). '
                          'Informação ausente no XML não é impressa.  * alíquota efetiva.')
        canvas.drawRightString(A4[0] - 12 * mm, 8 * mm, f'Página {doc.page}')
        canvas.restoreState()

    doc = SimpleDocTemplate(
        pdf_saida, pagesize=A4,
        leftMargin=12 * mm, rightMargin=12 * mm,
        topMargin=12 * mm, bottomMargin=14 * mm,
        title='DANFE - Reforma Tributária', author='EmiteMax',
    )
    fluxo = [
        Paragraph('REFORMA TRIBUTÁRIA — IBS / CBS / IS', st_titulo),
        Paragraph(f'NF-e {nfe_id} — folha complementar ao DANFE. Valores conforme NT 2026.010.', st_sub),
    ]

    # --- Emitente ---
    if dados.get('crt'):
        fluxo.append(Paragraph('EMITENTE', st_sec))
        regime = {'1': 'Simples Nacional', '2': 'Simples Nacional — excesso',
                  '3': 'Regime Normal (Lucro Presumido/Real)'}.get(dados['crt'], '')
        t = Table([[Paragraph(f'<b>CRT</b> {dados["crt"]}', st_cel),
                    Paragraph(regime, st_cel)]],
                  colWidths=[60 * mm, 126 * mm])
        t.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#999999')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ]))
        fluxo.append(t)

    # --- Totais ---
    if totais:
        fluxo.append(Paragraph('TOTAL DO IBS / CBS / IS', st_sec))
        dados_tot = []
        for rotulo, valor in totais:
            dados_tot.append([Paragraph(rotulo, st_cel), Paragraph('R$ ' + valor, st_cel_dir)])
        t = Table(dados_tot, colWidths=[126 * mm, 60 * mm])
        t.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#999999')),
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F7F7F7')),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        fluxo.append(t)

    # --- Itens ---
    if itens:
        fluxo.append(Paragraph(f'DETALHAMENTO POR ITEM ({len(itens)})', st_sec))
        cab = [Paragraph(f'<b>{titulo}</b>', st_cel) for _, titulo, _, _ in COLUNAS]
        linhas = [cab]
        for item in itens:
            linhas.append([Paragraph(_valor_celula(item, chave),
                                     st_cel_dir if alin == 'right' else st_cel)
                           for chave, _, _, alin in COLUNAS])
        larguras = [l * mm for _, _, l, _ in COLUNAS]
        t = Table(linhas, colWidths=larguras, repeatRows=1)
        t.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#BBBBBB')),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E8E8E8')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
            ('TOPPADDING', (0, 0), (-1, -1), 1.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
        ]))
        fluxo.append(t)

    doc.build(fluxo, onFirstPage=rodape, onLaterPages=rodape)
    return os.path.exists(pdf_saida) and os.path.getsize(pdf_saida) > 0


def mesclar_pdfs(origem: str, complemento: str, destino: str) -> bool:
    """
    Junta o DANFE original e a folha complementar num PDF so.

    Devolve False se nenhuma biblioteca de merge estiver disponivel; nesse
    caso o chamador mantem o PDF original e deixa o complemento separado.
    """
    try:
        from pypdf import PdfWriter
    except ImportError:
        try:
            from PyPDF2 import PdfWriter  # type: ignore
        except ImportError:
            return False

    try:
        escritor = PdfWriter()
        for caminho in (origem, complemento):
            if caminho and os.path.exists(caminho):
                escritor.append(caminho)
        with open(destino, 'wb') as f:
            escritor.write(f)
        return os.path.exists(destino) and os.path.getsize(destino) > 0
    except Exception:
        return False
