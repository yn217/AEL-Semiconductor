import sys
import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_adapters import register_reports
from sael.verification.uvm_report import normalize_report, summary_counts


LOG = '''UVM_INFO file.sv(2) @ 0: reporter [TEST] started
--- UVM Report Summary ---
** Report counts by severity
UVM_INFO : 12
UVM_WARNING : 2
UVM_ERROR : 0
UVM_FATAL : 0
'''


def report(**changes):
    return dict(dict(kind='uvm', snapshotId='S', profileId='P', runId='R', runState='completed',
                     tool='sim', provenance='tool', log=LOG), **changes)


class UvmReportTest(unittest.TestCase):
    def test_cli_previews_project_scoped_report_without_writing(self):
        import sael
        import model_loader
        with TemporaryDirectory() as folder:
            root = Path(folder) / 'project'
            reply, code = sael.execute(sael.parse(['init', '--root', str(root)]))
            self.assertEqual(code, 0, reply)
            model = model_loader.load(root)
            path = root / 'captured.json'
            path.write_text(json.dumps(report(snapshotId=model.snapshot_id, profileId=model.profile)), encoding='utf8')
            before = path.read_bytes()
            result, code = sael.execute(sael.parse(['--project', str(root), 'evidence', 'normalize', 'captured.json']))
            self.assertEqual(code, 0, result)
            self.assertEqual(result['registered']['uvm'][0]['runId'], 'R')
            self.assertEqual(path.read_bytes(), before)

    def test_normalization_keeps_log_counts_separate_from_checker_result(self):
        result = register_reports([report(), report(runId='R2', log=LOG.replace('UVM_ERROR : 0', 'UVM_ERROR : 3'))], 'S', 'P')
        first, second = result['registered']['uvm']
        self.assertEqual(first['severityCounts']['UVM_WARNING'], 2)
        self.assertEqual((first['checkerResult'], first['verified'], first['reportedError']), ('unknown', False, False))
        self.assertTrue(second['reportedError'])
        self.assertEqual(second['checkerResult'], 'unknown')

    def test_incomplete_ambiguous_or_wrong_scope_is_never_a_pass(self):
        self.assertIsNone(summary_counts('UVM_ERROR : 0'))
        self.assertIsNone(normalize_report(report(log='--- UVM Report Summary ---'), 'S', 'P')['severityCounts'])
        for item in (report(profileId='other'), report(snapshotId='old'), report(log=LOG + LOG),
                     report(log=LOG + 'UVM_ERROR : 0\n'), report(runState='pass')):
            with self.assertRaises(ValueError):
                normalize_report(item, 'S', 'P')


if __name__ == '__main__':
    unittest.main()
