"""Read-only PDF/DOCX extraction and source-location provenance."""
import argparse
import hashlib
import os
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

MAX_DOCUMENT = 64 * 1024**2
MAX_TEXT = 16 * 1024**2
MAX_UNITS = 10000
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def file_hash(path, cancel_event=None):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            if cancel_event is not None and cancel_event.is_set():
                from source_index import IndexCancelled
                raise IndexCancelled("document indexing canceled")
            h.update(chunk)
    return h.hexdigest()


def registered_original(model, artifact_id):
    """Read the registered original only when its bytes match the pinned version."""
    from model_loader import safe_path
    from source_index import Changed
    record = model.records.get(artifact_id, {})
    provenance = record.get("documentSource")
    if not provenance or artifact_id in model.stale:
        raise Changed("Document source is stale or unavailable")
    path = safe_path(model.root, provenance["path"])
    roots = [safe_path(model.root, root) for root in model.config["roots"]["specs"]]
    if (not any(path.is_relative_to(root) for root in roots) or model.ignored(path)
            or provenance["format"] not in ("pdf", "docx") or path.suffix.lower() != "." + provenance["format"]):
        raise ValueError("Invalid document source")
    with path.open("rb") as stream:
        data = stream.read(MAX_DOCUMENT + 1)
    if len(data) > MAX_DOCUMENT or hashlib.sha256(data).hexdigest() != provenance["hash"]:
        raise Changed("Document source version changed")
    return data, provenance["format"]


def verified_hashes(paths, cancel_event=None, *, with_stamps=False):
    """Hash each distinct provenance file once with bounded concurrent I/O."""
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    from source_index import IndexCancelled, version

    def check_cancelled():
        if cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled("document indexing canceled")

    def observe(path):
        check_cancelled()
        try:
            before = version(path.stat())
            value = file_hash(path, cancel_event)
            if version(path.stat()) != before:
                return None
            check_cancelled()
            return (before, value) if with_stamps else value
        except (OSError, ValueError):
            return None

    result, pending = {}, {}
    work = iter(dict.fromkeys(paths))
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="sael-document") as pool:
        exhausted = False
        while pending or not exhausted:
            check_cancelled()
            while len(pending) < 8 and not exhausted:
                try:
                    path = next(work)
                except StopIteration:
                    exhausted = True
                else:
                    pending[pool.submit(observe, path)] = path
            if pending:
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    result[pending.pop(future)] = future.result()
    return result


def document_units(stream, fmt):
    if fmt == "pdf":
        from pypdf import PdfReader
        reader = PdfReader(stream)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDF is unsupported")
        if len(reader.pages) > MAX_UNITS:
            raise ValueError("Too many pages")
        yield from (page.extract_text() or "" for page in reader.pages)
    elif fmt == "docx":
        with zipfile.ZipFile(stream) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_TEXT:
                raise ValueError("DOCX document XML exceeds limit")
            with archive.open(info) as member:
                xml = member.read(MAX_TEXT + 1)
            if len(xml) > MAX_TEXT:
                raise ValueError("DOCX document XML exceeds limit")
        if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
            raise ValueError("XML declarations with entities are forbidden")
        root = ET.fromstring(xml)
        def visible_text(element):
            for node in element:
                if node.tag == W + "moveFrom":
                    continue
                if node.tag == W + "t":
                    yield node.text or ""
                elif node.tag == W + "tab":
                    yield "\t"
                elif node.tag in (W + "br", W + "cr"):
                    yield "\n"
                else:
                    yield from visible_text(node)
        def paragraphs():
            for paragraph in root.iter(W + "p"):
                yield "".join(visible_text(paragraph))
        yield from paragraphs()
    else:
        raise ValueError("Expected PDF or DOCX")


def pdf_page_has_text(data, unit):
    import io
    from pypdf import PdfReader
    text = PdfReader(io.BytesIO(data)).pages[unit - 1].extract_text() or ""
    return bool(text.strip())


def docx_paragraph(data, unit):
    """Read the same numbered paragraph used by extraction from pinned DOCX bytes."""
    import io
    if type(unit) is not int or not 1 <= unit <= MAX_UNITS:
        raise ValueError("Invalid paragraph number")
    for index, text in enumerate(document_units(io.BytesIO(data), "docx"), 1):
        if index == unit:
            return text
        if index >= MAX_UNITS:
            break
    raise ValueError("Paragraph not found")


