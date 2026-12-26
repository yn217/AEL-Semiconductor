"""Read bounded, explicitly registered JSON analysis inputs under a source version check."""
import json


def read_json(source, limit=1024 * 1024):
    if source.stamp[2] > limit:
        raise ValueError("Analysis model exceeds view size limit")
    with source.path.open("rb") as stream:
        source.check(stream)
        raw = stream.read(limit + 1)
        source.check(stream)
    if len(raw) > limit:
        raise ValueError("Analysis model exceeds view size limit")
    return json.loads(raw)
