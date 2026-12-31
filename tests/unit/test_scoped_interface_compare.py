import json
import tempfile
import unittest
from pathlib import Path

from sael.core.scoped_interface_compare import compare, read_endpoint


class ScopedInterfaceCompareTest(unittest.TestCase):
    def test_distinct_scopes_are_preserved_without_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, direction, profile in (('p', 'out', 'A'), ('c', 'in', 'B')):
                doc = dict(identity=dict(snapshotId='S'+profile, profileId=profile,
                                         instanceId='top.'+name, domain='clk'),
                           endpoint=dict(id='port', direction=direction, width=8))
                (root / (name+'.json')).write_text(json.dumps(doc), encoding='utf-8')
            result = compare(root, 'p.json', 'c.json')
            self.assertEqual(result['producer']['identity']['profileId'], 'A')
            self.assertEqual(result['consumer']['identity']['profileId'], 'B')
            findings = {f['check']: f for f in result['findings']}
            self.assertEqual(findings['width']['status'], 'ok')
            self.assertEqual(findings['profile']['status'], 'unknown')
            self.assertEqual(findings['domain']['reason'], 'cross_scope_domain_unconfirmed')
            self.assertFalse(result['approved'])
            with self.assertRaises((ValueError, OSError)):
                read_endpoint(root, '../p.json')

    def test_instance_local_domains_do_not_establish_a_crossing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            producer = dict(identity=dict(snapshotId='S', profileId='P', instanceId='top.a', domain='clk'),
                            endpoint=dict(id='port', direction='out', width=8))
            consumer = dict(identity=dict(snapshotId='S', profileId='P', instanceId='top.b', domain='clk'),
                            endpoint=dict(id='port', direction='in', width=8))
            (root / 'p.json').write_text(json.dumps(producer), encoding='utf-8')
            for domain in ('clk', 'other_clk'):
                consumer['identity']['domain'] = domain
                (root / 'c.json').write_text(json.dumps(consumer), encoding='utf-8')
                result = compare(root, 'p.json', 'c.json')
                finding = next(f for f in result['findings'] if f['check'] == 'domain')
                self.assertEqual(finding['status'], 'unknown')
                self.assertEqual(finding['reason'], 'cross_scope_domain_unconfirmed')
            consumer['identity'].update(instanceId='top.a', domain='clk')
            (root / 'c.json').write_text(json.dumps(consumer), encoding='utf-8')
            finding = next(f for f in compare(root, 'p.json', 'c.json')['findings'] if f['check'] == 'domain')
            self.assertEqual(finding['status'], 'ok')

    def test_conflicting_identity_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            doc = dict(identity=dict(snapshotId='S', profileId='P', instanceId='I', domain='D'),
                       endpoint=dict(id='port', profile='other'))
            (root / 'p.json').write_text(json.dumps(doc), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'conflicts'):
                read_endpoint(root, 'p.json')

    def test_duplicate_and_nonfinite_json_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for raw in ('{"identity":{},"identity":{}}', '{"width":NaN}', '{"width":1e999}'):
                (root / 'p.json').write_text(raw, encoding='utf-8')
                with self.assertRaises(ValueError):
                    read_endpoint(root, 'p.json')
