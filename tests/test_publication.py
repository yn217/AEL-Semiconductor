"""DEV-012 / AT-024: canceled or changed builds never replace the snapshot."""
import sys
import threading
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import browse
import serve
import source_index


class PublicationTest(unittest.TestCase):
    def test_source_progress_counts_aliases_and_is_batched(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.sv"
            source.write_text("module test; endmodule\n", encoding="utf8")
            paths = {f"ART-{i}": source for i in range(1000)}
            events = []
            stats = []
            original_stat = Path.stat
            def stat(path, *args, **kwargs):
                if path == source:
                    stats.append(path)
                return original_stat(path, *args, **kwargs)
            with patch.object(Path, "stat", stat):
                result = source_index.index_files(paths, root, cache=root, full=True,
                    progress=lambda *event: events.append(event))
            self.assertEqual(len(result), 1000)
            self.assertIs(result["ART-0"], result["ART-999"])
            self.assertEqual(events[-1], ("sources", 1000, 1000))
            self.assertLess(len(events), 20)
            self.assertEqual([e[1] for e in events], sorted(e[1] for e in events))
            # Source construction also checks the path after reading.
            self.assertEqual(len(stats), 3)  # initial, source read, publication

    def test_shared_source_is_checked_again_before_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.sv"
            source.write_text("module a; endmodule\n", encoding="utf8")
            paths = {"A": source, "B": source}
            source_index.index_files(paths, root, cache=root)
            def change_after_loading(phase, completed, total):
                if phase == "sources" and completed == total:
                    source.write_text("module changed; endmodule\n", encoding="utf8")
            with self.assertRaises(source_index.Changed):
                source_index.index_files(paths, root, cache=root, progress=change_after_loading)

    def test_source_progress_and_cancellation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.sv"
            source.write_text("module test; endmodule\n", encoding="utf8")
            events = []
            result = source_index.index_files({"ART": source}, root, cache=root,
                progress=lambda *event: events.append(event))
            self.assertIn("ART", result)
            self.assertIn(("sources", 1, 1), events)
            cancel = threading.Event()
            cancel.set()
            with self.assertRaises(source_index.IndexCancelled):
                source_index.index_files({"ART": source}, root, cache=root, cancel_event=cancel)

    def test_browse_build_stops_on_cancel(self):
        cancel = threading.Event()
        def rows():
            for i in range(1000):
                if i == 150:
                    cancel.set()
                yield {"id": str(i), "kind": "Requirement", "sourceAnchors": []}
        with self.assertRaises(source_index.IndexCancelled):
            browse.BrowseIndex(rows(), cancel_event=cancel)

    def test_changes_during_build_do_not_publish(self):
        state = serve.State.__new__(serve.State)
        old = object()
        state.versions, state.stamp, state.token = (old,), {"old": 1}, "token"
        state.instance_id = "instance"
        index = SimpleNamespace(catalog=[], lazy_anchors=False, invalid_anchors=False)
        # publish() probes optional analysis previews under the project root,
        # so the double needs a real (empty) root to reach the signature check.
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(serve, "BrowseIndex", return_value=index),
              patch.object(state, "signature", return_value={Path("changed"): (2,)})):
            model = SimpleNamespace(fatal=False, records=dict.fromkeys(range(513)), root=Path(folder),
                inputs={Path("changed"): ((1,), {})}, sources={}, profile="default", snapshot_id="new",
                config={"projectId": "P", "title": "P"}, profiles={"default": {}})
            with self.assertRaises(serve.Changed):
                state.publish(model)
        self.assertEqual(state.versions, (old,))
        self.assertEqual(state.stamp, {"old": 1})

    def test_cancel_during_build_keeps_old_version(self):
        state = serve.State.__new__(serve.State)
        old = object()
        state.versions, state.stamp, state.token = (old,), {}, "token"
        model = SimpleNamespace(fatal=False, records=dict.fromkeys(range(513)))
        cancel = threading.Event()
        def build(*args, **kwargs):
            cancel.set()
            return object()
        with patch.object(serve, "BrowseIndex", side_effect=build):
            with self.assertRaises(source_index.IndexCancelled):
                state.publish(model, cancel_event=cancel)
        self.assertEqual(state.versions, (old,))


if __name__ == "__main__":
    unittest.main()
