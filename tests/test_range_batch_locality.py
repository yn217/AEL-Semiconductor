import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader
import source_index


class RangeBatchLocalityTest(unittest.TestCase):
    def test_interleaved_anchors_read_each_block_once(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "large.sv"
            row = b"needle" + b" " * 1793 + b"\n"
            path.write_bytes(row * (20 * source_index.STRIDE))
            source = source_index.open_source(path)
            digest = hashlib.sha256(b"needle").hexdigest()
            anchors = []
            for offset in (0, 1):
                for block in range(20):
                    line = block * source_index.STRIDE + 1 + offset
                    span = dict(startLine=line, startColumn=1, endLine=line, endColumn=7)
                    anchors.append(dict(id=f"ANC-{line}", artifact="RTL", anchorKind="range",
                                        locator=dict(type="range", textHash=digest),
                                        snapshot=dict(contentHash=source.hash, span=span)))
            model = SimpleNamespace(by_kind={"Anchor": anchors}, sources={"RTL": source},
                                    records={"RTL": {"kind": "Artifact"}}, stale=set(),
                                    resolved=set(), anchor_spans={})
            loads = []
            original = source_index.ValidationReader

            class CountingReader(original):
                def _line_block(self, line):
                    block = (line - 1) // source_index.STRIDE
                    if block not in self.blocks:
                        loads.append(block)
                    return super()._line_block(line)

            with patch.object(source_index, "ValidationReader", CountingReader):
                model_loader.Model.resolve_range_batches(model)
            self.assertEqual(len(model.resolved), len(anchors))
            self.assertEqual(loads, list(range(20)))
