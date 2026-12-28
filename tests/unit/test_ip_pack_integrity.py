import json
import tempfile
import unittest
from pathlib import Path

from ip_perspective_packs import load_packs, validate_packs


class IpPackIntegrityTest(unittest.TestCase):
    def test_duplicate_pack_ids_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "packs.json"
            path.write_text(json.dumps(dict(packs=[dict(packId="A", perspectives=[])] * 2)), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "duplicate packId"):
                load_packs(path)

    def test_inheritance_cycle_is_reported(self):
        packs = {name: dict(packId=name, revision=1, extends=[parent],
                            applicability=dict(ipKinds=[name]), perspectives=[])
                 for name, parent in (("A", "B"), ("B", "A"))}
        self.assertTrue(any("inheritance cycle" in e for e in validate_packs(packs)))
