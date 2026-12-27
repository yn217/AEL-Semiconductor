import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("gui_quality_report_tool",
    Path(__file__).resolve().parents[1] / "tools" / "gui_quality_report.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class QualityReportTest(unittest.TestCase):
    def test_invalid_mapping_groups_block_report(self):
        obligation = {k: 'x' for k in tool.gate.OBLIGATION_FIELDS}
        obligation.update(obligationId='O1', severity='critical')
        record = dict(legacyId='L1', sourcePath='viewer', legacyBehavior='select', mappingKind='1:1',
                      migrationStrategy='adapter', risk='low', owner='dev', status='VERIFIED',
                      evidenceDigest='a'*64, targetSpecId='S1', targetComponentId='C1', testIds=['T1'])
        result = tool.report(dict(commitSha='abc', obligations=[obligation], migration=[record],
                                  legacyUniverse=['L1'], mappingGroups=[dict(legacyIds=['L1'], targetIds=['C2'])]))
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertTrue(any('target components' in p for p in result['problems']))

    def test_empty_evidence_cannot_pass(self):
        self.assertEqual(tool.report({})["status"], "BLOCKED")

    def test_explicit_paired_observations_are_reported_and_invalid_rows_block(self):
        obligation = {key: "x" for key in tool.gate.OBLIGATION_FIELDS}
        obligation.update(obligationId="O1", severity="critical")
        task = dict(tool.usability.FIFO_TASK)
        rows = [{"participantId": "P1", "taskId": task["id"], "condition": c, "value": v}
                for c, v in (("A", 10), ("B", 8))]
        data = dict(commitSha="a" * 40, obligations=[obligation], tasks=[task], pairedObservations=rows)
        result = tool.report(data)
        self.assertEqual(result["usability"]["pairedComparison"]["participant_mean_differences"]["median"], -2)
        for invalid in (rows + [rows[0]], [dict(rows[0], taskId="unknown")],
                        [dict(rows[0], condition="unknown")], [dict(rows[0], value=float("nan"))]):
            blocked = tool.report(dict(data, pairedObservations=invalid))
            self.assertEqual(blocked["status"], "BLOCKED")
            self.assertTrue(any(p.startswith("Usability paired observations:") for p in blocked["problems"]))
