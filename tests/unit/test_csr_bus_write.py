import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from sael.core.csr_bus_write import analyze_write


class CsrBusWriteTest(unittest.TestCase):
    def setUp(self):
        self.block = dict(baseBytes=0x100, alignmentBytes=2, endianness='little', registers=[
            dict(name='STATUS', offsetBytes=0x10, widthBits=32, writeRoles=['admin'], fields=[
                dict(name='LOW', lsb=0, msb=7, access='W1C'),
                dict(name='HIGH', lsb=8, msb=31, access='RW')])])
        self.request = dict(address=0x110, sizeBytes=2, dataBytes=[1, 0x42], byteEnable=3,
                            roles=['admin'], old=0xFFFF)
        self.policy = dict(sourceAnchors=['bus-spec'], responses={
            'hit': dict(code='OK', accepted=True),
            **{k: dict(code='ERR', accepted=False, noWriteEffect=True)
               for k in ('miss', 'misaligned', 'denied', 'crossesRegister')}})

    def test_lane_enable_and_w1c(self):
        result = analyze_write(self.block, dict(self.request, byteEnable=1), self.policy)
        fields = {r['name']: r['next'] for r in result['effects']['fields']}
        self.assertEqual(fields, dict(LOW=0xFE, HIGH=0xFF))
        self.assertEqual(result['response'], 'OK')

    def test_big_endian_address_order(self):
        self.block['endianness'] = 'big'
        result = analyze_write(self.block, dict(self.request, byteEnable=1), self.policy)
        fields = {r['name']: r['next'] for r in result['effects']['fields']}
        self.assertEqual(fields, dict(LOW=0xFF, HIGH=0x100FF))

    def test_distinct_rejection_causes_and_effect_policy(self):
        for change, outcome in ((dict(address=0x120), 'miss'), (dict(address=0x111), 'misaligned'),
                                (dict(roles=[]), 'denied'), (dict(address=0x112, sizeBytes=4,
                                 dataBytes=[0]*4, byteEnable=15), 'crossesRegister')):
            result = analyze_write(self.block, dict(self.request, **change), self.policy)
            self.assertEqual(result['outcome'], outcome)
            self.assertEqual(result['effects']['status'], 'held')
        del self.policy['responses']['denied']['noWriteEffect']
        result = analyze_write(self.block, dict(self.request, roles=[]), self.policy)
        self.assertEqual(result['response'], 'ERR')
        self.assertIsNone(result['effects'])

    def test_missing_policy_or_ambiguous_map_is_unknown(self):
        self.assertIsNone(analyze_write(self.block, self.request, {})['response'])
        self.block['registers'][0].pop('writeRoles')
        self.assertEqual(analyze_write(self.block, self.request, self.policy)['outcome'], 'unknown')
        self.block['registers'].append(dict(self.block['registers'][0], name='OTHER'))
        self.assertEqual(analyze_write(self.block, self.request, self.policy)['outcome'], 'unknown')

    def test_invalid_byte_enable(self):
        with self.assertRaises(ValueError):
            analyze_write(self.block, dict(self.request, byteEnable=4), self.policy)


if __name__ == '__main__':
    unittest.main()