def extract(path):
    from source_index import Changed, version
    fmt = path.suffix.lower().lstrip(".")
    lines, locations, size = [], [], 0
    with path.open("rb") as stream:
        stamp = version(os.fstat(stream.fileno()))
        if stamp[2] > MAX_DOCUMENT:
            raise ValueError("Document exceeds 64 MiB")
        digest, read = hashlib.sha256(), 0
        while chunk := stream.read(1024 * 1024):
            read += len(chunk)
            if read > MAX_DOCUMENT:
                raise ValueError("Document exceeds 64 MiB")
            digest.update(chunk)
        stream.seek(0)
        for unit, text in enumerate(document_units(stream, fmt), 1):
            if unit > MAX_UNITS:
                raise ValueError("Too many document units")
            marker = f"<!-- {fmt.upper()} {'page' if fmt == 'pdf' else 'paragraph'} {unit} -->"
            lines.append(marker)
            first = len(lines) + 1
            normalized = text.replace("\r\n", "\n").replace("\r", "\n")
            if fmt == "pdf" and not normalized.strip():
                # A scanned or blank page cannot be treated as extracted text.
                lines.append("<!-- No extractable text; OCR was not performed. -->")
                locations.append(dict(unit=unit, firstLine=first, lastLine=len(lines)))
                continue
            size += len(normalized.encode("utf-8"))
            if size > MAX_TEXT:
                raise ValueError("Extracted text exceeds 16 MiB")
            lines.extend(normalized.split("\n"))
            locations.append(dict(unit=unit, firstLine=first, lastLine=len(lines)))
        if version(os.fstat(stream.fileno())) != stamp or version(path.stat()) != stamp:
            raise Changed("Document changed during extraction")
    if not locations:
        raise ValueError("Document has no units")
    return ("\n".join(lines) + "\n").encode(), dict(
        hash=digest.hexdigest(), format=fmt, locations=locations)


def plan(model, source_name, destination_name):
    import model_loader as loader
    from project_init import record
    roots = [loader.safe_path(model.root, p) for p in model.config["roots"]["specs"]]
    source = loader.safe_path(model.root, source_name)
    destination = loader.safe_path(model.root, destination_name)
    if (not source.is_file() or source.suffix.lower() not in {".pdf", ".docx"}
            or destination.suffix.lower() != ".md" or destination.exists()
            or not destination.parent.is_dir()
            or any(model.ignored(p) or not any(p.is_relative_to(r) for r in roots)
                   for p in (source, destination))):
        raise ValueError("Use a source and a new Markdown destination within specs roots")
    text, provenance = extract(source)
    provenance["path"] = source.relative_to(model.root).as_posix()
    relative = destination.relative_to(model.root).as_posix()
    rid = "ART-DOC-" + hashlib.sha256(relative.encode()).hexdigest()[:20].upper()
    if rid in model.records or any(a.get("path") == relative for a in model.by_kind["Artifact"]):
        raise ValueError("Destination artifact already registered")
    artifact = record("Artifact", rid, title=relative, artifactKind="spec", path=relative,
                      profiles=[model.profile], contentHash=hashlib.sha256(text).hexdigest(),
                      documentSource=provenance)
    report = dict(snapshotId=model.snapshot_id, artifact=artifact, needsHumanReview=True)
    report["planDigest"] = loader.digest(report)
    return report, text


def publish(model, source_name, destination_name, expected):
    from project_write_lock import publication_lock
    with publication_lock(model.root):
        return _publish_locked(model, source_name, destination_name, expected)


def _publish_locked(model, source_name, destination_name, expected):
    import model_loader as loader
    from project_init import encode
    from source_index import Changed
    current = loader.load(model.root, model.profile, previous=model, verify=True)
    report, text = plan(current, source_name, destination_name)
    if report["planDigest"] != expected or current.fatal:
        raise ValueError("Project or document changed; preview again")
    destination = loader.safe_path(current.root, destination_name)
    sidecar = loader.safe_path(current.root, current.config["roots"]["sidecar"])
    metadata = loader.safe_path(sidecar, report["artifact"]["id"] + ".json")
    encoded = encode(report["artifact"])
    source = loader.safe_path(current.root, source_name)
    if file_hash(source) != report["artifact"]["documentSource"]["hash"]:
        raise Changed("Document changed during publication")
    created = []
    try:
        with destination.open("xb") as stream:
            created.append(destination)
            stream.write(text)
        with metadata.open("xb") as stream:
            created.append(metadata)
            stream.write(encoded)
    except Exception:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    return report


def main():
    import json
    import model_loader
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile")
    parser.add_argument("source")
    parser.add_argument("destination")
    parser.add_argument("--apply-plan", help="Digest returned by preview")
    args = parser.parse_args()
    model = model_loader.load(args.project, args.profile)
    report = (publish(model, args.source, args.destination, args.apply_plan) if args.apply_plan
              else plan(model, args.source, args.destination)[0])
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
