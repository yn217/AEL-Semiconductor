import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import model_loader as model


class SidecarJsonParseTest(unittest.TestCase):
    def parse(self, data):
        return model.parse_object(data, Path("record.json"))

    def test_valid_values_match_canonical_parser(self):
        for raw in (b'{"a":[1,1.5,true,null],"b":{"x":"text"}}',
                    '{"日本語":"信号"}'.encode(), b'{"x":"\\ud83d\\ude00"}',
                    b'{"x":"\\u0041"}', b'\xef\xbb\xbf{"x":2}'):
            with self.subTest(raw=raw):
                expected = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=model.unique)
                model.digest(expected)
                self.assertEqual(self.parse(raw), expected)

    def test_rejects_invalid_json_values(self):
        for raw in (b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e999}',
                    b'{"x":"\\ud800"}', b'{"\\udfff":1}', b'{"x":1,"x":2}',
                    b'{"x":"\xff"}', b'[]'):
            with self.subTest(raw=raw), self.assertRaises((ValueError, UnicodeError)):
                self.parse(raw)
