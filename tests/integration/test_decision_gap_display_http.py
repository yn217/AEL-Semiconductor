"""Exercise missing and conflicting rules through the decision preview API."""
import copy
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import serve


class DecisionGapDisplayHttpTest(unittest.TestCase):
    def test_removed_rule_and_unjustified_priority(self):
        with TemporaryDirectory() as temporary:
            project = Path(temporary) / 'project'
            shutil.copytree(ROOT / 'examples/sync_fifo', project,
                            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            path = project / 'analysis/decision-table-preview.json'
            anchor = 'ANC-SPEC-005'

            def rule(name, partition, value, priority=None):
                return dict(id=name, selector={'A': [partition]},
                            expectations={'O': dict(kind='literal', value=dict(type='integer', value=value),
                                                    sourceAnchorRefs=[anchor])},
                            priority=priority, priorityAnchorRefs=[], sourceAnchorRefs=[anchor])

            base = dict(id='DT-GAP', title='Gap fixture', profileId='default',
                        axes=[dict(id='A', partitions=[dict(id='0'), dict(id='1')])],
                        outputs=[dict(id='O')], rules=[rule('R0', '0', '0'), rule('R1', '1', '1')])
            path.write_text(json.dumps(base), 'utf8')
            with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
                server.project = project
                server.state = state = serve.State(server)
                model = state.refresh()
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                origin = f'http://127.0.0.1:{server.server_port}'

                def request(route, body=None):
                    headers = {'X-SAEL-Session': state.token}
                    if body is not None:
                        headers.update({'Origin': origin, 'Content-Type': 'application/json',
                                        'X-SAEL-Confirm': 'yes'})
                    req = Request(origin + route, headers=headers,
                                  data=json.dumps(body).encode() if body is not None else None)
                    with urlopen(req, timeout=20) as response:
                        return json.load(response)

                def approve(name):
                    ctx = request('/api/v1/decision-rule-review?' +
                                  urlencode(dict(snapshot=model.snapshot_id, rule=name)))
                    request('/api/v1/decision-rule-review', dict(snapshotId=model.snapshot_id,
                        previewDigest=ctx['previewDigest'], draftRevision=0, ruleId=name, revision=0,
                        decision='approved', reviewer='fixture', reason='fixture review'))

                def cells():
                    page = request('/api/v1/decision-preview?' +
                                   urlencode(dict(snapshot=model.snapshot_id, start=0, size=2)))
                    return [r['cells'][0] for r in page['rows']]

                try:
                    approve('R0')
                    approve('R1')
                    self.assertEqual([c['specificationState'] for c in cells()], ['defined', 'defined'])
                    removed = copy.deepcopy(base)
                    removed['rules'].pop()
                    path.write_text(json.dumps(removed), 'utf8')
                    approve('R0')
                    missing = cells()[1]
                    self.assertEqual((missing['specificationState'], missing['matchedRuleIds']), ('unknown', []))
                    conflicting = copy.deepcopy(base)
                    conflicting['rules'].append(rule('R2', '0', '9', priority=99))
                    conflicting['rules'][0]['priority'] = 0
                    path.write_text(json.dumps(conflicting), 'utf8')
                    for name in ('R0', 'R1', 'R2'):
                        approve(name)
                    conflict = cells()[0]
                    self.assertEqual(conflict['specificationState'], 'conflict')
                    self.assertEqual(conflict['gapKind'], 'conflict')
                    self.assertEqual(set(conflict['matchedRuleIds']), {'R0', 'R2'})
                finally:
                    server.shutdown()
                    thread.join(timeout=5)


if __name__ == '__main__':
    unittest.main()
