"""Independent finite enumeration and identity checks through the product CLI."""
from copy import deepcopy
from itertools import combinations_with_replacement, product
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests/unit'))
import model_loader
from test_combination_catalog import fixture


class EnumerationOracleCliTest(unittest.TestCase):
    def test_ten_operations_and_resource_identity(self):
        with TemporaryDirectory() as temp:
            project = Path(temp) / 'fifo'
            shutil.copytree(ROOT / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            model = model_loader.load(project)
            _, entries, case, _ = fixture()
            anchors = [a['id'] for a in model.by_kind['Anchor'] if a['id'] in model.resolved]
            replacements = {'snap-fixture': model.snapshot_id, 'COMP-FIFO': 'CMP-FIFO',
                            'ANC-REQ-007': anchors[0], 'ANC-REQ-004': anchors[1]}

            def replace(value):
                if isinstance(value, str):
                    return replacements.get(value, value)
                if isinstance(value, list):
                    return [replace(v) for v in value]
                if isinstance(value, dict):
                    return {k: replace(v) for k, v in value.items()}
                return value

            entries, case = replace(entries), replace(case)
            operation = next(e for e in entries if e['kind'] == 'OperationDefinition')
            entries.extend(dict(deepcopy(operation), id=f'OP-EXTRA-{i}') for i in range(8))
            resource = next(e for e in entries if e['kind'] == 'ResourceDefinition')
            entries.append(dict(deepcopy(resource), id='RES-SECOND'))
            for entry in entries:
                if entry['kind'] == 'OperationDefinition':
                    entry['resourceRefs'].append('RES-SECOND')
            path = project / 'analysis/enumeration-test.json'

            def write(cases):
                path.write_text(json.dumps(dict(catalog=entries, cases=cases)), encoding='utf8')

            def cli(command, *args, expected_exit=0):
                result = subprocess.run([sys.executable, '-B', str(ROOT / 'sael.py'), '--project', str(project),
                                         '--format', 'json', command, '--input', 'analysis/enumeration-test.json', *args],
                                        capture_output=True, text=True, encoding='utf8', timeout=60)
                self.assertEqual(result.returncode, expected_exit, result.stderr + result.stdout)
                return json.loads(result.stdout)['data']

            write([])
            ops = sorted(e['id'] for e in entries if e['kind'] == 'OperationDefinition')
            self.assertEqual(len(ops), 10)
            oracles = {'simultaneous_pair': list(combinations_with_replacement(ops, 2)),
                       'ordered_pair': list(product(ops, repeat=2)),
                       'simultaneous_triple': list(combinations_with_replacement(ops, 3))}
            for kind, expected in oracles.items():
                with self.subTest(kind=kind):
                    args = ('--kind', kind, '--all-operations', '--size', '200')
                    page = cli('combination-explore', *args)
                    rows = list(page['rows'])
                    if not page['cursor']['exhausted']:
                        page = cli('combination-explore', *args, '--cursor', json.dumps(page['cursor']))
                        rows.extend(page['rows'])
                    self.assertTrue(page['cursor']['exhausted'])
                    self.assertEqual(page['total'], str(len(expected)))
                    self.assertEqual([tuple(r['value']) for r in rows], expected)
                    self.assertEqual([r['ordinal'] for r in rows], list(map(str, range(len(expected)))))
                    self.assertFalse(page['evaluated'] or page['approved'])
                    unexplored = {row['kind']: row for row in page['scope']['notEnumerated']}
                    self.assertEqual(unexplored['ordered_triple']['count'], 1000)
                    self.assertEqual(unexplored['simultaneous_quad']['count'], 715)
                    self.assertIsNone(unexplored['arity_five_or_more']['count'])

            swapped = deepcopy(case)
            swapped['id'] = 'IC-SWAPPED'
            rel = swapped['relations'][0]
            rel['from'], rel['to'] = rel['to'], rel['from']
            distinct = deepcopy(case)
            distinct['id'] = 'IC-DISTINCT'
            distinct['resourceBindings'].append(dict(label='Q2', resourceRef='RES-SECOND', coordinates={}))
            distinct['occurrences'][1]['resourceLabels'] = ['Q2']
            distinct['resourceRelations'] = [dict(leftLabel='Q', rightLabel='Q2', kind='distinct',
                                                  sourceAnchorRefs=['ANC-REQ-007'])]
            # The source anchor was mapped before constructing this relation.
            distinct['resourceRelations'][0]['sourceAnchorRefs'] = [anchors[0]]
            ordered = deepcopy(case)
            ordered['id'] = 'IC-ORDERED'
            ordered['steps'].append(dict(id='S1', edge=1, domainRef=ordered['domainRef'], stimuli=[]))
            ordered['occurrences'][1]['stepRef'] = 'S1'
            ordered['relations'][0].update(kind='before', minOffset=1, maxOffset=1)
            reverse = deepcopy(ordered)
            reverse['id'] = 'IC-REVERSE'
            a, b = reverse['occurrences']
            a['operationId'], b['operationId'] = b['operationId'], a['operationId']
            write([case, swapped, distinct, ordered, reverse])
            report = cli('combination-check', expected_exit=1)  # duplicate simultaneous candidates
            self.assertFalse(report['catalogErrors'])
            self.assertTrue(all(not row['issues'] and row['semanticKey'] for row in report['cases']), report)
            keys = [row['semanticKey'] for row in report['cases']]
            self.assertEqual(keys[0], keys[1])
            self.assertNotEqual(keys[0], keys[2])
            self.assertNotEqual(keys[3], keys[4])
            self.assertEqual(report['approval'], 'not_reviewed')


if __name__ == '__main__':
    unittest.main()
