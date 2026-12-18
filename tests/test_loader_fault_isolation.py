"""AT-013 / AT-017 (REM-008): each loader fault alone, against a control of the same fixture.

Every case copies examples/sync_fifo, applies exactly one fault and runs the
real ``sael check`` entry point. The fault must add its own blocking rule to
what the unmodified copy already reports, and must not be hidden by another
rule (a pattern that fails the schema still reports VP-001).
"""
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import sael

PATTERN = "patterns/VP-FIFO-003-01.json"


def edit(path, change):
    obj = json.loads(path.read_text(encoding="utf8"))
    change(obj)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf8")


class LoaderFaultIsolation(unittest.TestCase):
    def check(self, fault=None, *, strict=False):
        with tempfile.TemporaryDirectory() as folder:
            root = shutil.copytree(ROOT / "examples/sync_fifo", Path(folder) / "fifo")
            if fault:
                fault(root / ".sael")
            out, err = io.StringIO(), io.StringIO()
            args = ["--project", str(root), "--format", "json", "check"] + (["--strict"] if strict else [])
            with redirect_stdout(out), redirect_stderr(err):
                code = sael.main(args)
            result = json.loads(out.getvalue())
        blocking = {(d["ruleId"], d["entityId"]) for d in result["diagnostics"] if d["blocking"]}
        return code, blocking

    def added(self, fault, *, strict):
        control_code, control = self.check(strict=strict)
        code, blocking = self.check(fault, strict=strict)
        self.assertFalse(control & {("VP-001", "VP-FIFO-003-01")}, control)
        return control_code, code, blocking - control

    def test_control_has_none_of_the_fault_rules(self):
        for strict in (False, True):
            _, blocking = self.check(strict=strict)
            rules = {rule for rule, _ in blocking}
            self.assertFalse(rules & {"VP-001", "ID-001", "TRC-002", "HIER-001", "SCH-001"}, blocking)

    def test_removed_expectation_or_observable_reports_vp_001(self):
        faults = {
            "no checkpoints": lambda o: o.__setitem__("expected", []),
            "expected list deleted": lambda o: o.pop("expected"),
            "expected result deleted": lambda o: o["expected"][1].pop("expected"),
            "observables deleted": lambda o: o["expected"][0].pop("observables"),
            "observables emptied": lambda o: o["expected"][2].__setitem__("observables", []),
        }
        for name, change in faults.items():
            for strict in (False, True):
                with self.subTest(name, strict=strict):
                    _, code, added = self.added(lambda side: edit(side / PATTERN, change), strict=strict)
                    self.assertNotEqual(code, 0)
                    self.assertIn(("VP-001", "VP-FIFO-003-01"), added)
                    # The rejected pattern also leaves its traces dangling (REF-001).
                    self.assertLessEqual({rule for rule, _ in added}, {"VP-001", "SCH-001", "REF-001"}, added)

    def test_duplicate_id_bad_relation_and_containment_cycle_fail_strict(self):
        faults = {
            "ID-001": (lambda side: shutil.copy(side / "requirements/REQ-FIFO-006.json", side / "duplicate.json"),
                       ("ID-001", "REQ-FIFO-006"), {"ID-001", "REF-001"}),
            # implemented_by -> refines: a valid relation name with the wrong endpoint types.
            "TRC-002": (lambda side: edit(side / "traces/TR-RTL-003-C.json",
                                          lambda o: o.__setitem__("relation", "refines")),
                        ("TRC-002", "TR-RTL-003-C"), {"TRC-002"}),
            # REQ-FIFO-003-B already names REQ-FIFO-003 as its parent.
            "HIER-001": (lambda side: edit(side / "requirements/REQ-FIFO-003.json",
                                           lambda o: o.__setitem__("parent", "REQ-FIFO-003-B")),
                         ("HIER-001", "REQ-FIFO-003"), {"HIER-001"}),
        }
        for name, (fault, expected, allowed) in faults.items():
            with self.subTest(name):
                _, code, added = self.added(fault, strict=True)
                self.assertNotEqual(code, 0)
                self.assertIn(expected, added)
                self.assertLessEqual({rule for rule, _ in added}, allowed, added)
                # The rule is blocking without --strict as well.
                control_code, code, added = self.added(fault, strict=False)
                self.assertIn(expected, added)
                self.assertNotEqual(code, 0)
                if control_code == 0:
                    self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
