import unittest
import struct
from types import SimpleNamespace
from unittest.mock import patch

from sael.core.pdf_ocr import parse_words, recognize


class PdfOcrTest(unittest.TestCase):
    def test_recognition_is_pinned_and_review_only(self):
        png = b'\x89PNG\r\n\x1a\n' + b'\0' * 8 + struct.pack('>II', 100, 100)
        tsv = b'level\tleft\ttop\twidth\theight\tconf\ttext\n5\t10\t20\t30\t10\t80\tFIFO\n'
        with patch('sael.core.pdf_ocr.shutil.which', return_value='tesseract'), \
             patch('sael.core.pdf_ocr.render_page', return_value=png), \
             patch('sael.core.pdf_ocr.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout=tsv)):
            result = recognize(b'original', 2, 'jpn+eng')
        self.assertEqual(result['reviewState'], 'needs_review')
        self.assertEqual(result['page'], 2)
        self.assertEqual(result['words'][0]['text'], 'FIFO')
        self.assertEqual(len(result['sourceHash']), 64)

    def test_word_boxes_and_confidence(self):
        tsv = ('level\tleft\ttop\twidth\theight\tconf\ttext\n'
               '5\t10\t20\t30\t10\t87.5\tFIFO\n'
               '5\t90\t20\t30\t10\t99\tbad\n'
               '5\t0\t0\t1\t1\tNaN\tbad\n')
        self.assertEqual(parse_words(tsv, 100, 100),
                         [dict(text='FIFO', confidence=87.5, bbox=[.1, .2, .4, .3])])

    def test_missing_local_engine_does_not_send_data(self):
        with patch('sael.core.pdf_ocr.shutil.which', return_value=None):
            with self.assertRaises(RuntimeError):
                recognize(b'pdf', 1)

    def test_language_is_not_a_path_or_option(self):
        with self.assertRaises(ValueError):
            recognize(b'pdf', 1, '../eng')
