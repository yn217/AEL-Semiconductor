import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader as model

ROOT = Path(__file__).resolve().parents[1]


class AnchorSchemaDispatchTest(unittest.TestCase):
    def test_discriminated_branches_match_full_schema(self):
        base = json.loads((ROOT / "examples/sync_fifo/.sael/anchors/ANC-SPEC-003-A.json")
                          .read_text(encoding="utf8"))
        digest = "a" * 64
        locators = [
            {"type": "range", "textHash": digest},
            {"type": "md_block", "fingerprint": digest},
            {"type": "sv_ast", "symbol": "x", "nodeKind": "assign", "normalizedFingerprint": digest},
            {"type": "pattern_field", "fieldId": "FIELD", "fieldPath": "expected"},
            {}, {"type": "unknown"}, {"type": []}, None,
        ]
        full = model.validators()["Anchor"]
        for locator in locators:
            for kind in ("range", "md_block", "sv_ast", "pattern_field", "invalid"):
                for extra in ({}, {"unexpected": 1}):
                    record = copy.deepcopy(base)
                    record.update(anchorKind=kind, locator=copy.deepcopy(locator))
                    if extra and isinstance(record["locator"], dict):
                        record["locator"].update(extra)
                    with self.subTest(locator=locator, kind=kind, extra=extra):
                        expected = full.is_valid(record)
                        if expected:
                            model.validate(record)
                        else:
                            with self.assertRaises(ValueError):
                                model.validate(record)

    def test_missing_tag_uses_full_schema(self):
        base = json.loads((ROOT / "examples/sync_fifo/.sael/anchors/ANC-SPEC-003-A.json")
                          .read_text(encoding="utf8"))
        base["locator"].pop("type", None)
        self.assertFalse(model.validators()["Anchor"].is_valid(base))
        with self.assertRaises(ValueError):
            model.validate(base)
