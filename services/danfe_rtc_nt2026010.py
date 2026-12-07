#!/usr/bin/env python3
"""Renderização RTC e atualização reversível do EmiteMax."""
import argparse
from decimal import Decimal
import fcntl
import hashlib
import io
from importlib.metadata import version
import os
from pathlib import Path
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

from brazilfiscalreport.danfe import Danfe
from brazilfiscalreport.danfe.danfe import (
    DanfeBasicField, DanfeBlock, DEFAULT_FIELD_HEIGHT, BaseFieldInfo,
)
from fpdf import FontFace
from fpdf.enums import VAlign

NS = 'http://www.portalfiscal.inf.br/nfe'
UNIT = 'api-nfe-principal.service'
BASE = Path('/home/ubuntu/api_nfe')
SOURCE_HASH = 'f9425c2d8d8d0c2ccc3a4ac909f2aa677702d3d1bde71c1522f2661da741f506'


def value(node, path):
    if node is None:
        return None
    return node.findtext('/'.join(f'{{{NS}}}{p}' for p in path.split('/')))


def group(node, path):
    return node.find('/'.join(f'{{{NS}}}{p}' for p in path.split('/')))


def number(raw, percentage=False):
    if raw is None or not raw.strip():
        return ''
    amount = Decimal(raw)
    if percentage:
        digits = format(amount, 'f').partition('.')[2].rstrip('0')
        return f'{amount:.{max(2, len(digits))}f}'.replace('.', ',') + '%'
    return f'{amount:,.2f}'.translate(str.maketrans(',.', '.,'))


def field_lines(fields, percentage=False):
    return '\n'.join(
        f'{label} {number(raw, percentage)}'
        for label, raw in fields if raw is not None and raw.strip()
    )


def totals(info):
    node = group(info, 'total')
    if node is None:
        return []
    paths = (
        ('VALOR DA CBS', 'IBSCBSTot/gCBS/vCBS'),
        ('VALOR DO IBS UF', 'IBSCBSTot/gIBS/gIBSUF/vIBSUF'),
        ('VALOR DO IBS MUNICÍPIO', 'IBSCBSTot/gIBS/gIBSMun/vIBSMun'),
        ('VALOR DO IMPOSTO SELETIVO', 'ISTot/vIS'),
        ('VALOR DO IBS MONOFÁSICO', 'IBSCBSTot/gMono/vIBSMono'),
        ('VALOR DA CBS MONOFÁSICA', 'IBSCBSTot/gMono/vCBSMono'),
        ('VALOR DO IBS MONOFÁSICO POR RETENÇÃO', 'IBSCBSTot/gMono/vIBSMonoReten'),
        ('VALOR DA CBS MONOFÁSICA POR RETENÇÃO', 'IBSCBSTot/gMono/vCBSMonoReten'),
    )
    return [(label, number(raw)) for label, path in paths
            if (raw := value(node, path)) is not None and raw.strip()]


def fiscal_item(det):
    tax = group(det, 'imposto')
    icms = group(tax, 'ICMS') if tax is not None else None
    icms = next(iter(icms), None) if icms is not None else None
    ibs = group(tax, 'IBSCBS') if tax is not None else None
    selective = group(tax, 'IS') if tax is not None else None
    bases = [('ICMS', value(icms, 'vBC')), ('IBS/CBS', value(ibs, 'gIBSCBS/vBC')),
             ('IS', value(selective, 'vBCIS')), ('IPI', value(tax, 'IPI/IPITrib/vBC'))]
    rates = [('ICMS', value(icms, 'pICMS'))]
    amounts = [('ICMS', value(icms, 'vICMS'))]
    for label, name, suffix in (
        ('IBS UF', 'gIBSUF', 'IBSUF'), ('IBS Mun.', 'gIBSMun', 'IBSMun'),
        ('CBS', 'gCBS', 'CBS'),
    ):
        path = f'gIBSCBS/{name}'
        rate_path = f'{path}/p{suffix}'
        if ibs is not None and group(ibs, f'{path}/gRed') is not None:
            rate_path = f'{path}/gRed/pAliqEfet'
        rates.append((label, value(ibs, rate_path)))
        amounts.append((label, value(ibs, f'{path}/v{suffix}')))
    rates.extend([('IS', value(selective, 'pIS')), ('IPI', value(tax, 'IPI/IPITrib/pIPI'))])
    amounts.extend([('IS', value(selective, 'vIS')), ('IPI', value(tax, 'IPI/IPITrib/vIPI'))])
    return value(ibs, 'cClassTrib'), field_lines(bases), field_lines(rates, True), field_lines(amounts)


