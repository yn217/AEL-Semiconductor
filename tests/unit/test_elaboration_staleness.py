from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import elaboration

DATA = dict(tops=['top'], defines={'A': '1'}, parameters={'W': 8}, includeDirs=['inc'],
            sources=[dict(id='F1', path='a.sv', text='module top; endmodule')],
            includes=[dict(id='I1', path='inc/x.svh', text='`define X 1')])


def stored(data):
    return dict(configDigest=elaboration.config_digest(data), configParts=elaboration.config_parts(data))


class StalenessTests(unittest.TestCase):
    def test_profile_identity_and_incomplete_parts_cannot_be_reused(self):
        first = dict(DATA, profileId='default')
        second = dict(DATA, profileId='alternate')
        old = stored(first)
        self.assertNotEqual(old['configDigest'], stored(second)['configDigest'])
        self.assertEqual(elaboration.invalidated_by(old, second), ['profileId'])
        with self.assertRaisesRegex(ValueError, 'profileId'):
            elaboration.require_same_record(old, stored(second))
        missing = deepcopy(old)
        del missing['configParts']['profileId']
        self.assertEqual(elaboration.invalidated_by(missing, first), ['unknown'])
        with self.assertRaisesRegex(ValueError, 'unknown'):
            elaboration.require_same_record(missing, old)
        corrupt = deepcopy(old)
        corrupt['configParts']['tops'] = 'incorrect'
        self.assertEqual(elaboration.invalidated_by(corrupt, first), ['unknown'])

    def test_an_identical_configuration_keeps_the_result_current(self):
        self.assertEqual(elaboration.invalidated_by(stored(DATA), deepcopy(DATA)), [])

    def test_each_profile_input_change_invalidates_the_old_result_and_is_named(self):
        edits = {
            'tops': lambda d: d.update(tops=['other']),
            'defines': lambda d: d['defines'].update(B='2'),
            'parameters': lambda d: d['parameters'].update(W=16),
            'includeDirs': lambda d: d.update(includeDirs=['inc', 'more']),
            'sources': lambda d: d['sources'][0].update(text='module top; wire x; endmodule'),
            'includes': lambda d: d['includes'][0].update(text='`define X 2'),
        }
        old = stored(DATA)
        for name, edit in edits.items():
            new = deepcopy(DATA)
            edit(new)
            self.assertEqual(elaboration.invalidated_by(old, new), [name], name)
        both = deepcopy(DATA)
        both['tops'] = ['t2']
        both['defines'] = {}
        self.assertEqual(elaboration.invalidated_by(old, both), ['defines', 'tops'])

    def test_a_parser_version_change_is_reported_and_unverifiable_results_are_never_current(self):
        old = stored(DATA)
        with mock.patch('importlib.metadata.version', return_value='999.0'):
            self.assertEqual(elaboration.invalidated_by(old, deepcopy(DATA)), ['parser'])
        for bad in (None, {}, dict(configDigest=5), 'x', []):
            self.assertEqual(elaboration.invalidated_by(bad, DATA), ['unknown'], bad)
        no_parts = dict(configDigest='0' * 64)
        self.assertEqual(elaboration.invalidated_by(no_parts, DATA), ['unknown'])
        self.assertEqual(elaboration.invalidated_by(dict(no_parts, configParts='x'), DATA), ['unknown'])


if __name__ == '__main__':
    unittest.main()
