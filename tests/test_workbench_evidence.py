import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_workbench_evidence import SCREENS, verify


class WorkbenchEvidenceTest(unittest.TestCase):
    def test_integrity_and_source_identity(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def write(name, data):
                (root / name).write_bytes(data)
                return hashlib.sha256(data).hexdigest()
            events, videos = [], {}
            for theme in ("dark", "light"):
                for screen in sorted(SCREENS):
                    name = f"{theme}-{screen}.png"
                    events.append(dict(theme=theme, screen=name, sha256=write(name, b"\x89PNG\r\n\x1a\n" + name.encode())))
                name = theme + ".webm"
                videos[theme] = dict(path=name, sha256=write(name, b"\x1a\x45\xdf\xa3" + name.encode()))
            manifest = dict(sourceFingerprint="a" * 64, snapshotId="b" * 64, events=events, videos=videos)
            (root / "capture.json").write_text(json.dumps(manifest), encoding="utf8")
            verify(root, "a" * 64)
            with self.assertRaisesRegex(ValueError, "different source"):
                verify(root, "c" * 64)
            (root / events[0]["screen"]).write_bytes(b"\x89PNG\r\n\x1a\ntampered")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                verify(root)


if __name__ == "__main__":
    unittest.main()
