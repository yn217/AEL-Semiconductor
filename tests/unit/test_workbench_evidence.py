import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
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

    def test_task_card_and_independence_flag(self):
        root_dir = Path(__file__).resolve().parents[2]
        card = root_dir / "evidence/first-use/task-card.md"
        template = json.loads((root_dir / "evidence/first-use/session-record.template.json").read_text("utf8"))
        self.assertEqual(len(template["tasks"]), 4)
        self.assertIsNone(template["participant"]["independent"])
        self.assertTrue(all(v is None for t in template["tasks"] for k, v in t.items() if k not in ("no", "goal")))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            events, videos = [], {}
            def write(name, data):
                (root / name).write_bytes(data)
                return hashlib.sha256(data).hexdigest()
            for theme in ("dark", "light"):
                for screen in sorted(SCREENS):
                    name = f"{theme}-{screen}.png"
                    events.append(dict(theme=theme, screen=name, sha256=write(name, b"\x89PNG\r\n\x1a\n" + name.encode())))
                videos[theme] = dict(path=theme + ".webm", sha256=write(theme + ".webm", b"\x1a\x45\xdf\xa3" + theme.encode()))
            manifest = dict(sourceFingerprint="a" * 64, snapshotId="b" * 64, events=events, videos=videos,
                            independentEvaluation=False,
                            taskCard=dict(path="evidence/first-use/task-card.md",
                                          sha256=hashlib.sha256(card.read_bytes()).hexdigest()))
            def check(**changes):
                (root / "capture.json").write_text(json.dumps({**manifest, **changes}), encoding="utf8")
                verify(root, "a" * 64)
            check()
            with self.assertRaisesRegex(ValueError, "independent"):
                check(independentEvaluation=True)
            with self.assertRaisesRegex(ValueError, "Task card digest"):
                check(taskCard=dict(manifest["taskCard"], sha256="0" * 64))
            with self.assertRaisesRegex(ValueError, "repository-relative"):
                check(taskCard=dict(manifest["taskCard"], path="../x"))


if __name__ == "__main__":
    unittest.main()
