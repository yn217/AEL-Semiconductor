"""docs/69 RTL viewer acceptance (issue #455). Unimplemented items fail on purpose; nothing is skipped."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from source_index import Changed, Source, version  # noqa: E402

JP = '// 日本語コメント😀\r\n'
BOM = b'\xef\xbb\xbf'


def build(path, text, bom=False):
    path.write_bytes((BOM if bom else b'') + text.encode('utf8'))
    return Source(path, version(path.stat()))


def expected_coordinates(text):
    """Independent oracle: (line, column) -> byte offset from the decoded text."""
    table, byte, line, col = {}, 0, 1, 1
    for ch in text:
        table[(line, col)] = byte
        byte += len(ch.encode('utf8'))
        if ch == '\n':
            line, col = line + 1, 1
        elif ch != '\r':
            col += 1
        else:
            col += 1
    table[(line, col)] = byte
    return table


class Coordinates(unittest.TestCase):
    def roundtrip(self, text, bom):
        with tempfile.TemporaryDirectory() as tmp:
            src = build(Path(tmp) / 'a.sv', text, bom)
            skip = len(BOM) if bom else 0
            for (line, col), byte in expected_coordinates(text).items():
                if col > 1 and text.split('\n')[line - 1][col - 2:col - 1] == '\r':
                    continue  # between CR and LF is not a canonical coordinate
                self.assertEqual(src.byte_offset(line, col), byte + skip, (line, col))
                self.assertEqual(src.coordinate_at_byte(byte + skip), (line, col), (line, col))

    def test_CODE_D01_unicode_crlf_normal(self):
        self.roundtrip(JP + 'assign y = a;\r\n', False)

    def test_CODE_D01_bom_normal(self):
        # docs/69 does not say whether the BOM occupies column 1; require a consistent round trip and exact text.
        text = JP + 'assign y = a;\r\n'
        with tempfile.TemporaryDirectory() as tmp:
            src = build(Path(tmp) / 'a.sv', text, True)
            for line, col in ((1, 1), (1, 2), (1, 5), (2, 1), (2, 8), (2, 9)):
                self.assertEqual(src.coordinate_at_byte(src.byte_offset(line, col)), (line, col))
            y = text.encode('utf8').index(b'y = a') + len(BOM)
            self.assertEqual(src.coordinate_at_byte(y)[0], 2)
            line, col = src.coordinate_at_byte(y)
            self.assertEqual(src.range_text(line, col, line, col + 1), 'y')
            self.assertEqual(src.byte_offset(line, col), y)

    def test_CODE_D01_range_text_exact(self):
        text = JP + 'assign y = a;\r\n'
        with tempfile.TemporaryDirectory() as tmp:
            src = build(Path(tmp) / 'a.sv', text)
            self.assertEqual(src.range_text(2, 8, 2, 9), 'y')
            self.assertEqual(src.range_text(1, 4, 1, 12), '日本語コメント😀')

    def test_CODE_D01_fault_out_of_range_and_mid_character(self):
        text = JP + 'assign y = a;\r\n'
        with tempfile.TemporaryDirectory() as tmp:
            src = build(Path(tmp) / 'a.sv', text)
            with self.assertRaises(ValueError):
                src.range_text(2, 8, 2, 999)
            with self.assertRaises(ValueError):
                src.byte_offset(2, 0)
            emoji = text.encode('utf8').index('😀'.encode('utf8'))
            with self.assertRaises(ValueError):
                src.coordinate_at_byte(emoji + 1)  # inside a 4-byte code point
            with self.assertRaises(ValueError):
                src.coordinate_at_byte(len(text.encode('utf8')) + 1)

    def test_CODE_D01_fault_source_changed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'a.sv'
            src = build(path, 'assign y = a;\r\n')
            path.write_bytes(b'assign z = b;\r\nextra\r\n')
            with self.assertRaises(Changed):
                src.range_text(1, 8, 1, 9)

    def test_GUI_69_01_long_line_and_same_name_scopes(self):
        long_line = 'assign y = ' + '😀' * 20000 + ' | b;'
        text = 'module a;\r\n// 日本語\r\nassign y = 1;\r\nendmodule\r\nmodule b;\r\n' + long_line + '\r\nassign y = 2;\r\nendmodule\r\n'
        with tempfile.TemporaryDirectory() as tmp:
            src = build(Path(tmp) / 'a.sv', text)
            self.assertEqual(src.range_text(3, 8, 3, 9), 'y')
            self.assertEqual(src.range_text(7, 8, 7, 9), 'y')
            self.assertNotEqual(src.byte_offset(3, 8), src.byte_offset(7, 8))
            tail = len('assign y = ') + 20000 + 1
            self.assertEqual(src.range_text(6, tail + 1, 6, tail + 5), '| b;')
            self.assertEqual(src.coordinate_at_byte(src.byte_offset(6, tail + 1)), (6, tail + 1))

    def test_GUI_69_01_fault_wrong_scope_not_matched(self):
        text = 'module a;\r\nassign y = 1;\r\nendmodule\r\nmodule b;\r\nassign y = 2;\r\nendmodule\r\n'
        with tempfile.TemporaryDirectory() as tmp:
            src = build(Path(tmp) / 'a.sv', text)
            self.assertEqual(src.range_text(5, 12, 5, 13), '2')
            self.assertNotEqual(src.range_text(5, 12, 5, 13), src.range_text(2, 12, 2, 13))


class ViewerModels(unittest.TestCase):
    results = None

    @classmethod
    def setUpClass(cls):
        out = subprocess.run(['node', str(ROOT / 'tests' / 'rtl_viewer_acceptance.mjs')],
                             capture_output=True, text=True, timeout=120, cwd=ROOT)
        if out.returncode != 0:
            raise RuntimeError(out.stderr)
        cls.results = [json.loads(line) for line in out.stdout.splitlines() if line.startswith('{')]

    def check(self, id_, case):
        hits = [r for r in self.results if r['id'] == id_ and r['case'] == case]
        self.assertEqual(len(hits), 1, 'missing node check')
        self.assertTrue(hits[0]['ok'], hits[0].get('detail'))


def add(id_, case):
    name = 'test_' + id_.replace('-', '_') + '_' + case
    test = lambda self: self.check(id_, case)
    if id_ == 'CODE-D03':  # not implemented yet
        test = unittest.expectedFailure(test)
    setattr(ViewerModels, name, test)


for _id in ('CODE-D02', 'CODE-D03', 'CODE-D04', 'CODE-D05', 'CODE-D06', 'GUI-69-01', 'GUI-69-02'):
    for _case in ('normal', 'fault'):
        add(_id, _case)


class BrowserAcceptance(unittest.TestCase):
    app = (ROOT / 'viewer' / 'app/app.js').read_text(encoding='utf8')

    @unittest.expectedFailure
    def test_GUI_69_03_bidirectional_navigation_wired(self):
        self.assertTrue('rtl-viewer.mjs' in self.app or 'code-click.mjs' in self.app,
                        'viewer/app/app.js does not import the code viewer models; no bidirectional navigation/history to verify')

    @unittest.expectedFailure
    def test_GUI_69_03_fault_history_restore_needs_browser(self):
        self.assertTrue((ROOT / 'tests' / 'workbench_rtl_viewer_acceptance_browser.cjs').exists(),
                        'browser test for original<->artifact jump and history restore does not exist')

    @unittest.expectedFailure
    def test_GUI_69_04_viewport_matrix_needs_browser(self):
        script = ROOT / 'tests' / 'workbench_rtl_viewer_acceptance_browser.cjs'
        self.assertTrue(script.exists() and '2560' in script.read_text(encoding='utf8'),
                        '1280x720/1920x1080/2560x1440, light/dark, 125%/150% browser matrix not implemented')

    @unittest.expectedFailure
    def test_GUI_69_05_dom_selection_evidence_needs_browser(self):
        script = ROOT / 'tests' / 'workbench_rtl_viewer_acceptance_browser.cjs'
        self.assertTrue(script.exists(), 'DOM/selected-ID/operation-log evaluation against a real fixture/API not implemented')


if __name__ == '__main__':
    unittest.main(verbosity=2)
