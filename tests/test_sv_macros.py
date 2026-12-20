from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_index
import sv_macros


class MacroNavigationTest(unittest.TestCase):
    def model(self, root, texts):
        sources, records = {}, {}
        for i, text in enumerate(texts):
            path = root / f'{i}.sv'
            path.write_text(text, encoding='utf8')
            aid = f'ART-{i}'
            sources[aid] = source_index.open_source(path)
            records[aid] = dict(path=path.name, artifactKind='rtl')
        return SimpleNamespace(sources=sources, records=records, profile='default', profiles={
            'default': dict(orderedSources=[f'{i}.sv' for i in range(len(texts))], defines={})})

    def test_unique_literal_definition_and_source_coordinates(self):
        with tempfile.TemporaryDirectory() as folder:
            model = self.model(Path(folder), ['`define WIDTH 32\n',
                '// `WIDTH\nstring s = "`WIDTH";\n/* `WIDTH */\n日本語 `WIDTH\n'])
            found, result = sv_macros.definition(model, 'ART-1', 4, 6)
            self.assertTrue(found)
            self.assertEqual(result['artifactId'], 'ART-0')
            self.assertEqual(result['span'], dict(startLine=1, startColumn=9, endLine=1, endColumn=14))
            for line, col in ((1, 5), (2, 14), (3, 5)):
                self.assertIsNone(sv_macros.definition(model, 'ART-1', line, col)[1])

    def test_conditional_duplicate_undefined_and_later_definitions_are_not_resolved(self):
        for texts, line in [
            (['`ifdef X\n`define W 1\n`endif\n`W\n'], 4),
            (['`define W 1\n`define W 2\n`W\n'], 3),
            (['`define W 1\n`undef W\n`W\n'], 3),
            (['`W\n`define W 1\n'], 1),
        ]:
            with tempfile.TemporaryDirectory() as folder:
                model = self.model(Path(folder), texts)
                self.assertEqual(sv_macros.definition(model, 'ART-0', line, 2), (True, None))


if __name__ == '__main__':
    unittest.main()
