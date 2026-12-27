"""OPC-AT-06/07/10: isolated discovery, jump targets, and separated status axes.

Runs against copies of the sync_fifo interaction preview. The canonical file is only read
and its digest is compared before and after, so a pass cannot come from editing the source.
"""
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import hashlib
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from interaction_preview import case_status, gap_candidates, interaction_page

PREVIEW = ROOT / 'examples/sync_fifo/analysis/interaction-preview.json'
ANCHOR = 'ANC-OPC'
ARTIFACT = 'rtl/sync_fifo.sv'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def anchored_model(root, *, resolved=True):
    records = {ANCHOR: dict(kind='Anchor', artifact=ARTIFACT)} if resolved else {}
    return SimpleNamespace(
        root=root, profile='default', snapshot_id='S', records=records,
        resolved={ANCHOR} if resolved else set(), anchor_spans={ANCHOR: dict(start=1, end=4)} if resolved else {},
        by_kind={}, reviews={}, valid_traces=set(), runs={},
        preview_link_lock=Lock(), preview_link_index=({}, {}, OrderedDict()))


def write_isolated(folder, data):
    (Path(folder) / 'analysis').mkdir()
    path = Path(folder) / 'analysis/interaction-preview.json'
    path.write_text(json.dumps(data), encoding='utf8')
    return path


def status_model(*, requirement=True, trace=True, approval=None, run=None, run_state='current'):
    reqs = [dict(id='REQ-1', sourceAnchors=[ANCHOR] if requirement else [])]
    traces = [dict(id='T-1', relation='verified_by', **{'from': dict(id='REQ-1')}, to=dict(id='PAT-1'),
                   scope=['default'])] if trace else []
    runs = [dict(id='R-1', profileId='default', provenance='simulation',
                 results=[dict(patternId='PAT-1', checkpointId='CP', status=run)])] if run else []
    return SimpleNamespace(
        profile='default', snapshot_id='S', records={ANCHOR: dict(kind='Anchor', artifact=ARTIFACT)},
        resolved={ANCHOR}, anchor_spans={ANCHOR: dict(start=1, end=2)},
        by_kind=dict(Requirement=reqs, Trace=traces, VerificationPattern=[dict(id='PAT-1')], EvidenceRun=runs),
        reviews={'T-1': dict(decision=approval)} if approval else {}, valid_traces={'T-1'},
        runs={'R-1': run_state})


def stated_case(value='7'):
    data = json.loads(PREVIEW.read_text(encoding='utf8'))
    case = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-01')
    for e in case['expectations']:
        e['sourceAnchorRefs'] = [ANCHOR]
    case['expectations'][0]['value'] = value
    return case


class Opc06DiscoveryTest(unittest.TestCase):
    def test_undefined_and_priority_conflict_are_found_in_isolated_copy_only(self):
        canonical = digest(PREVIEW)
        data = json.loads(PREVIEW.read_text(encoding='utf8'))
        for case in data['cases']:
            for e in case['expectations']:
                e['sourceAnchorRefs'] = [ANCHOR]
        undefined = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-01')
        undefined['expectations'][0]['value'] = ''
        conflict = next(c for c in data['cases'] if c['id'] == 'OPC-FIFO-02')
        first = conflict['expectations'][0]
        conflict['expectations'].append(dict(first, id='E-CONFLICT', value='9' if first['value'] != '9' else '8'))
        with TemporaryDirectory() as folder:
            path = write_isolated(folder, data)
            before = digest(path)
            model = anchored_model(Path(folder).resolve())
            records = gap_candidates(model)
            page = interaction_page(model, case_id='OPC-FIFO-02')
            self.assertEqual(digest(path), before)
        self.assertEqual(digest(PREVIEW), canonical)
        found = {(r['caseRefs'][0], r['group']) for r in records}
        self.assertIn(('OPC-FIFO-01', 'undefined'), found)
        self.assertIn(('OPC-FIFO-02', 'conflict'), found)
        self.assertNotIn(('OPC-FIFO-01', 'conflict'), found)
        self.assertTrue(all(r['priorityBasis'] is None for r in records))
        self.assertIn('conflicting_literals', {d['code'] for d in page['diagnostics']})
        self.assertFalse(page['behaviorVerified'])

    def test_candidates_are_not_approvals_and_leave_plan_and_execution_untouched(self):
        case = stated_case(value='')
        model = status_model(approval=None, run='pass')
        before = case_status(model, case)
        self.assertEqual(before['plan']['state'], 'planned_candidate')
        self.assertEqual(before['plan']['patternIds'], [])
        self.assertEqual(before['execution']['state'], 'not_run')
        with TemporaryDirectory() as folder:
            write_isolated(folder, dict(json.loads(PREVIEW.read_text(encoding='utf8')), cases=[case]))
            candidates = gap_candidates(anchored_model(Path(folder).resolve()))
        self.assertEqual([r['group'] for r in candidates], ['undefined'])
        self.assertTrue(all(r['reviewState'] == 'candidate' and r['disposition'] == 'open' for r in candidates))
        self.assertEqual(case_status(model, case), before)


