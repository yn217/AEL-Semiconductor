from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import diagram
import model_loader
from source_index import open_source


class DiagramTests(unittest.TestCase):
    def test_source_anchor_returns_current_svg_target(self):
        model = model_loader.load(ROOT / 'examples/sync_fifo')
        art = 'ART-FIFO-DIAGRAM'
        anchor = diagram.links(model, art, 'write_gate')[0]['anchors'][0]['id']
        result = diagram.targets_for_anchors(model, art, [anchor, 'missing-anchor'])
        self.assertEqual(result['unresolved'], ['missing-anchor'])
        target = next(t['target'] for t in result['targets'] if t['target']['elementId'] == 'write_gate')
        self.assertTrue(diagram.resolve_targets(model, art, [target])['resolved'])
        model.stale.add(art)
        self.assertEqual(diagram.targets_for_anchors(model, art, [anchor])['status'], 'stale')

    def test_reject_recursive_svg_resources(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "recursive.svg"
            template = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">{}</svg>'
            path.write_text(template.format('<defs><marker id="a"><path marker-end="url(#b)"/>'
                                            '</marker><marker id="b"><path marker-end="url(#a)"/>'
                                            '</marker></defs>'), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "Cyclic SVG reference"):
                diagram.read(open_source(path))
            path.write_text(template.format('<path marker-end="url(#a)"/>'
                                            '<defs><marker id="a"><path d="M0 0 L1 1"/>'
                                            '</marker></defs>'), encoding="utf8")
            self.assertIn("a", diagram.read(open_source(path))[1])

    def test_fixture_links_resolve(self):
        model = model_loader.load(ROOT / "examples/sync_fifo")
        svg, ids = diagram.read(model.sources["ART-FIFO-DIAGRAM"])
        self.assertIn("write_gate", ids)
        self.assertIn("viewBox", svg)
        link = diagram.links(model, "ART-FIFO-DIAGRAM", "write_gate")[0]
        self.assertEqual(link["requirementIds"], ["REQ-FIFO-003-A"])
        self.assertEqual(link["anchors"][0]["artifactId"], "ART-RTL")
        self.assertFalse(link["unresolvedAnchorIds"])
        self.assertFalse([d for d in model.diagnostics if d["entityId"] == "ART-FIFO-DIAGRAM"])

    def test_versioned_targets_round_trip(self):
        model = model_loader.load(ROOT / "examples/sync_fifo")
        art = "ART-FIFO-DIAGRAM"
        good = diagram.target(model, art, "write_gate")
        self.assertEqual((good["diagramId"], good["viewId"], good["revision"]),
                         (art, "fifo-functional", 1))
        out = diagram.resolve_targets(model, art, [good])
        self.assertEqual(out["resolved"][0]["links"][0]["anchors"][0]["artifactId"], "ART-RTL")
        self.assertFalse(out["versionMismatch"] or out["missing"] or out["foreignDiagram"])

    def test_registered_element_absent_from_svg_is_missing(self):
        model = model_loader.load(ROOT / "examples/sync_fifo")
        art = "ART-FIFO-DIAGRAM"
        model.records[art]["diagramView"]["elements"].append(dict(elementId="removed_element"))
        target = diagram.target(model, art, "removed_element")
        out = diagram.resolve_targets(model, art, [target])
        self.assertEqual(out["missing"], [target])
        self.assertEqual(out["resolved"], [])

    def test_versioned_targets_reject_bad_versions(self):
        model = model_loader.load(ROOT / "examples/sync_fifo")
        art = "ART-FIFO-DIAGRAM"
        good = diagram.target(model, art, "write_gate")
        old_rev = dict(good, revision=0)
        old_hash = dict(good, contentHash="0" * 64)
        old_snapshot = dict(good, snapshotId="other")
        other_profile = dict(good, profileId="other")
        old_contract = dict(good, contractVersion="old")
        foreign = dict(good, viewId="other-view")
        foreign_id = dict(good, diagramId="ART-OTHER")
        unknown = dict(good, elementId="no_such_element")
        out = diagram.resolve_targets(model, art, [old_rev, old_hash, old_snapshot, other_profile, old_contract,
                                                    foreign, foreign_id, unknown])
        self.assertEqual(out["versionMismatch"], [old_rev, old_hash, old_snapshot, other_profile, old_contract])
        self.assertEqual(out["foreignDiagram"], [foreign, foreign_id])
        self.assertEqual(out["missing"], [unknown])
        self.assertEqual(out["resolved"], [])
        model.stale.add(art)
        out = diagram.resolve_targets(model, art, [good])
        self.assertEqual((out["versionMismatch"], out["resolved"], out["stale"]), ([good], [], True))

    def test_reject_active_and_external_svg(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "unsafe.svg"
            for content in ('<script>alert(1)</script>', '<rect onload="alert(1)"/>',
                            '<rect fill="url(https://example.org/x)"/>',
                            '<foreignObject/>', '<rect id="x"/><rect id="x"/>'):
                path.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                                + content + '</svg>', encoding="utf-8")
                with self.assertRaises(ValueError):
                    diagram.read(open_source(path))


if __name__ == "__main__":
    unittest.main()