def source_data(xml):
    info = ET.fromstring(xml).find(f'.//{{{NS}}}infNFe')
    if info is None or value(info, 'ide/mod') != '55':
        return None
    items = info.findall(f'{{{NS}}}det')
    has_rtc = (
        totals(info) or any(group(item, 'imposto/IBSCBS') is not None
                            or group(item, 'imposto/IS') is not None for item in items)
    )
    if not has_rtc:
        return None
    keys = [item.get('nItem') for item in items]
    if not all(keys) or len(set(keys)) != len(keys):
        raise ValueError('nItem ausente ou duplicado')
    return dict(zip(keys, map(fiscal_item, items))), totals(info)


class DanfeRTC(Danfe):
    def __init__(self, xml, data, config=None):
        self.rtc_items, self.rtc_totals = data
        super().__init__(xml, config=config)

    def _get_products_info(self):
        products = super()._get_products_info()
        keys = [det.get('nItem') for det in self.det]
        if len(set(keys)) != len(keys) or set(keys) != set(self.rtc_items):
            raise ValueError('Itens do XML de impressão divergem do original')
        self.rtc_by_product = {id(p): self.rtc_items[key] for p, key in zip(products, keys)}
        return products

    def _fields(self, fields, title=None, columns=3):
        rows = [fields[i:i + columns] for i in range(0, len(fields), columns)]
        box = DanfeBlock(pdf=self, description=title,
                         rows_heights=(DEFAULT_FIELD_HEIGHT,) * len(rows))
        box.add_fields([
            [BaseFieldInfo(w=0, description=label, content=content) for label, content in row]
            for row in rows
        ])
        box.render()

    def _draw_header(self):
        super()._draw_header()
        self._fields([('CÓDIGO DO REGIME TRIBUTÁRIO', self.crt),
                      ('TIPO DE REGIME DE APURAÇÃO DO IBS E DA CBS', '')])

    def _draw_taxes(self):
        super()._draw_taxes()
        if self.rtc_totals:
            self._fields(self.rtc_totals, 'TOTAL DO IBS / CBS / IS')

    def _draw_products(self, height_product_table, products, additional_data=''):
        DanfeBlock(pdf=self, description='DADOS DOS PRODUTOS / SERVIÇOS').render()
        x, start_y = self.get_x(), self.get_y()
        self.set_font(self.default_font, '', 6)
        title = FontFace(emphasis='BOLD', size_pt=5)
        with self.table(col_widths=(45, 15, 17, 20, 19, 28, 27, 29),
                        line_height=3, width=self.edw, align='R') as table:
            head = table.row()
            for label in ('DESCRIÇÃO DO PRODUTO / SERVIÇO', 'CST / CFOP', 'QTD / UN',
                          'VLR UNIT', 'VLR TOTAL', 'BASES DE CÁLCULO', 'ALÍQUOTAS',
                          'VALORES DOS TRIBUTOS'):
                head.cell(text=label, style=title, v_align=VAlign.T)
            for product in products:
                classification, bases, rates, amounts = self.rtc_by_product[id(product)]
                description = '\n'.join(filter(None, (
                    f'{product.code} | {product.description}',
                    ' '.join(filter(None, (f'NCM {product.ncm_sh}' if product.ncm_sh else '',
                                           f'cClassTrib {classification}' if classification else ''))),
                )))
                codes = '\n'.join(filter(None, (
                    f'{"CSOSN" if self.crt == "1" else "CST"} {product.cst}' if product.cst else '',
                    f'CFOP {product.cfop}' if product.cfop else '',
                )))
                row = table.row()
                for index, content in enumerate((
                    description, codes, f'{product.qty}\n{product.unid}',
                    product.unit_price, product.total_price, bases, rates, amounts,
                )):
                    row.cell(text=content, align='R' if index in (2, 3, 4) else 'L',
                             v_align=VAlign.T)
        self.x = x
        remaining = max(0, height_product_table - (self.get_y() - start_y))
        y = self.get_y()
        info = (None, None)
        if additional_data:
            box = DanfeBasicField(pdf=self, description='CONTINUAÇÃO DAS INFORMAÇÕES COMPLEMENTARES',
                                  content=additional_data, h=remaining, w=self.edw, x=x, y=y)
            box.render()
            info = box.get_content_lines(), box.get_max_content_lines()
        else:
            self.rect(x=x, y=y, w=self.edw, h=remaining)
        self.set_xy(x, y + remaining)
        return list(table._compute_rows_info()), *info


