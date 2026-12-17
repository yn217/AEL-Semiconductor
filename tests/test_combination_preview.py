import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from combination_preview import _compile_preview, decision_page


class CombinationPreviewTest(unittest.TestCase):
    def test_content_cache_and_resolved_anchors_are_snapshot_local(self):
        table = dict(id="DT", title="Preview", profileId="default",
                     axes=[dict(id="a", partitions=[dict(id="0")])], outputs=[dict(id="out")],
                     rules=[dict(id="r", selector={"a": ["0"]}, priority=None,
                                 expectations={"out": dict(kind="undefined", sourceAnchorRefs=["A", "B"])})])
        _compile_preview.cache_clear()
        with TemporaryDirectory() as root:
            path = Path(root) / "analysis/decision-table-preview.json"
            path.parent.mkdir()
            path.write_text(json.dumps(table), encoding="utf8")
            model = SimpleNamespace(root=Path(root).resolve(), profile="default", snapshot_id="S1",
                                    records={"A": dict(kind="Anchor", artifact="DOC"),
                                             "B": dict(kind="Anchor", artifact="DOC")},
                                    resolved={"A"}, anchor_spans={"A": dict(startLine=1)})
            first = decision_page(model, 0, 20)
            second = decision_page(model, 0, 20)
            self.assertEqual(first["anchors"], {"A": dict(artifact="DOC", span=dict(startLine=1))})
            self.assertEqual(first["rows"][0]["cells"][0]["specificationState"], "needs_review")
            self.assertEqual(first["previewDigest"], second["previewDigest"])
            self.assertEqual(_compile_preview.cache_info().hits, 1)
            table["title"] = "Changed"
            path.write_text(json.dumps(table), encoding="utf8")
            self.assertNotEqual(first["previewDigest"], decision_page(model)["previewDigest"])
            model.profile = "other"
            with self.assertRaises(ValueError):
                decision_page(model)


if __name__ == "__main__":
    unittest.main()
