import tempfile
from pathlib import Path
import unittest

from tools.audit_spec_links import audit, links


class SpecLinkAuditTests(unittest.TestCase):
    def test_fences_references_and_fragments(self):
        text = ('[ok](a.md#heading)\n```md\n[ignored](missing.md)\n```\n'
                '[ref]: <space name.md>\n[web](https://example.org/)\n')
        self.assertEqual(list(links(text)), [(1, 'a.md#heading'), (5, 'space name.md'),
                                            (6, 'https://example.org/')])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'docs').mkdir()
            (root / 'docs/a.md').write_text(text + '[bad](../missing.md)\n[escape](../../outside)\n', encoding='utf8')
            (root / 'docs/space name.md').write_text('', encoding='utf8')
            result = audit(root, ['docs/a.md'])
            self.assertEqual(result['counts']['fragments'], 1)
            self.assertEqual(result['counts']['external'], 1)
            self.assertEqual([b['target'] for b in result['broken']], ['../missing.md', '../../outside'])
            self.assertEqual(result['fragmentValidation'], 'not_checked')

    def test_nested_fence_marker_does_not_end_block(self):
        self.assertEqual(list(links('~~~~\n~~~\n[x](bad)\n~~~~\n[x](good)')), [(5, 'good')])
