import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.register_map_exploration import explore


class CsrBusExplorationTest(unittest.TestCase):
    def setUp(self):
        fields = [dict(name='IRQ', lsb=0, msb=0, access='W1C'),
                  dict(name='EN', lsb=8, msb=15, access='RW')]
        self.reg = dict(name='STATUS', offsetBytes=0x10, width=16, fields=fields)
        self.context = dict(block=dict(baseBytes=0x100, alignmentBytes=2, endianness='little',
            registers=[dict(name='STATUS', offsetBytes=0x10, widthBits=16, fields=fields, writeRoles=['admin'])]),
            request=dict(address=0x110, sizeBytes=2, roles=['admin'], old=0xFF01, dataBytes=[1, 0], byteEnable=1),
            policy=dict(sourceAnchors=['BUS'], responses=dict(hit=dict(code='OK', accepted=True),
                denied=dict(code='ERR', accepted=False, noWriteEffect=True))))

    def case(self, axis='permission', **kwargs):
        inputs = dict(address=0x110, access='write', anchorRefs=['REG'], busAccess=self.context)
        inputs.update(kwargs)
        return explore(self.reg, {axis: dict(status='explored', cases=[inputs])})['cases'][0]

    def test_explicit_policy_drives_separate_expectations(self):
        case = self.case()
        self.assertEqual(case['busAccessResult']['outcome'], 'hit')
        e = case['expectations']
        self.assertEqual(e['response'], dict(value='OK', basis=['REG', 'BUS']))
        self.assertEqual(e['fieldUpdate']['value'], dict(IRQ=0, EN=255))
        self.assertEqual(e['nonTargetBits']['value'], dict(mask=0xFF00, value=0xFF00))
        self.assertFalse(case['behaviorVerified'])

    def test_denied_response_does_not_imply_no_effect(self):
        self.context['request']['roles'] = []
        case = self.case()
        self.assertEqual(case['expectations']['fieldUpdate']['value'], dict(IRQ=1, EN=255))
        del self.context['policy']['responses']['denied']['noWriteEffect']
        case = self.case()
        self.assertEqual(case['expectations']['response']['value'], 'ERR')
        self.assertEqual(case['expectations']['fieldUpdate']['value'], 'unknown')

    def test_absolute_address_and_conflicts(self):
        self.context['request']['address'] = 0x120
        case = self.case('hit_miss', address=0x120)
        self.assertFalse(case['inputs']['hit'])
        with self.assertRaises(ValueError):
            self.case()
        self.context['block']['registers'][0]['widthBits'] = 32
        with self.assertRaises(ValueError):
            self.case('hit_miss', address=0x120)


if __name__ == '__main__':
    unittest.main()
