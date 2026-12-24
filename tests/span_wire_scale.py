"""Opt-in paint payload size benchmark: python tests/span_wire_scale.py [count]."""
import gzip
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex, pack_display_spans, pack_display_spans_binary, pack_paint_ranges_binary

count = int(sys.argv[1]) if len(sys.argv) > 1 else 20_000
anchors = [dict(id=f"ANC-{i:08}", kind="Anchor", valid=True, artifact="ART-RTL",
                snapshot=dict(span=dict(startLine=i + 1, startColumn=3, endLine=i + 1, endColumn=12)))
           for i in range(count)]
start = perf_counter()
packed = pack_display_spans(anchors)
elapsed = (perf_counter() - start) * 1000
def size(value):
    raw = json.dumps(value, separators=(",", ":")).encode()
    return len(raw), len(gzip.compress(raw, compresslevel=1))
full, compact = size(anchors), size(packed)
start = perf_counter()
binary = pack_display_spans_binary(anchors)
binary_ms = (perf_counter() - start) * 1000
paint = [(i + 1, 3, i + 1, 12, f"ANC-{i:08}", "ART-RTL") for i in range(count)]
start = perf_counter()
legacy = pack_display_spans_binary(BrowseIndex._paint_record(row) for row in paint)
legacy_ms = (perf_counter() - start) * 1000
start = perf_counter()
direct = pack_paint_ranges_binary(paint)
direct_ms = (perf_counter() - start) * 1000
assert direct == binary == legacy
assert len(packed["spans"]) == 4 * count
print(f"spans={count} pack_ms={elapsed:.2f} full_bytes={full[0]} compact_bytes={compact[0]} "
      f"full_gzip={full[1]} compact_gzip={compact[1]} binary_bytes={len(binary)} "
      f"binary_gzip={len(gzip.compress(binary, compresslevel=1))} binary_pack_ms={binary_ms:.2f} "
      f"legacy_tuple_to_wire_ms={legacy_ms:.2f} direct_tuple_pack_ms={direct_ms:.2f}")
