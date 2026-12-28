import unittest

from rtl_reverse_inventory import link_search_state, search_coverage


class ReverseCoverageTests(unittest.TestCase):
    def test_complete_no_overlap_is_limited_to_registered_module_syntax(self):
        coverage = search_coverage('L1-selective', [], True)
        self.assertEqual(coverage['status'], 'COMPLETE_WITHIN_SCOPE')
        self.assertEqual(coverage['specificationSearch'], 'NOT_PERFORMED')
        self.assertEqual(link_search_state([], False, coverage), 'NO_REGISTERED_OVERLAP')

    def test_partial_parse_or_unresolved_module_cannot_report_no_match(self):
        for level, diagnostics, resolved in [('L1-partial', [], True), ('L1', ['error'], True), ('L1', [], False)]:
            coverage = search_coverage(level, diagnostics, resolved)
            self.assertEqual(link_search_state([], False, coverage), 'INCOMPLETE')
            self.assertEqual(link_search_state(['T'], True, coverage), 'PARTIAL_LINKS')

    def test_truncated_overlap_search_is_never_no_match(self):
        coverage = search_coverage('L1', [], True)
        self.assertEqual(link_search_state([], True, coverage), 'INCOMPLETE')
        self.assertEqual(link_search_state(['T'], False, coverage), 'REGISTERED_OVERLAPS')


if __name__ == '__main__':
    unittest.main()
