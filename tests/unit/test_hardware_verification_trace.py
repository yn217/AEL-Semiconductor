import unittest
from sael.core.hardware_verification_trace import verification_trace, trace_payload


class HardwareVerificationTraceTest(unittest.TestCase):
    def test_explicit_links_and_current_evidence_only(self):
        obligations = [dict(id='CSR-1'), dict(id='FSM-1'), dict(id='MEM-1'), dict(id='IRQ-1')]
        patterns = [dict(id='P1', obligationRefs=['CSR-1', 'IRQ-1']), dict(id='P2', obligationRefs=['MEM-1'])]
        runs = [dict(id='R1', patternId='P1', snapshot='S1', profile='P', result='pass', evidenceDigest='a'*64),
                dict(id='R2', patternId='P2', snapshot='S0', profile='P', result='pass', evidenceDigest='b'*64),
                dict(id='R3', patternId='P1', snapshot='S1', profile='P', result='pass')]
        rows = {r['obligationId']: r for r in verification_trace(obligations, patterns, runs, 'S1', 'P')}
        self.assertEqual(rows['FSM-1']['status'], 'unlinked')
        self.assertEqual([r['state'] for r in rows['CSR-1']['patterns'][0]['runs']], ['pass', 'unknown'])
        self.assertEqual(rows['MEM-1']['patterns'][0]['runs'][0]['state'], 'stale')
        self.assertEqual(rows['IRQ-1']['patterns'][0]['id'], 'P1')
        self.assertIsNone(trace_payload(None, 'S1', 'P'))

    def test_unknown_links_are_rejected(self):
        with self.assertRaises(ValueError):
            verification_trace([dict(id='O')], [dict(id='P', obligationRefs=['missing'])], [], 'S', 'P')
        with self.assertRaises(ValueError):
            verification_trace([], [], [dict(patternId='missing')], 'S', 'P')
