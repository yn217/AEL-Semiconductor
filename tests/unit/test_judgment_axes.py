import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import judgment_axes as J


def ai(**kw):
    r = dict(conclusion="仕様漏れの可能性あり", reason="r", evidence=["§4.2"], counterEvidence=["上位仕様"],
             unconfirmed=["禁止条件"], nextAction="確認", rawAnswer="raw", executedAt="2026-12-23T00:00:00Z",
             targetRevision="rev1", source="provider")
    r.update(kw)
    return r


class T(unittest.TestCase):
    def test_axes_independent_and_unknown_kept(self):
        out = J.validate_axes({"specDefinition": "undefined", "rtlCorrespondence": "present"})
        self.assertIsNone(out["result"])
        self.assertEqual(J.axis_display("result", None), {"axis": "result", "text": "未確認", "color": "gray"})

    def test_unrun_cannot_pass(self):
        with self.assertRaises(ValueError):
            J.validate_axes({"executionState": "not_run", "result": "pass"})

    def test_stale_pass_rejected(self):
        with self.assertRaises(ValueError):
            J.validate_axes({"executionState": "run", "result": "pass", "evidenceFreshness": "stale"})

    def test_invalid_value_and_axis(self):
        with self.assertRaises(ValueError):
            J.validate_axes({"result": "ok"})
        with self.assertRaises(ValueError):
            J.validate_axes({"overall": "pass"})

    def test_colors(self):
        self.assertEqual(J.axis_display("result", "pass")["color"], "green")
        self.assertEqual(J.axis_display("result", "fail")["color"], "red")
        self.assertEqual(J.axis_display("humanApproval", "unreviewed")["color"], "gray")
        self.assertEqual(J.axis_display("humanApproval", "on_hold")["color"], "orange")

    def test_ai_judgment_is_purple_unreviewed(self):
        r = J.validate_ai_judgment(ai())
        self.assertEqual((r["color"], r["approvalState"]), ("purple", "unreviewed"))
        self.assertEqual(J.validate_ai_judgment(ai(counterEvidence=[]))["counterEvidence"], [])

    def test_ai_judgment_rejects_missing(self):
        for k in ("reason", "rawAnswer", "targetRevision", "nextAction"):
            with self.assertRaises(ValueError):
                J.validate_ai_judgment(ai(**{k: ""}))
        with self.assertRaises(ValueError):
            J.validate_ai_judgment(ai(evidence=[]))


if __name__ == "__main__":
    unittest.main()
