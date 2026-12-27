import unittest

import extraction_perspectives as perspectives


class PerspectiveBindingTest(unittest.TestCase):
    def test_missing_source_binding_is_stale(self):
        library = perspectives.common_library()
        occurrences = [dict(occurrenceId='O1')]
        result = dict(scopeId='S', occurrenceId='O1', perspectiveId='PER-001', perspectiveRevision=1,
                      processingState='COMPLETE', disposition='NO_REQUIREMENT', reason='No explicit rule',
                      reviewState='PENDING')
        checked = perspectives.check_results('S', occurrences, library, [result], input_digests={}, source_texts={})
        self.assertEqual(len(checked['stale']), 1)
        self.assertEqual(len(checked['missing']), 30)
        with self.assertRaises(ValueError):
            perspectives.check_results('S', occurrences * 2, library, [])
