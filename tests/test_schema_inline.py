"""Local reference expansion must preserve draft-2020-12 validity."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader as loader
from jsonschema import Draft202012Validator


class SchemaInlineTests(unittest.TestCase):
    def test_fixture_records_and_mutations_match_original(self):
        defs = json.loads((ROOT / 'contracts/schemas/record.schema.json').read_text(encoding='utf8'))['$defs']
        originals = {s['properties']['kind']['const']: s for s in defs.values()
                     if 'kind' in s.get('properties', {})}
        checked = set()
        for path in (ROOT / 'examples/sync_fifo/.sael').rglob('*.json'):
            record = json.loads(path.read_text(encoding='utf8'))
            kind = record.get('kind')
            if kind not in originals or kind in checked:
                continue
            checked.add(kind)
            expanded = loader.validators()[kind]
            original = Draft202012Validator(dict(originals[kind], **{'$defs': defs}),
                                            format_checker=expanded.format_checker)
            variants = [record, dict(record, unexpected=True)]
            for key in record:
                missing = deepcopy(record)
                del missing[key]
                variants.extend((missing, dict(record, **{key: None})))
            for variant in variants:
                with self.subTest(kind=kind, variant=variant):
                    self.assertEqual(expanded.is_valid(variant), original.is_valid(variant))
        self.assertTrue({'Trace', 'Requirement', 'Anchor'} <= checked)

    def test_scoped_schema_is_not_expanded(self):
        with self.assertRaises(ValueError):
            loader.inline_local_refs({'$id': 'other', '$ref': '#/$defs/id'}, {'id': {'type': 'string'}})


if __name__ == '__main__':
    unittest.main()
