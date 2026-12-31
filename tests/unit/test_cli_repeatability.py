import importlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
cli = importlib.import_module('sael.cli.main')
loader = importlib.import_module('sael.source.model_loader')


class CliRepeatabilityTests(unittest.TestCase):
    def test_rule_filter_cannot_hide_blocking_exit(self):
        diagnostic = dict(ruleId='REF-001', severity='error', entityId='R', message='missing', blocking=True)
        model = SimpleNamespace(profile='p', snapshot_id='s', complete=True, diagnostics=[diagnostic], fatal=False)
        with patch.object(cli, 'project_dir', return_value=ROOT), patch.object(loader, 'load', return_value=model):
            result, code = cli.execute(cli.parse(['check', '--rule', 'HIER-001']))
        self.assertEqual(result['diagnostics'], [])
        self.assertEqual(code, 1)

    def test_rule_filter_cannot_hide_rebuild_difference(self):
        diagnostic = dict(ruleId='REF-001', severity='error', entityId='R', message='missing', blocking=True)
        first = SimpleNamespace(profile='p', snapshot_id='s', complete=True, diagnostics=[], fatal=False)
        second = SimpleNamespace(profile='p', snapshot_id='s', complete=True, diagnostics=[diagnostic], fatal=False)
        with patch.object(cli, 'project_dir', return_value=ROOT), patch.object(loader, 'load', side_effect=[first, second]):
            result, code = cli.execute(cli.parse(['check', '--rule', 'HIER-001', '--verify-repeatability']))
        self.assertEqual(result['diagnostics'], [])
        self.assertFalse(result['repeatability']['matched'])
        self.assertEqual(code, 2)

    def test_full_rebuild_matches_and_preserves_check_exit(self):
        with tempfile.TemporaryDirectory() as folder:
            project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(folder) / 'fifo')
            output, errors = io.StringIO(), io.StringIO()
            with redirect_stdout(output), redirect_stderr(errors):
                code = cli.main(['--project', str(project), '--format', 'json',
                                 'check', '--strict', '--verify-repeatability'])
            result = json.loads(output.getvalue())
            self.assertEqual(code, 1, errors.getvalue())
            self.assertTrue(result['repeatability']['matched'])
            self.assertEqual(result['repeatability']['firstDigest'], result['repeatability']['rebuildDigest'])

    def test_mismatch_is_a_ci_error(self):
        first = SimpleNamespace(profile='p', snapshot_id='s1', complete=True, diagnostics=[], fatal=False)
        second = SimpleNamespace(profile='p', snapshot_id='s2', complete=True, diagnostics=[], fatal=False)
        with patch.object(cli, 'project_dir', return_value=ROOT), patch.object(loader, 'load', side_effect=[first, second]) as load:
            result, code = cli.execute(cli.parse(['check', '--verify-repeatability']))
        self.assertEqual(code, 2)
        self.assertFalse(result['repeatability']['matched'])
        self.assertTrue(load.call_args.kwargs['full'])
