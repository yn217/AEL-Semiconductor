import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from sael.core.usability_eval import FIFO_TASK, TIME_PARTS
from sael.core.usability_observations import analyze


def study():
    def key(p, c):
        return dict(participantId=p, taskId=FIFO_TASK["id"], condition=c)
    timing = dict.fromkeys(TIME_PARTS, 0)
    timing.update(reading=3, judgment=2, total=5)
    return dict(measurementType="synthetic", context=dict(fixtureDigest="abc", guiBuild="build1",
                taskVersion="v1", scorer="review1"), tasks=[copy.deepcopy(FIFO_TASK)],
                assignments=[key("P01", "A"), key("P01", "B"), key("P02", "A")],
                attempts=[dict(**key("P01", "A"), status="COMPLETED", decision="HOLD",
                               evidence_viewed=True, time=timing),
                          dict(**key("P01", "B"), status="COMPLETED", decision="APPROVE_AI_CLAIM",
                               evidence_viewed=False, time=timing)],
                events=[dict(**key("P01", "A"), kind="click", amount=2)],
                comparison=dict(baseline="A", candidate="B"))


class UsabilityObservations(unittest.TestCase):
    def test_findings_require_target_and_observed_retest_on_new_build(self):
        data = study()
        finding = dict(id='F1', taskId=FIFO_TASK['id'], step='compare', category='missing-information',
                       severity='major', reproduction='Open comparison', expected='Show evidence',
                       actual='Evidence hidden', evidenceRef='E1', improvement='Show evidence panel',
                       retestCondition='Repeat comparison', retest=dict(guiBuild='build2', result='PASS',
                       evidenceDigest='a'*64, reviewRef='R1'))
        data['findings'] = [finding]
        self.assertEqual(analyze(data)['findings'][0]['status'], 'RETEST_REQUIRED')
        data['measurementType'] = 'observed'
        self.assertEqual(analyze(data)['findings'][0]['status'], 'RETEST_REPORTED_PASS')
        finding['retest']['guiBuild'] = 'build1'
        self.assertEqual(analyze(data)['findings'][0]['status'], 'RETEST_REQUIRED')
        finding['taskId'] = 'unknown'
        with self.assertRaises(ValueError):
            analyze(data)

    def test_design_checks_counterbalance_and_equivalent_fixtures(self):
        data = study()
        data['design'] = dict(baseline='A', candidate='B', equivalenceReview='review1',
            participants=[dict(participantId=p, experience='novice', input='keyboard',
                               layout='horizontal', assistance='human-first') for p in ('P01', 'P02')],
            sessions=[dict(**row, position=i + 1, fixtureId=f'fixture{i}', equivalenceGroup='fifo')
                      for i, row in enumerate(data['assignments'][:2])])
        design = analyze(data)['studyDesign']
        self.assertEqual(design['orderCounts'], {'AB': 1})
        self.assertEqual(design['problems'], {'missingSession': 1})
        self.assertNotIn('P01', json.dumps(design))
        data['design']['sessions'][1]['fixtureId'] = 'fixture0'
        self.assertEqual(analyze(data)['studyDesign']['problems']['fixtureEquivalenceUnconfirmed'], 1)
        data['design']['sessions'][1]['position'] = 1
        with self.assertRaises(ValueError):
            analyze(data)

    def test_late_completion_is_not_scored_as_completed(self):
        data = study()
        limit = data['tasks'][0]['time_limit_s']
        data['attempts'][0]['time'].update(reading=limit, judgment=1, total=limit + 1)
        report = analyze(data)
        self.assertEqual(report['groups'][0]['statuses']['TIMEOUT'], 1)
        self.assertEqual(report['pairedTimeComparison']['paired_tasks'], 0)
        self.assertEqual(data['attempts'][0]['status'], 'COMPLETED')

    def test_gaze_aggregation_consent_and_calibration(self):
        data = study()
        key = dict(data["assignments"][0])
        gaze = dict(**key, consent=True, withdrawn=False, durationMs=1000,
                    calibration=dict(status="VALID", errorDegrees=0.5),
                    fixations=[dict(aoi="target", startMs=0, endMs=200),
                               dict(aoi="evidence", startMs=250, endMs=500),
                               dict(aoi="target", startMs=600, endMs=800)])
        data["gaze"] = [gaze, dict(**data["assignments"][1], consent=False, withdrawn=False)]
        report = analyze(data)
        a, b = report["gaze"]
        self.assertEqual(a["statuses"], {"VALID": 1, "MISSING": 1})
        self.assertEqual((a["missingMs"], a["transitions"], a["aoi"]["target"]["revisits"]), (350, 2, 1))
        self.assertEqual(b["statuses"], {"excluded": 1})
        self.assertNotIn("P01", json.dumps(report))
        gaze["calibration"]["status"] = "FAILED"
        self.assertEqual(analyze(data)["gaze"][0]["statuses"], {"FAILED": 1, "MISSING": 1})
        gaze["fixations"][1]["startMs"] = 100
        with self.assertRaises(ValueError):
            analyze(data)

    def test_scoring_missing_and_comparison(self):
        report = analyze(study())
        self.assertEqual(report["measurementType"], "synthetic")
        a, b = report["groups"]
        self.assertEqual((a["assigned"], a["not_run"], a["accuracy"]), (2, 1, .5))
        self.assertEqual(a["operations"]["click"], 2)
        self.assertIsNone(b["operations"])
        self.assertEqual(b["critical_rate"], 1)
        self.assertEqual(report["pairedTimeComparison"]["paired_tasks"], 1)
        self.assertEqual(report["pairedTimeComparison"]["unmeasuredOrIncompleteAttempts"], 1)
        self.assertNotIn("P01", json.dumps(report))

    def test_quality_comparison_requires_observed_balanced_complete_evidence(self):
        data = study()
        self.assertEqual(analyze(data)["qualityComparison"]["outcome"], "NOT_EVALUABLE")
        data["measurementType"] = "observed"
        self.assertEqual(analyze(data)["qualityComparison"]["unpairedAssignments"], 1)
        data["assignments"].pop()
        result = analyze(data)["qualityComparison"]
        self.assertEqual(result["outcome"], "QUALITY_REGRESSION_OR_CRITICAL_ERROR")
        data["attempts"][1].update(decision="HOLD", evidence_viewed=True)
        self.assertEqual(analyze(data)["qualityComparison"]["outcome"], "NO_REGRESSION_OBSERVED")
        del data["attempts"][1]["evidence_viewed"]
        self.assertEqual(analyze(data)["qualityComparison"]["outcome"], "NOT_EVALUABLE")

    def test_sensitive_or_unknown_fields_rejected(self):
        for field in ("input_text", "password", "payload", "keystrokes"):
            data = study()
            data["events"][0][field] = "sensitive"
            with self.assertRaises(ValueError):
                analyze(data)
        data = study()
        data["assignments"][0]["participantId"] = "person@example.com"
        with self.assertRaises(ValueError):
            analyze(data)

    def test_invalid_records_rejected(self):
        data = study()
        data["attempts"].append(data["attempts"][0])
        with self.assertRaises(ValueError):
            analyze(data)
        data = study()
        data["attempts"][0]["time"]["total"] = 9
        with self.assertRaises(ValueError):
            analyze(data)
        data = study()
        data["events"][0]["amount"] = float("nan")
        with self.assertRaises(ValueError):
            analyze(data)

    def test_cli_stdin_and_private_errors(self):
        command = [sys.executable, "-B", str(ROOT / "tools/gui_usability_report.py"), "-"]
        ok = subprocess.run(command, input=json.dumps(study()), capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["measurementType"], "synthetic")
        bad = subprocess.run(command, input='{"password":"sensitive"}', capture_output=True, text=True)
        self.assertEqual(bad.returncode, 1)
        self.assertNotIn("sensitive", bad.stderr)


if __name__ == "__main__":
    unittest.main()
