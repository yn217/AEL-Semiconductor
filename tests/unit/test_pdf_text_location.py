from io import BytesIO
import unittest

from pypdf import PdfReader, PdfWriter
from sael.core.pdf_page_preview import locate_page_text


def pdf_bytes(repeated=False, rotation=0):
    content = b'BT /F1 12 Tf 10 100 Td (Requirement) Tj ET'
    if repeated:
        content += b'\nBT /F1 12 Tf 10 70 Td (Requirement) Tj ET'
    raw = (b'%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n'
           b'2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n'
           b'3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Resources<</Font<</F1 4 0 R>>>>'
           b'/Contents 5 0 R>>endobj\n4 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n'
           b'5 0 obj<</Length ' + str(len(content)).encode() + b'>>stream\n' + content +
           b'\nendstream endobj\ntrailer<</Root 1 0 R>>\nstartxref\n0\n%%EOF\n')
    writer = PdfWriter()
    page = writer.add_page(PdfReader(BytesIO(raw), strict=False).pages[0])
    if rotation:
        page.rotate(rotation)
    out = BytesIO(); writer.write(out)
    return out.getvalue()


class PdfTextLocationTests(unittest.TestCase):
    def test_unique_ambiguous_missing_and_rotated(self):
        normal = locate_page_text(pdf_bytes(), 1, 'Requirement')
        rotated = locate_page_text(pdf_bytes(rotation=90), 1, 'Requirement')
        self.assertEqual((normal['status'], rotated['status']), ('matched', 'matched'))
        self.assertNotEqual(normal['boxes'], rotated['boxes'])
        self.assertEqual(len(rotated['boxes']), 1)
        for result in (normal, rotated):
            self.assertTrue(all(0 <= v <= 1 for box in result['boxes'] for v in box))
        self.assertEqual(locate_page_text(pdf_bytes(repeated=True), 1, 'Requirement')['status'], 'ambiguous')
        self.assertEqual(locate_page_text(pdf_bytes(), 1, 'Missing')['status'], 'not_found')
