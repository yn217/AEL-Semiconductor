from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import eda_adapter


CTX = dict(scope="top", mode="m", corner="ss", domain="clk", conditionsDigest="d")


class Model:
    profile = "default"
    records = {"REQ-1": dict(kind="Requirement", id="REQ-1", edaConstraints=[
        dict(metric="fmax", profiles=["default"], unit="ns", operator="<=", value=2, **CTX),
        dict(metric="power", profiles=["default"], unit="mW", operator="<=", value=2, **CTX)])}
    by_kind = {"EvidenceRun": [dict(id="EV-1", runId="r1", profileId="default", tool=dict(name="sta", version="2"),
        edaMeasurements=[dict(requirementId="REQ-1", metric="fmax", value=1.0, unit="ns", scope="top",
                              mode="m", corner="ss", domain="clk", conditionsDigest="d", method="measured",
                              sourceLine=2, artifactId="ART-1")])],
               "Requirement": []}
    runs = {"EV-1": "current"}


class T(unittest.TestCase):
    def test_read_only_capability(self):
        self.assertTrue(eda_adapter.CAPABILITY["readOnly"])

    def test_execution_refused_without_approval(self):
        for req in (None, {}, {"runnerId": "x"}):
            with self.assertRaises(PermissionError):
                eda_adapter.authorize_execution(req)
        with self.assertRaises(PermissionError):
            eda_adapter.authorize_execution({"runnerId": "x", "shell": "rm"}, {"x"})
        with self.assertRaises(PermissionError):
            eda_adapter.authorize_execution({"runnerId": "x", "env": {}}, {"x"})
        self.assertEqual(eda_adapter.authorize_execution({"runnerId": "x"}, {"x"}), "x")

    def test_summary_never_passes_requirement(self):
        Model.by_kind["Requirement"] = [Model.records["REQ-1"]]
        s = eda_adapter.summary(Model, "REQ-1")
        self.assertEqual(s["requirementStatus"], "unknown")
        self.assertEqual(s["acquiredMetrics"], ["fmax"])
        self.assertEqual(s["missingMetrics"], ["power"])
        self.assertEqual(s["metrics"][0]["original"], dict(value=1.0, unit="ns"))
        self.assertEqual(s["metrics"][0]["tool"]["version"], "2")

    def test_unknown_requirement(self):
        with self.assertRaises(ValueError):
            eda_adapter.summary(Model, "NOPE")


if __name__ == "__main__":
    unittest.main()
