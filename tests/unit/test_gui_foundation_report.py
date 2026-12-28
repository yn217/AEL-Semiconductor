import unittest

from tools.gui_foundation_report import report


class GuiFoundationReportTest(unittest.TestCase):
    def test_source_and_implementation_references_are_present(self):
        result = report()
        self.assertEqual(result['issue'], 673)
        self.assertEqual(len(result['findings']), 18)
        self.assertFalse(result['approved'])
        for finding in result['findings'].values():
            self.assertEqual(finding['acceptance'], 'UNVERIFIED')
            self.assertTrue(finding['references'])
            self.assertTrue(all(ref['sha256'] for ref in finding['references']))