def render_rtc(xml, original, config=None):
    data = source_data(original)
    if data is None:
        return None
    if version('BrazilFiscalReport') != '0.6.5':
        raise RuntimeError('Versão do BrazilFiscalReport divergente')
    return bytes(DanfeRTC(xml, data, config=config).output())


def render_with_fallback(factory, xml, original, logger, config=None):
    try:
        output = render_rtc(xml, original, config)
        if output is not None:
            return output, True
    except Exception:
        logger.exception('DANFE RTC integrado indisponível. Usando gerador anterior.')
    return bytes(factory(xml=xml, config=config).output(dest='S')), False


def patched_service(source):
    line = "xml_bytes = xml_str.encode('utf-8') if isinstance(xml_str, str) else xml_str"
    replacements = {
        line: line + """

                _rtc_integrado = False
                def _render_danfe(config=None):
                    nonlocal _rtc_integrado
                    try:
                        from services.danfe_rtc_nt2026010 import render_with_fallback
                    except Exception:
                        logger.exception('Módulo RTC integrado indisponível')
                        return bytes(BFRDanfe(xml=xml_bytes, config=config).output(dest="S"))
                    pdf, _rtc_integrado = render_with_fallback(
                        BFRDanfe, xml_bytes, _xml_original_rtc, logger, config
                    )
                    return pdf""",
        'bytes(BFRDanfe(xml=xml_bytes, config=config).output(dest="S"))': '_render_danfe(config)',
        'bytes(BFRDanfe(xml=xml_bytes).output(dest="S"))': '_render_danfe()',
        "if '<IBSCBS>' in _xml_original_rtc or '<IBSCBSTot>' in _xml_original_rtc:":
        "if not _rtc_integrado and ('<IBSCBS>' in _xml_original_rtc or '<IBSCBSTot>' in _xml_original_rtc):",
    }
    for old in replacements:
        if source.count(old) != 1:
            raise RuntimeError(f'Ponto de integração divergente: {old}')
    for old in reversed(replacements):
        source = source.replace(old, replacements[old], 1)
    compile(source, 'danfe_service.py', 'exec')
    return source.encode()


def check_candidate(xml_path):
    from pypdf import PdfReader
    xml = xml_path.read_bytes()
    doc = ET.fromstring(xml).find(f'.//{{{NS}}}infNFe')
    items = doc.findall(f'{{{NS}}}det')
    if value(doc, 'ide/nNF') != '146' or len(items) != 98:
        raise RuntimeError('Informe o XML da NF-e 146 com 98 itens.')
    pdf = render_rtc(xml, xml)
    reader = PdfReader(io.BytesIO(pdf))
    extracted = '\n'.join(page.extract_text() or '' for page in reader.pages)
    if ('TOTAL DO IBS / CBS / IS' not in extracted or extracted.count('cClassTrib') != 98
            or extracted.count('CBS 0,90%') != 98):
        raise RuntimeError('A conferência de totais ou dos 98 itens falhou.')
    return pdf


