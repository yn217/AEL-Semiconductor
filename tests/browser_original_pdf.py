"""Open a pinned original PDF in the browser's native viewer."""
from io import BytesIO
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader, PdfWriter
from browser_compare_scroll import local_server
import document_source
import model_loader
import sael

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / 'evidence/browser/original-pdf'
    output.mkdir(parents=True, exist_ok=True)
    content = b'BT /F1 12 Tf 10 100 Td (Requirement) Tj ET'
    pdf = (b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n'
           b'2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n'
           b'3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Resources<</Font<</F1 4 0 R>>>>'
           b'/Contents 5 0 R>>endobj\n4 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n'
           b'5 0 obj<</Length ' + str(len(content)).encode() + b'>>stream\n' + content +
           b'\nendstream endobj\ntrailer<</Root 1 0 R>>\nstartxref\n0\n%%EOF\n')
    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root / 'specs').mkdir(); (root / 'rtl').mkdir()
        (root / 'specs/base.md').write_text('# Base\n', encoding='utf8')
        shutil.copy(ROOT / 'examples/sync_fifo/rtl/sync_fifo.sv', root / 'rtl/top.sv')
        writer = PdfWriter()
        writer.add_page(PdfReader(BytesIO(pdf)).pages[0])
        writer.add_page(PdfReader(BytesIO(pdf)).pages[0])
        with (root / 'specs/source.pdf').open('wb') as stream:
            writer.write(stream)
        reply, code = sael.execute(sael.parse(['init', '--root', str(root), '--spec', 'specs/base.md',
            '--rtl', 'rtl/top.sv', '--top', 'sync_fifo', '--no-requirements']))
        assert code == 0, reply
        model = model_loader.load(root)
        report, _ = document_source.plan(model, 'specs/source.pdf', 'specs/source.md')
        document_source.publish(model, 'specs/source.pdf', 'specs/source.md', report['planDigest'])
        model = model_loader.load(root)
        with local_server(root) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                for light in (False, True):
                    page = browser.new_page(viewport={'width': 1600, 'height': 1000})
                    page.goto(url)
                    if light:
                        menu = page.locator('details:has(#theme)')
                        menu.locator('summary').click(); page.locator('#theme').click()
                        if menu.evaluate('el => el.open'): menu.locator('summary').click()
                    page.evaluate("""async ({snapshot,id,line})=>{
                      const {showOriginalPdf}=await import('/components/original-pdf.mjs')
                      showOriginalPdf(snapshot,id,1,'specs/source.pdf',2,line)
                    }""", dict(snapshot=model.snapshot_id, id=report['artifact']['id'],
                                line=report['artifact']['documentSource']['locations'][0]['firstLine']))
                    panel = page.get_by_role('dialog', name='原PDF')
                    expect(panel).to_be_visible()
                    image = panel.get_by_role('img')
                    expect(image).to_be_visible(timeout=30000)
                    assert image.evaluate('img => img.naturalWidth > 0 && img.naturalHeight > 0')
                    expect(panel.get_by_text('原文位置を照合済み')).to_be_visible(timeout=30000)
                    assert panel.locator('div[style*="rgba"]').count() >= 1
                    panel.get_by_role('button', name='次へ').click()
                    expect(panel.locator('strong')).to_contain_text('p.2 / 2')
                    expect(image).to_be_visible(timeout=30000)
                    assert panel.get_by_role('button', name='次へ').is_disabled()
                    panel.get_by_role('button', name='前へ').click()
                    expect(panel.get_by_text('原文位置を照合済み')).to_be_visible()
                    panel.get_by_role('button', name='次へ').click()
                    expect(image).to_be_visible(timeout=30000)
                    panel.get_by_role('button', name='拡大').click()
                    expect(panel.get_by_text('150%')).to_be_visible()
                    panel.get_by_role('button', name='回転').click()
                    assert 'rotate(90deg)' in image.get_attribute('style')
                    response = page.request.get(f"{url}/api/document-original/{model.snapshot_id}/{report['artifact']['id']}")
                    assert response.ok and response.headers['content-type'] == 'application/pdf'
                    raster = page.request.get(f"{url}/api/document-page/{model.snapshot_id}/{report['artifact']['id']}/1")
                    assert raster.ok and raster.headers['content-type'] == 'image/png'
                    assert page.request.get(f"{url}/api/document-page/{model.snapshot_id}/{report['artifact']['id']}/3").status == 404
                    page.screenshot(path=str(output / ('light.png' if light else 'dark.png')))
                    panel.get_by_role('button', name='閉じる').click()
                    expect(panel).to_have_count(0)
                    page.close()
            finally:
                browser.close()


if __name__ == '__main__':
    main()
