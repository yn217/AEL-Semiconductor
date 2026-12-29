"""Bounded fingerprints of explicitly identified Markdown requirement sections."""
import hashlib
import re

HEADING = re.compile(rb"^#{1,6}[ \t]+(REQ-[A-Z0-9][A-Z0-9_-]*)(?:[ :\t\r\n]|$)")
BOUNDARY = re.compile(rb"^#{1,6}[ \t]+")
MAX_FILE = 4 * 1024 * 1024
MAX_TOTAL = 16 * 1024 * 1024


def capture(model, previous=None, cancel_event=None):
    """Keep section digests only. Uncaptured files cannot establish a section change."""
    sections, remaining = {}, MAX_TOTAL
    from sael.source.source_index import IndexCancelled
    def check_cancel():
        if cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled("Specification section indexing canceled")

    for aid, source in sorted(model.sources.items()):
        check_cancel()
        if model.records.get(aid, {}).get("artifactKind") != "spec":
            continue
        if source.stamp[2] > min(MAX_FILE, remaining):
            continue
        remaining -= source.stamp[2]
        if (previous is not None and aid in getattr(previous, "spec_sections", {})
                and aid in previous.sources and previous.sources[aid].hash == source.hash):
            sections[aid] = previous.spec_sections[aid]
            continue
        found, key, digest, fence = {}, None, None, None
        with source.path.open("rb") as stream:
            source.check(stream)
            line_number = 0
            while row := stream.readline(MAX_FILE + 1):
                line_number += 1
                if line_number % 1024 == 0:
                    check_cancel()
                if fence:
                    if row.lstrip().startswith(fence):
                        fence = None
                elif row.lstrip().startswith((b"```", b"~~~")):
                    fence = row.lstrip()[:3]
                elif BOUNDARY.match(row):
                    if key is not None:
                        found[key] = digest.hexdigest()
                    match = HEADING.match(row)
                    key = match[1].decode("ascii") if match else None
                    # Duplicate IDs are ambiguous and must not establish a change.
                    if key in found:
                        key = None
                        found[match[1].decode("ascii")] = None
                    digest = hashlib.sha256() if key else None
                if digest is not None:
                    digest.update(row.replace(b"\r\n", b"\n"))
            source.check(stream)
        if key is not None:
            found[key] = digest.hexdigest()
        sections[aid] = found
    return sections
