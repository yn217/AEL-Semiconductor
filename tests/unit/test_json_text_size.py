import json
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from task_router import _json_text_bytes


class JsonTextSizeTest(unittest.TestCase):
    def test_matches_json_encoding(self):
        rng = random.Random(42)
        alphabet = ''.join(map(chr, range(128))) + '日本語😀\u2028é'
        samples = [b'', bytes(range(256)), b'\\"\n\x00', '日本語😀'.encode(), b'\xff\xc0']
        samples.extend(''.join(rng.choices(alphabet, k=200)).encode() for _ in range(100))
        for payload in samples:
            expected = len(json.dumps(payload.decode('utf8', errors='replace'), ensure_ascii=False).encode('utf8')) - 2
            self.assertEqual(_json_text_bytes(payload), expected)


if __name__ == '__main__':
    unittest.main()
