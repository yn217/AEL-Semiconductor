import unittest
from unittest.mock import patch

import retry_workbench


class ChangeBindingPreviewTest(unittest.TestCase):
    def test_candidates_do_not_inherit_pass_and_keep_unmapped(self):
        page = dict(planId='p', manifestDigest='digest', nextOffset=None, items=[
            dict(kind='PRIMARY', action='VERIFY_REUSE', occurrenceId='a'),
            dict(kind='PRIMARY', action='REANALYZE', occurrenceId='missing'),
            dict(kind='DEPENDENCY_REVIEW', action='REVIEW_DEPENDENCY')])
        shard = dict(occurrenceRefs={'a': dict(digest='source')})
        task = dict(taskId='t', inputDigest='input', primary=[
            dict(occurrenceId='a', perspectiveId='rtl', perspectiveRevision='1')])
        with patch('change_workbench.action', return_value=page):
            result = retry_workbench.change_binding_preview('.', {}, shard, task, 'user', 'review', {'planId': 'p'})
        self.assertFalse(result['executionReady'])
        self.assertEqual([i['bindingStatus'] for i in result['items']],
                         ['REUSE_REVIEW_REQUIRED', 'UNMAPPED', 'DEPENDENCY_REVIEW_REQUIRED'])
        self.assertEqual(result['items'][0]['obligations'][0]['sourceDigest'], 'source')

    def test_later_page_requires_matching_manifest(self):
        with patch('change_workbench.action', return_value=dict(manifestDigest='new')):
            with self.assertRaisesRegex(ValueError, 'manifest changed'):
                retry_workbench.change_binding_preview('.', {}, {}, {}, 'user', 'review',
                                                      dict(offset=50, manifestDigest='old'))
