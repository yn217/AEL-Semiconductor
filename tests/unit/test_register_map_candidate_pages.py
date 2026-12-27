import unittest

import register_map_exploration as exploration


class RegisterMapCandidatePageTests(unittest.TestCase):
    def test_paged_byte_enable_preserves_inputs_and_scope(self):
        register = dict(width=16, fields=[dict(name='A', lsb=0, msb=7, access='RW')])
        values = dict(old=[0, 255], data=[1], byteEnable=[0, 1])
        context = dict(profile_id='P', spec_version='v1', snapshot_id='S', anchor_refs=['A'])
        first = exploration.candidate_page(register, 'byte_enable', values, size=2, **context)
        self.assertEqual((first['total'], first['status']), ('4', 'partial'))
        second = exploration.candidate_page(register, 'byte_enable', values, cursor=first['cursor'], size=2, **context)
        self.assertEqual((second['status'], second['cursor']), ('enumerated', None))
        rows = first['rows'] + second['rows']
        self.assertEqual([r['ordinal'] for r in rows], ['0', '1', '2', '3'])
        self.assertTrue(all(not r['behaviorVerified'] for r in rows))
        with self.assertRaises(ValueError):
            exploration.candidate_page(register, 'byte_enable', values, cursor=first['cursor'],
                                       **dict(context, profile_id='Q'))

    def test_invalid_or_duplicate_axes_are_rejected_before_enumeration(self):
        register = dict(width=8, fields=[dict(name='A', lsb=0, msb=7, access='RW')])
        context = dict(profile_id='P', spec_version='v1', snapshot_id='S')
        for values in (dict(old=[0], data=[0], byteEnable=[0, 2]),
                       dict(old=[0, 0], data=[0], byteEnable=[1]), dict(old=[0], data=[0])):
            with self.assertRaises(ValueError):
                exploration.candidate_page(register, 'byte_enable', values, **context)