class Opc07JumpTest(unittest.TestCase):
    def test_expectation_cell_resolves_to_artifact_span_for_its_anchor(self):
        case = stated_case()
        with TemporaryDirectory() as folder:
            write_isolated(folder, dict(json.loads(PREVIEW.read_text(encoding='utf8')), cases=[case]))
            page = interaction_page(anchored_model(Path(folder).resolve()), case_id='OPC-FIFO-01')
        self.assertEqual(page['anchors'][ANCHOR], dict(artifact=ARTIFACT, span=dict(start=1, end=4)))
        self.assertIn(ANCHOR, page['relatedLinks'])
        self.assertEqual(page['relatedLinks'][ANCHOR], dict(items=[], total=0))

    def test_unresolved_anchor_gives_no_jump_target_and_stays_a_gap(self):
        case = stated_case()
        with TemporaryDirectory() as folder:
            write_isolated(folder, dict(json.loads(PREVIEW.read_text(encoding='utf8')), cases=[case]))
            model = anchored_model(Path(folder).resolve(), resolved=False)
            page = interaction_page(model, case_id='OPC-FIFO-01')
            status = case_status(model, case)
        self.assertNotIn(ANCHOR, page['anchors'])
        self.assertEqual(status['specification']['state'], 'gap')
        self.assertIn('unresolved_basis', status['specification']['codes'])

    def test_candidate_trace_is_shown_as_candidate_not_planned_pattern(self):
        case = stated_case()
        candidate = case_status(status_model(approval=None), case)['plan']
        approved = case_status(status_model(approval='approved'), case)['plan']
        self.assertEqual(candidate['state'], 'planned_candidate')
        self.assertEqual((candidate['candidatePatternIds'], candidate['patternIds']), (['PAT-1'], []))
        self.assertEqual(approved['state'], 'planned')
        self.assertEqual((approved['patternIds'], approved['candidatePatternIds']), (['PAT-1'], []))


class Opc10SeparationTest(unittest.TestCase):
    def test_not_run_stale_fail_spec_gap_and_missing_plan_are_distinct(self):
        cases = dict(
            spec_gap=(stated_case(value=''), status_model(requirement=True, approval='approved', run='pass')),
            unplanned=(stated_case(), status_model(trace=False)),
            no_requirement=(stated_case(), status_model(requirement=False, trace=False)),
            not_run=(stated_case(), status_model(approval='approved')),
            stale=(stated_case(), status_model(approval='approved', run='pass', run_state='stale')),
            fail=(stated_case(), status_model(approval='approved', run='fail')))
        got = {name: case_status(model, case) for name, (case, model) in cases.items()}
        self.assertEqual(got['spec_gap']['specification']['state'], 'gap')
        self.assertEqual(got['spec_gap']['specification']['groups'], ['undefined'])
        self.assertEqual(got['unplanned']['plan']['state'], 'unplanned')
        self.assertEqual(got['no_requirement']['plan']['state'], 'no_requirement')
        self.assertEqual(got['not_run']['execution']['state'], 'not_run')
        self.assertEqual(got['stale']['execution']['state'], 'stale')
        self.assertEqual(got['fail']['execution']['state'], 'fail')
        self.assertEqual(got['fail']['specification']['state'], 'stated')
        self.assertEqual(got['spec_gap']['execution']['state'], 'pass')
        states = {name: (s['specification']['state'], s['plan']['state'], s['execution']['state'])
                  for name, s in got.items()}
        self.assertEqual(len(set(states.values())), len(states))
        for status in got.values():
            self.assertFalse(status['behaviorVerified'])

    def test_page_filters_execution_without_mixing_spec_gaps(self):
        base = json.loads(PREVIEW.read_text(encoding='utf8'))
        cases = [stated_case(value=''), stated_case()]
        cases[1]['id'] = 'OPC-AT10-B'
        with TemporaryDirectory() as folder:
            write_isolated(folder, dict(base, cases=cases))
            model = anchored_model(Path(folder).resolve())
            model.by_kind = dict(Requirement=[dict(id='REQ-1', sourceAnchors=[ANCHOR])],
                                 Trace=[dict(id='T-1', relation='verified_by', **{'from': dict(id='REQ-1')},
                                             to=dict(id='PAT-1'), scope=['default'])],
                                 VerificationPattern=[dict(id='PAT-1')],
                                 EvidenceRun=[dict(id='R-1', profileId='default', provenance='simulation',
                                                   results=[dict(patternId='PAT-1', checkpointId='CP', status='fail')])])
            model.reviews = {'T-1': dict(decision='approved')}
            model.valid_traces = {'T-1'}
            model.runs = {'R-1': 'current'}
            failing = interaction_page(model, size=10, execution='fail')
            gaps = interaction_page(model, size=10, gaps_only=True)
        self.assertEqual(sorted(c['id'] for c in failing['cases']), ['OPC-AT10-B', 'OPC-FIFO-01'])
        by_id = {c['id']: c for c in failing['cases']}
        self.assertEqual(by_id['OPC-FIFO-01']['status']['specification'], 'gap')
        self.assertEqual(by_id['OPC-AT10-B']['status']['specification'], 'stated')
        self.assertEqual([c['id'] for c in gaps['cases']], ['OPC-FIFO-01'])


if __name__ == '__main__':
    unittest.main()
