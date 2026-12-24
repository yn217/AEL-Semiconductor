import sys
import tempfile
import threading
import unittest
from collections import defaultdict
from collections import OrderedDict
from importlib.util import find_spec
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from model_loader import Model
from source_index import IndexCancelled



def _bare_model():
    """A Model without __init__, carrying the unit-scan state sv_units() now requires."""
    model = Model.__new__(Model)
    model._sv_unit_builds = {}
    model._sv_named_builds = {}
    model._sv_named_cache = {}
    model._sv_unit_lock = threading.Lock()
    model._sv_anchor_lock = threading.Lock()
    return model

class SvAnchorBatchTest(unittest.TestCase):
    def test_module_range_lookup_matches_nested_and_disjoint_spans(self):
        from sv_adapter import Index
        index = Index(Mock(hash='hash'))
        index.module_spans = [((10, 1), (12, 1)), ((1, 1), (9, 1)),
                              ((3, 1), (4, 1)), ((7, 1), (8, 1))]
        for start in range(1, 14):
            for stop in range(start, 15):
                begin, end = (start, 1), (stop, 2)
                expected = any(left <= begin < end <= right for left, right in index.module_spans)
                self.assertEqual(index._contains_module_range(begin, end), expected)
        self.assertFalse(index._contains_module_range((3, 1), (3, 1)))

    @unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
    def test_cancel_during_parse_does_not_publish_index(self):
        import sv_adapter
        from source_index import open_source
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'unit.sv'
            path.write_text('module m; assign x = y; endmodule\n', encoding='utf8')
            source = open_source(path)
            ranges = sv_adapter.module_units(source)['m']
            cancel = Event()
            original = sv_adapter.Index._build
            def build(index, *args, **kwargs):
                result = original(index, *args, **kwargs)
                cancel.set()
                return result
            with patch.object(sv_adapter.Index, '_build', build):
                with self.assertRaises(IndexCancelled):
                    sv_adapter.parse_module(source, 'm', unit_ranges=ranges, cancel=cancel)

    @unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
    def test_range_bind_shares_reader_and_hashes_repeated_spans(self):
        import sv_adapter
        from hashlib import sha256
        from source_index import open_source, ValidationReader, Changed
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "units.sv"
            path.write_bytes(b"module m;\r\nassign x = y;\r\nendmodule\r\n")
            source = open_source(path)
            index = sv_adapter.parse(source)
            node = next(n for n in index.nodes if n["locator"]["nodeKind"] == "ContinuousAssign")
            span = node["span"]
            text = source.range_text(*(span[k] for k in ("startLine", "startColumn", "endLine", "endColumn")))
            anchor = dict(id="A", locator=dict(type="range", textHash=sha256(text.encode()).hexdigest()),
                          snapshot=dict(contentHash=source.hash, span=span))
            rows = [dict(anchor, id=f"A{i}") for i in range(100)]
            rows.append(dict(anchor, id="BAD", locator=dict(type="range", textHash="0" * 64)))
            original = ValidationReader.range_text
            with patch.object(ValidationReader, "range_text", autospec=True, side_effect=original) as read:
                bound = index.bind(rows)
            self.assertEqual(read.call_count, 1)
            self.assertEqual(len(bound), 100)
            self.assertNotIn("BAD", bound)
            path.write_bytes(b"changed")
            with self.assertRaises(Changed):
                index.bind(rows)

    @unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
    def test_unqualified_batch_is_separate_from_same_named_module(self):
        import sv_adapter
        from source_index import open_source
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "units.sv"
            path.write_text("package p; parameter int WIDTH = 8; parameter int DEPTH = 4; parameter int SIZE = 2; endpackage\n"
                            "module WIDTH; endmodule\n" + "module filler; endmodule\n" * 10,
                            encoding="utf8")
            source = open_source(path)
            nodes = sv_adapter.parse(source).nodes
            anchors = [dict(id=f"A{i}", artifact="ART", anchorKind="sv_ast", locator=n["locator"],
                            snapshot=dict(contentHash=source.hash, span=n["span"]))
                       for i, n in enumerate(nodes)
                       if n["locator"]["nodeKind"] == "ParameterDeclaration"
                       or (n["locator"]["nodeKind"] == "ModuleDeclaration" and n["locator"]["symbol"] == "WIDTH")]
            self.assertEqual(len(anchors), 4)
            model = _bare_model()
            model.by_kind = {"Anchor": anchors}
            model.records = {"ART": dict(kind="Artifact"), **{a["id"]: a for a in anchors}}
            model.sources = {"ART": source}
            model.sv_indexes, model.sv_unit_ranges = {}, {}
            model.sv_anchor_indexes = OrderedDict()
            model.resolved, model.sv_checked, model.ambiguous_anchors = set(), set(), set()
            model.anchor_spans = {}
            model.report = Mock()
            with patch("sv_adapter.SELECTIVE_INDEX_BYTES", 128), patch(
                    "sv_adapter.candidate_named_units_batch", wraps=sv_adapter.candidate_named_units_batch) as scan, patch(
                    "sv_adapter.parse_module", wraps=sv_adapter.parse_module) as parse:
                model.resolve_sv_batches()
            self.assertEqual(scan.call_count, 1)
            # DEPTH and SIZE select the same package. WIDTH also occurs in a module.
            self.assertEqual(parse.call_count, 3)
            self.assertEqual(len(model.resolved), 4)
            model.report.assert_not_called()

    @unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
    def test_range_binding_with_selective_parse(self):
        from hashlib import sha256
        from source_index import open_source
        from sv_adapter import parse_module
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "units.sv"
            path.write_text("module a; assign x = y; endmodule\n"
                            "module b; assign p = q; endmodule\n", encoding="utf8")
            source = open_source(path)
            index = parse_module(source, "b")
            node = next(n for n in index.nodes if n["locator"]["nodeKind"] == "ContinuousAssign")
            span = node["span"]
            def range_anchor(span):
                text = source.range_text(span["startLine"], span["startColumn"],
                                         span["endLine"], span["endColumn"])
                return dict(id="ANC", locator=dict(type="range", textHash=sha256(text.encode()).hexdigest()),
                            snapshot=dict(contentHash=source.hash, span=span))
            anchor = range_anchor(span)
            bound = index.bind([anchor])
            self.assertEqual(bound["ANC"], node["locator"])
            anchor["locator"] = bound["ANC"]
            self.assertEqual(index.resolve([anchor])["ANC"]["status"], "resolved")
            crossing = range_anchor(dict(startLine=1, startColumn=1, endLine=2, endColumn=32))
            self.assertEqual(index.bind([crossing]), {})

    @unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
    def test_selected_unit_has_separate_byte_budget(self):
        import sv_adapter
        from source_index import open_source
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "large.sv"
            path.write_text("module big;\n" + "".join(
                f"assign x{i} = y{i};\n" for i in range(30)) + "endmodule\n", encoding="utf8")
            source = open_source(path)
            with patch.object(sv_adapter, "MAX_BYTES", 128), patch.object(sv_adapter, "MAX_SELECTED_UNIT_BYTES", 2048):
                full = sv_adapter.parse(source)
                selected = sv_adapter.parse_module(source, "big")
                self.assertTrue(any("byte budget" in d for d in full.diagnostics))
                self.assertEqual(selected.parseLevel, "L1-selective")
                self.assertTrue(selected.nodes)
            with patch.object(sv_adapter, "MAX_SELECTED_UNIT_BYTES", 128):
                rejected = sv_adapter.parse_module(source, "big")
                self.assertTrue(any("byte budget" in d for d in rejected.diagnostics))
                self.assertFalse(rejected.nodes)

    @unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
    def test_component_module_indexes_share_unit_scan(self):
        import sv_adapter
        import tempfile
        from module_index_cache import ModuleIndexCache
        from source_index import open_source
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "units.sv"
            path.write_text("".join(f"module m{i}; assign x = y; endmodule\n"
                                    for i in range(8)), encoding="utf8")
            model = _bare_model()
            model.sources = {"ART": open_source(path)}
            model.sv_unit_ranges = {}
            model.sv_module_indexes = ModuleIndexCache()
            with patch("sv_adapter.module_units", wraps=sv_adapter.module_units) as scan:
                indexes = [model.sv_module_index("ART", f"m{i}") for i in range(8)]
                self.assertIs(model.sv_module_index("ART", "m0"), indexes[0])
                self.assertEqual(scan.call_count, 1)
            self.assertTrue(all(index.parseLevel == "L1-selective" for index in indexes))

    @unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
    def test_real_selective_parses_are_reused_for_interleaved_anchors(self):
        import sv_adapter
        from source_index import open_source
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "units.sv"
            path.write_text("".join(f"module m{i}; assign x = y; endmodule\n"
                                    for i in range(8)), encoding="utf8")
            source = open_source(path)
            anchors = []
            for i in range(8):
                index = sv_adapter.parse_module(source, f"m{i}")
                node = next(n for n in index.nodes if n["locator"]["nodeKind"] == "ContinuousAssign")
                anchors.append(dict(id=f"A{i}", artifact="ART", anchorKind="sv_ast",
                                    locator=node["locator"], snapshot=dict(contentHash=source.hash, span=node["span"])))
            model = _bare_model()
            model.by_kind = {"Anchor": anchors + [dict(a, id=a["id"] + "B") for a in anchors]}
            model.records = {"ART": dict(kind="Artifact")}
            model.sources = {"ART": source}
            model.sv_indexes, model.sv_unit_ranges = {}, {}
            model.sv_anchor_indexes = OrderedDict()
            model.resolved, model.sv_checked, model.ambiguous_anchors = set(), set(), set()
            model.anchor_spans = {}
            model.report = Mock()
            with patch("sv_adapter.MAX_BYTES", 128), patch("sv_adapter.parse_module", wraps=sv_adapter.parse_module) as parse:
                model.resolve_sv_batches()
            self.assertEqual(parse.call_count, 8)
            self.assertEqual(len(model.resolved), 16)
            model.report.assert_not_called()

    def test_interleaved_units_are_resolved_once_and_failures_preserved(self):
        model = _bare_model()
        model.by_kind = defaultdict(list)
        model.records = {"ART": {"kind": "Artifact"}}
        model.sources = {"ART": object()}
        model.resolved, model.sv_checked, model.ambiguous_anchors = set(), set(), set()
        model.anchor_spans = {}
        model.report = Mock()
        span = dict(startLine=1, startColumn=1, endLine=1, endColumn=2)
        for turn in range(3):
            for module in range(8):
                aid = f"A{turn}_{module}"
                anchor = dict(id=aid, artifact="ART", anchorKind="sv_ast",
                              locator=dict(type="sv_ast", symbol=f"m{module}.assign"),
                              snapshot=dict(span=span))
                model.by_kind["Anchor"].append(anchor)
                model.records[aid] = anchor

        index = Mock(diagnostics=[])
        index.resolve.side_effect = lambda rows: {
            r["id"]: dict(status="ambiguous" if r["id"] == "A1_3" else "resolved", span=span)
            for r in rows}
        model.sv_anchor_index = Mock(return_value=index)
        model.resolve_sv_batches()
        self.assertEqual(model.sv_anchor_index.call_count, 8)
        self.assertEqual(len(model.resolved), 23)
        self.assertEqual(model.ambiguous_anchors, {"A1_3"})
        self.assertEqual(model.sv_checked, {"A1_3"})
        model.report.assert_called_once()

        cancel = Event()
        cancel.set()
        with self.assertRaises(IndexCancelled):
            model.resolve_sv_batches(cancel)


if __name__ == "__main__":
    unittest.main()
