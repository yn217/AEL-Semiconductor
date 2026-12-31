"""#314 / docs/39 §6, §7.5: IF-AT-01 and IF-D01..D05 acceptance, each as a normal/fault pair.

Expectations are written from docs/39 and are independent of any implementation. Tests are neither skipped nor xfail;
a test that does not pass is a genuine failure.
The API shape used here (plain dicts, `interface_contract.<fn>`) is a proposal, not an adopted contract.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def ic():
    import interface_contract
    return interface_contract


def codes(findings):
    return sorted(f['code'] for f in findings)


RV = dict(id='CH-RV', accept='valid&&ready', stability='payload_hold_while_valid_and_not_ready',
          anchorRef='ANC-RV')


def tx(*rows):
    return [dict(zip(('valid', 'ready', 'payload'), r)) for r in rows]


class InterfaceContractAcceptance(unittest.TestCase):
    def test_catalog_does_not_hide_cross_page_connection(self):
        edges = [dict(instance=i, module='leaf', connectionMode='named', artifactId='A',
                      connectionCount=1, connections=[dict(name=p, expression='wire_n')])
                 for i, p in [('u0', 'out'), ('u1', 'in')]]
        def fetch(start, size):
            return dict(status='available', module='top', artifactId='T', start=start, total=2,
                        items=edges[start:start + 1], snapshot='S', profile='P')
        catalog = ic().connection_catalog(fetch)
        self.assertEqual([e['instance'] for e in catalog['items'][0]['endpoints']], ['u0', 'u1'])
        self.assertTrue(catalog['complete'])
        self.assertFalse(ic().connections(fetch(1, 1))['complete'])

    def test_d01_valid_without_ready_is_not_accepted(self):
        m = ic()
        self.assertEqual(m.accepted_cycles(RV, tx((1, 1, 5), (1, 0, 6), (0, 1, 7), (0, 0, 8))), [0])
        self.assertEqual(m.accepted_cycles(RV, tx((1, 0, 6), (1, 0, 6))), [])

    def test_d02_payload_change_during_stall_is_a_mismatch(self):
        m = ic()
        self.assertEqual(m.check_stability(RV, tx((1, 0, 5), (1, 0, 5), (1, 1, 5))), [])
        found = m.check_stability(RV, tx((1, 0, 5), (1, 0, 9), (1, 1, 9)))
        self.assertEqual(codes(found), ['payload_changed_during_stall'])
        self.assertEqual(found[0]['cycle'], 1)
        self.assertEqual(found[0]['anchorRef'], 'ANC-RV')

    def test_d03_32_to_64_without_packing_contract_is_reported(self):
        m = ic()
        src = dict(id='EP-P', instance='u_a', port='out', width=32, snapshot='s1', profile='p1')
        dst = dict(id='EP-C', instance='u_b', port='in', width=64, snapshot='s1', profile='p1')
        bare = dict(id='B1', producerRef='EP-P', consumerRef='EP-C', adapterRef=None)
        self.assertEqual(codes(m.check_binding(bare, src, dst)), ['width_adapter_contract_missing'])
        adapter = dict(id='AD1', packing='lo_first', byteEnable='declared', ordering='in_order', anchorRef='ANC-AD',
                       lifecycle='approved', snapshot='s1', profile='p1')
        ok = dict(bare, adapterRef='AD1')
        self.assertEqual(m.check_binding(ok, src, dst, adapters={'AD1': adapter}), [])
        self.assertEqual(m.check_binding(bare, src, dict(dst, width=32)), [])

    def test_d04_same_name_different_instances_stay_separate(self):
        m = ic()
        model = dict(instances=[dict(id='I1', path='top.u_a.u_fifo', module='fifo'),
                                dict(id='I2', path='top.u_b.u_fifo', module='fifo')],
                     connections=[dict(id='C1', from_='top.u_a.u_fifo.dout', to='top.x'),
                                  dict(id='C2', from_='top.u_b.u_fifo.dout', to='top.y')])
        eps = m.resolve_endpoints(model)
        self.assertEqual(sorted(e['instanceId'] for e in eps), ['I1', 'I2'])
        self.assertEqual(len({e['id'] for e in eps}), 2)
        dup = dict(model, instances=model['instances'] + [dict(id='I3', path='top.u_b.u_fifo', module='fifo')])
        self.assertIn('ambiguous_instance_path', codes(m.resolve_endpoints_findings(dup)))

    def test_d05_unknown_domain_is_compatibility_unknown(self):
        m = ic()
        guarantee = dict(kind='guarantee', predicate='payload_hold', domain='clk_a', anchorRef='A1',
                         profile='p1', snapshot='s1', event='e1', lifecycle='approved')
        assumption = dict(kind='assumption', predicate='payload_hold', domain='clk_a', anchorRef='A2',
                          profile='p1', snapshot='s1', event='e1', lifecycle='approved')
        self.assertEqual(m.compatibility(guarantee, assumption)['verdict'], 'compatible')
        result = m.compatibility(guarantee, dict(assumption, domain=None))
        self.assertEqual(result['verdict'], 'unknown')
        self.assertEqual(result['basis'], 'domain_unknown')
        self.assertNotEqual(m.compatibility(guarantee, dict(assumption, domain='clk_b'))['verdict'], 'compatible')

    def test_valid_only_completion_is_a_race_candidate(self):
        m = ic()
        valid_only = dict(RV, completion='valid')
        found = m.valid_only_completion_candidates(valid_only, tx((1, 1, 5), (1, 0, 6), (0, 0, 7), (1, 0, 8)))
        self.assertEqual([f['cycle'] for f in found], [1, 3])
        self.assertEqual({f['code'] for f in found}, {'valid_only_completion_race'})
        self.assertEqual(found[0]['anchorRef'], 'ANC-RV')

    def test_valid_and_ready_completion_has_no_race_candidate(self):
        m = ic()
        self.assertEqual(m.valid_only_completion_candidates(dict(RV, completion='valid&&ready'),
                                                            tx((1, 0, 6), (1, 1, 6))), [])
        self.assertEqual(m.valid_only_completion_candidates(dict(RV, completion='valid'), tx((1, 1, 5))), [])

    def test_unknown_completion_rule_is_rejected(self):
        m = ic()
        with self.assertRaises(ValueError):
            m.valid_only_completion_candidates(dict(RV, completion='ready'), tx((1, 1, 5)))
        with self.assertRaises(ValueError):
            m.valid_only_completion_candidates(RV, tx((1, 1, 5)))

    def test_at01_same_instance_name_resolves_per_hierarchy_path(self):
        m = ic()
        model = dict(instances=[dict(id='I1', path='top.a.u', module='m'), dict(id='I2', path='top.b.u', module='m')],
                     connections=[dict(id='C1', from_='top.a.u.q', to='top.s1'),
                                  dict(id='C2', from_='top.b.u.q', to='top.s2')])
        by_conn = {e['connectionId']: e['instanceId'] for e in m.resolve_endpoints(model)}
        self.assertEqual(by_conn, {'C1': 'I1', 'C2': 'I2'})
        broken = dict(model, connections=[dict(id='C1', from_='top.zzz.u.q', to='top.s1')])
        self.assertIn('unresolved_endpoint', codes(m.resolve_endpoints_findings(broken)))


if __name__ == '__main__':
    unittest.main()
