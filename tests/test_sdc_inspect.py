import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import sdc_inspect as sdc
from source_index import open_source


class SdcTests(unittest.TestCase):
    def test_static_inventory_and_dynamic_commands(self):
        text = """# clocks
create_clock -period 10 [get_ports {clk}]
set_false_path \\
  -from [get_clocks a] -to [get_clocks b]; set_load $load [get_ports data]
if {$enabled} { set_false_path -from [get_ports rst] }
source other.sdc
"""
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "constraints.sdc"
            path.write_text(text, encoding="utf8")
            rows = sdc.inspect(open_source(path))
            self.assertEqual([r["status"] for r in rows],
                             ["syntax_only", "syntax_only", "dynamic", "unsupported", "unsupported"])
            self.assertEqual((rows[1]["firstLine"], rows[1]["lastLine"]), (3, 4))
            self.assertEqual(len(rows[1]["selectors"]), 2)
            self.assertEqual(sdc.page(rows, 0, 2)["nextOffset"], 2)

    def test_unbalanced_rejected(self):
        with self.assertRaises(ValueError):
            list(sdc.commands(io.BytesIO(b"create_clock [get_ports clk\n")))


if __name__ == "__main__":
    unittest.main()
