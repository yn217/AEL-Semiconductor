from copy import deepcopy
import unittest

from sael.integration.elaboration_adapter import Adapter
from sael.integration.elaboration_boundary_review import review_adapter_result


def profile():
    return dict(id='P', topModules=['top'], compilationUnits=[dict(id='U', sources=['a.sv', 'b.sv'])],
                orderedSources=['a.sv', 'b.sv'], includeDirs=['inc1', 'inc2'], defines=[['A', '1'], ['B', '2']],
                parameterOverrides=[], libraryMappings=[], languageMode='systemverilog', toolMode='generic',
                allowedEnvironment=[], args=['--literal'], libraryAllowlist=['lib.sv'])


class ElaborationBoundaryReviewTests(unittest.TestCase):
    def setUp(self):
        self.profile = profile()
        self.files = {'a.sv': b'module a; endmodule', 'b.sv': b'module b; endmodule', 'lib.sv': b'// library'}
        self.adapter = Adapter('synthetic-parser', '1.0', runner=lambda *_: dict(
            quality='L1', coveredFiles=['a.sv', 'b.sv'], coveredScopes=['U'], diagnostics=[]))
        self.caps = self.adapter.probe()
        self.result = self.adapter.parse(self.profile, self.files)

    def check(self, profile=None, files=None, result=None):
        return review_adapter_result(profile or self.profile, files or self.files, self.caps, result or self.result)

    def test_profile_order_and_all_files_bound_to_digest(self):
        self.assertTrue(self.check()['valid'])
        for key in ('includeDirs', 'defines'):
            changed = deepcopy(self.profile); changed[key].reverse()
            self.assertFalse(self.check(profile=changed)['valid'])
        changed = dict(self.files, **{'lib.sv': b'changed'})
        self.assertFalse(self.check(files=changed)['valid'])

    def test_shell_and_false_quality_are_rejected(self):
        self.assertFalse(self.check(profile=dict(self.profile, args=['$(command)']))['valid'])
        self.assertFalse(self.check(result=dict(self.result, quality='L3'))['valid'])
        self.assertFalse(self.check(result=dict(self.result, profileId='other'))['valid'])
        self.assertFalse(self.check(result=dict(self.result, coveredScopes=['unknown']))['valid'])

    def test_missing_snapshot_and_version_are_unknown(self):
        self.assertFalse(self.check(files={'a.sv': b'a'})['valid'])
        self.caps['toolVersion'] = '2.0'
        self.assertEqual(self.check()['quality'], 'unknown')
