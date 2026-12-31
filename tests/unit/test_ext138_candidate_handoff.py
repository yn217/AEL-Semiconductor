"""EXT-138 pinned policy and isolated deterministic check handoff."""
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from sael.analysis.change_scope import build_manifest, file_version
from sael.core.candidate_check_handoff import prepare_handoff, check_handoff


class CandidateHandoffTest(unittest.TestCase):
    def test_router_rejects_serialized_or_missing_handoff(self):
        import json
        from sael.ai.task_router import check_generated_edit
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'rtl.sv').write_text('old', encoding='utf8')
            handoff = self.setup_project(root)
            changes = [dict(path='rtl.sv', op='write', content='new')]
            for value in (None, json.loads(json.dumps(handoff))):
                out = check_generated_edit(root, changes, trusted_handoff=value, current_base='base')
                self.assertEqual((out['status'], out['reason']), ('blocked', 'invalid_handoff'))

    def setup_project(self, root, path='rtl.sv', checks=None):
        scope = build_manifest('base', [dict(path=path, version=file_version(root, path))])
        policy = dict(protectedPaths=['checks'], checks=checks or [dict(id='sael-check', required=True)])
        return prepare_handoff(root, scope, policy, current_base='base')

    def test_results_required_checks_and_no_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'rtl.sv').write_text('old', encoding='utf8')
            handoff = self.setup_project(root, checks=[dict(id='sael-check', required=True),
                                                      dict(id='formal', required=True)])
            run = dict(status='needs_review', sourceModified=False, candidateTreeDigest='new',
                       check=dict(checkId='sael-check', status='pass', checkerVersion='v1'))
            with patch('sael.core.ai_change_gate.gate_candidate', return_value=run) as gate:
                out = check_handoff(root, dict(changes=[dict(path='rtl.sv', op='write', content='new')]),
                                    handoff, current_base='base')
            self.assertEqual(out['status'], 'incomplete')
            self.assertEqual([c['status'] for c in out['checks']], ['pass', 'not_run'])
            self.assertFalse(out['eligible'] or out['applied'])
            self.assertEqual((root / 'rtl.sv').read_text(encoding='utf8'), 'old')
            gate.assert_called_once()

    def test_stale_scope_and_protected_paths_never_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'checks').mkdir()
            (root / 'checks/a').write_text('old', encoding='utf8')
            handoff = self.setup_project(root, path='checks/a')
            proposal = dict(changes=[dict(path='checks/a', op='write', content='new')])
            with patch('sael.core.ai_change_gate.gate_candidate') as gate:
                self.assertEqual(check_handoff(root, proposal, handoff, current_base='base')['status'], 'blocked')
                (root / 'extra').write_text('changed', encoding='utf8')
                self.assertEqual(check_handoff(root, proposal, handoff, current_base='base')['status'], 'stale')
                gate.assert_not_called()

    def test_failed_and_unrun_are_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'rtl.sv').write_text('old', encoding='utf8')
            handoff = self.setup_project(root)
            proposal = dict(changes=[dict(path='rtl.sv', op='write', content='new')])
            for gate_status, check_status, expected in [('blocked', 'fail', 'blocked'),
                    ('incomplete', 'timeout', 'incomplete'), ('needs_review', 'pass', 'needs_review')]:
                run = dict(status=gate_status, sourceModified=False, candidateTreeDigest='new',
                           check=dict(checkId='sael-check', status=check_status, checkerVersion='v1'))
                with patch('sael.core.ai_change_gate.gate_candidate', return_value=run):
                    self.assertEqual(check_handoff(root, proposal, handoff, current_base='base')['status'], expected)

    def test_real_fifo_copy_runs_existing_check(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            project = shutil.copytree(root / 'examples/sync_fifo', Path(tmp) / 'fifo',
                                      ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
            path = 'README.md'
            handoff = self.setup_project(project, path=path)
            old = (project / path).read_text(encoding='utf8')
            out = check_handoff(project, dict(changes=[dict(path=path, op='write', content=old + '\n// candidate\n')]),
                                handoff, current_base='base')
            self.assertEqual(out['status'], 'needs_review')
            self.assertEqual(out['checks'][0]['status'], 'pass')
            self.assertEqual((project / path).read_text(encoding='utf8'), old)
