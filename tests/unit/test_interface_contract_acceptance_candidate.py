"""Isolated docs/39 §6 and §7.5 acceptance candidates. Expectations follow the spec."""
import unittest

from sael.core import interface_contract as ic


def endpoint(id, instance, direction, **fields):
    return dict(id=id, instanceRef=instance, portRef='data', direction=direction, width=32,
                domainRefs=['clk'], snapshot='S1', profile='P1', **fields)


def fixture():
    p = endpoint('EP-P', 'INST-P', 'output', sourceAnchors=['SPEC-P', 'RTL-P', 'SVA-P'])
    c = endpoint('EP-C', 'INST-C', 'input', sourceAnchors=['SPEC-C', 'RTL-C', 'SVA-C'])
    b = dict(id='B1', producerRef='EP-P', consumerRef='EP-C',
             bitMappings=[dict(producerSlice=dict(lsb=0, msb=31), consumerSlice=dict(lsb=0, msb=31))])
    return p, c, b


def finding(p, c, b, name, adapters=()):
    result = ic.evaluate_binding(b, [p, c], adapters=adapters)
    return next(f for f in result['findings'] if f['check'] == name)


class InterfaceAcceptanceCandidateTests(unittest.TestCase):
    def test_if_at_01_same_name_distinct_instances(self):
        p, c, b = fixture()
        other = dict(p, id='EP-OTHER', instanceRef='INST-OTHER')
        result = ic.evaluate_binding(b, [p, other, c])
        self.assertEqual(result['sources']['producer']['instanceRef'], 'INST-P')
        b['producerRef'] = 'EP-OTHER'
        result = ic.evaluate_binding(b, [p, other, c])
        self.assertEqual(result['sources']['producer']['instanceRef'], 'INST-OTHER')
        b['producerRef'] = 'EP-MISSING'
        self.assertEqual(ic.evaluate_binding(b, [p, other, c])['status'], 'unknown')

    def test_if_at_02_slice_gap_and_overlap(self):
        p, c, b = fixture()
        self.assertEqual(finding(p, c, b, 'bitMapping')['status'], 'ok')
        b['bitMappings'] = [dict(producerSlice=dict(lsb=0, msb=15), consumerSlice=dict(lsb=0, msb=15))]
        self.assertEqual(finding(p, c, b, 'bitMapping')['reason'], 'consumer_slice_gap')
        b['bitMappings'].append(dict(producerSlice=dict(lsb=0, msb=15), consumerSlice=dict(lsb=16, msb=31)))
        self.assertEqual(finding(p, c, b, 'bitMapping')['reason'], 'slice_overlap')

    def test_if_at_03_width_adapter_basis(self):
        p, c, b = fixture(); c['width'] = 64; b['adapterRef'] = 'PACK'
        self.assertEqual(finding(p, c, b, 'width')['status'], 'mismatch')
        adapter = dict(id='PACK', packing='explicit', byteEnable='explicit', ordering='explicit',
                       lifecycle='approved', snapshot='S1', profile='P1', sourceAnchorRefs=['PACK-SPEC'])
        self.assertEqual(finding(p, c, b, 'width', [adapter])['status'], 'ok')
        adapter['sourceAnchorRefs'] = []
        self.assertEqual(finding(p, c, b, 'width', [adapter])['status'], 'unknown')

    def test_if_at_04_handshake_mismatch(self):
        p, c, b = fixture(); p['completion'] = 'valid&&ready'; c['accept'] = 'valid&&ready'
        self.assertEqual(finding(p, c, b, 'handshake')['status'], 'ok')
        p['completion'] = 'valid'
        self.assertEqual(finding(p, c, b, 'handshake')['status'], 'mismatch')

    def test_if_at_05_reset_and_domain(self):
        p, c, b = fixture(); p['resetRefs'] = c['resetRefs'] = ['rst']; p['resetActiveLow'] = c['resetActiveLow'] = True
        self.assertEqual(finding(p, c, b, 'reset')['status'], 'ok')
        c['resetActiveLow'] = False; c['domainRefs'] = ['other']
        self.assertEqual(finding(p, c, b, 'reset')['status'], 'mismatch')
        self.assertEqual(finding(p, c, b, 'domain')['status'], 'mismatch')

    def test_if_at_06_undefined_rule(self):
        p, c, b = fixture(); self.assertEqual(finding(p, c, b, 'handshake')['status'], 'unknown')
        with self.assertRaises(ValueError): ic.accepted_cycles({}, [])

    def test_if_at_07_source_references_both_sides(self):
        p, c, b = fixture(); sources = ic.evaluate_binding(b, [p, c])['sources']
        self.assertEqual(sources['producer']['sourceAnchors'], ['SPEC-P', 'RTL-P', 'SVA-P'])
        self.assertEqual(sources['consumer']['sourceAnchors'], ['SPEC-C', 'RTL-C', 'SVA-C'])
        del p['sourceAnchors']
        self.assertNotIn('sourceAnchors', ic.evaluate_binding(b, [p, c])['sources']['producer'])

    def test_if_at_08_profile_change(self):
        p, c, b = fixture(); self.assertEqual(finding(p, c, b, 'profile')['status'], 'ok')
        c['profile'] = 'P2'
        self.assertEqual(finding(p, c, b, 'profile')['status'], 'unknown')

    def test_if_d01_valid_without_ready_not_accepted(self):
        channel = dict(accept='valid&&ready')
        self.assertEqual(ic.accepted_cycles(channel, [dict(valid=True, ready=False), dict(valid=True, ready=True)]), [1])
        self.assertEqual(ic.accepted_cycles(channel, [dict(valid=True, ready=False)]), [])

    def test_if_d02_payload_stable_during_stall(self):
        channel = dict(stability='payload_hold_while_valid_and_not_ready')
        rows = [dict(valid=True, ready=False, payload=3), dict(valid=True, ready=True, payload=3)]
        self.assertEqual(ic.check_stability(channel, rows), [])
        rows[1]['payload'] = 4
        self.assertEqual([(x['code'], x['cycle']) for x in ic.check_stability(channel, rows)],
                         [('payload_changed_during_stall', 1)])

    def test_if_d03_missing_32_to_64_conversion(self):
        p, c, b = fixture(); c['width'] = 64
        self.assertEqual(finding(p, c, b, 'width')['reason'], 'width_conversion_contract_missing')
        c['width'] = 32
        self.assertEqual(finding(p, c, b, 'width')['status'], 'ok')

    def test_if_d04_same_port_distinct_instance(self):
        model = dict(instances=[dict(id='I1', path='top.u1'), dict(id='I2', path='top.u2')],
                     connections=[dict(id='C1', from_='top.u1.data', to='top.u2.data')])
        endpoints = ic.resolve_endpoints(model)
        self.assertEqual({(e['instanceId'], e['port']) for e in endpoints}, {('I1', 'data'), ('I2', 'data')})
        model['instances'].append(dict(id='I3', path='top.u1'))
        self.assertEqual(ic.resolve_endpoints_findings(model)[0]['code'], 'ambiguous_instance_path')

    def test_if_d05_unknown_domain_not_compatible(self):
        common = dict(predicate='P', snapshot='S1', profile='P1', event='sample', lifecycle='approved')
        g = dict(common, domain='clk'); a = dict(common, domain='clk')
        self.assertEqual(ic.compatibility(g, a)['verdict'], 'compatible')
        del a['domain']
        self.assertEqual(ic.compatibility(g, a), dict(verdict='unknown', basis='domain_unknown'))
