import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_fifo_sim import ROOT, prepare_sva, coverage_counts


class FifoSvaAdapterTest(unittest.TestCase):
    def test_preserves_source_and_changes_only_memory_sampling(self):
        source = ROOT / "examples/sync_fifo/verif/fifo_sva.sv"
        original = source.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            adapted = Path(tmp) / "adapted.sv"
            prepare_sva(source, adapted)
            text = adapted.read_text(encoding="utf8")
            self.assertIn("cell_value == previous_cell", text)
            self.assertIn("always_ff @(posedge clk) previous_cell <= cell_value", text)
            self.assertIn("a_full_reject: assert property", text)
            self.assertEqual(source.read_bytes(), original)

    def test_rejects_unrecognized_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.sv"
            source.write_text("module changed; endmodule", encoding="utf8")
            with self.assertRaises(ValueError):
                prepare_sva(source, Path(tmp) / "output.sv")

    def test_coverage_generates_and_reads_all_counters(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapted = Path(tmp) / "adapted.sv"
            prepare_sva(ROOT / "examples/sync_fifo/verif/fifo_sva.sv", adapted, coverage=True)
            import re
            labels = re.findall(r"c_sael_(a_\w+): cover property", adapted.read_text(encoding="utf8"))
            self.assertEqual(len(labels), 14)
            raw = Path(tmp) / "coverage.dat"
            lines = [f"C 'f\x02fifo.sv\x01o\x02c_sael_{label}\x01h\x02TOP.c_sael_{label}' {i}"
                     for i, label in enumerate(labels)]
            raw.write_text("\n".join(lines), encoding="utf8")
            self.assertEqual(coverage_counts(raw)[labels[0]], 0)
            for invalid in (lines[:-1], lines + [lines[0]],
                            [line.replace(labels[0], "a_unknown") for line in lines],
                            [line.replace("C '", "comment '") for line in lines]):
                raw.write_text("\n".join(invalid), encoding="utf8")
                with self.assertRaises(ValueError):
                    coverage_counts(raw)
            raw.write_text("C 'c_sael_a_reset' 1\n", encoding="utf8")
            with self.assertRaises(ValueError):
                coverage_counts(raw)