def atomic_write(path, content, mode, owner=None):
    fd, filename = tempfile.mkstemp(dir=path.parent)
    temp = Path(filename)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
            os.fchmod(stream.fileno(), mode)
            if owner:
                os.fchown(stream.fileno(), *owner)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def restart():
    subprocess.run(['systemctl', 'restart', UNIT], check=True, timeout=60)
    time.sleep(4)
    subprocess.run(['systemctl', 'is-active', '--quiet', UNIT], check=True, timeout=15)


def deploy(command, xml, backup):
    original = BASE / 'services/danfe_service.py'
    module = BASE / 'services/danfe_rtc_nt2026010.py'
    if command == 'rollback':
        if not backup:
            raise RuntimeError('Informe a pasta exibida na aplicação usando --backup.')
        previous = (backup / original.name).read_bytes()
        if hashlib.sha256(previous).hexdigest() != SOURCE_HASH:
            raise RuntimeError('O backup não corresponde à versão original esperada.')
        if original.read_bytes() != patched_service(previous.decode()):
            raise RuntimeError('O serviço mudou desde a aplicação. A reversão automática foi interrompida.')
        stat = original.stat()
        atomic_write(original, previous, stat.st_mode & 0o777, (stat.st_uid, stat.st_gid))
        restart()
        if module.exists() and module.read_bytes() == Path(__file__).read_bytes():
            module.unlink()
        print('Versão anterior restaurada e serviço ativo.')
        return
    if xml is None:
        raise RuntimeError('Informe --xml com a NF-e 146.')
    previous = original.read_bytes()
    if hashlib.sha256(previous).hexdigest() != SOURCE_HASH or module.exists():
        raise RuntimeError('Versão em produção diferente da esperada ou atualização já instalada.')
    candidate = patched_service(previous.decode())
    check_candidate(xml)
    if command == 'check':
        print('Código e prévia passaram. Nenhuma alteração aplicada.')
        return
    if os.geteuid() != 0:
        raise RuntimeError('Execute apply com sudo e o Python do venv do EmiteMax.')
    subprocess.run(['systemctl', 'is-active', '--quiet', UNIT], check=True, timeout=15)
    backup = Path(tempfile.mkdtemp(prefix='emitemax-danfe-', dir='/var/backups'))
    atomic_write(backup / original.name, previous, 0o600)
    print(f'Backup: {backup}', flush=True)
    stat = original.stat()
    owner = (stat.st_uid, stat.st_gid)
    mode = stat.st_mode & 0o777
    atomic_write(module, Path(__file__).read_bytes(), mode, owner)
    try:
        atomic_write(original, candidate, mode, owner)
        restart()
    except BaseException:
        atomic_write(original, previous, mode, owner)
        module.unlink(missing_ok=True)
        restart()
        raise
    print('Serviço ativo. Confira o PDF pela geração do EmiteMax.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('preview', 'check', 'apply', 'rollback'))
    parser.add_argument('--xml', type=Path)
    parser.add_argument('--pdf', type=Path)
    parser.add_argument('--backup', type=Path)
    args = parser.parse_args()
    if args.command == 'preview':
        if not args.xml or not args.pdf:
            parser.error('preview requer --xml e --pdf')
        pdf = check_candidate(args.xml)
        with args.pdf.open('xb') as stream:
            stream.write(pdf)
        print(args.pdf)
    elif args.command == 'check':
        deploy(args.command, args.xml, args.backup)
    else:
        if os.geteuid() != 0:
            parser.error('Use sudo e o Python do venv do EmiteMax.')
        with open('/run/lock/emitemax-danfe-rtc.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            deploy(args.command, args.xml, args.backup)


if __name__ == '__main__':
    main()
