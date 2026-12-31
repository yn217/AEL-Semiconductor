"""SEC-001: large specification inventory, source preservation ledger and resumable import.

Text-extraction progress only; never evidence of semantic requirement coverage.
Source files are opened read-only. No AI or network access is used.
"""
import argparse
from collections import Counter, OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from datetime import datetime, timezone
import os
from pathlib import Path
import time
import threading
import uuid
import xml.etree.ElementTree as ET
import zipfile

from document_source import MAX_DOCUMENT, MAX_TEXT, MAX_UNITS
from sael.core.spec_inventory_sources import checked_hash, pin_source, SourceChanged
from sael.integration.security_confidentiality import open_checked
from sael.integration.security_confidentiality import check_relative_path
from sael.integration.security_files import validate_archive
from sael.source.source_index import IndexCancelled

PARSER_ID, PARSER_VERSION = "sael-inventory", "1"
FORMATS = {"pdf", "docx", "md"}
UNSUPPORTED = {"xlsx", "xls", "pptx", "png", "jpg", "jpeg", "tif", "tiff", "vsdx", "html", "txt", "csv"}
MD_BLOCK_LINES = 500
MAX_ZIP_RATIO, MAX_ZIP_TOTAL = 200, 256 * 1024**2
DONE_UNIT = {"EXTRACTED", "EMPTY_CONFIRMED", "IMAGE_ONLY", "EMPTY_UNKNOWN"}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
LEDGER = "inventory-ledger.json"
UNITS = "inventory-units.jsonl"


def _id(prefix, text, n):
    return f"{prefix}-{hashlib.sha256(text.encode()).hexdigest()[:n].upper()}"


def _bounded_lines(stream):
    """Bound individual Markdown lines while allowing a large streamed document."""
    while line := stream.readline(MAX_TEXT + 1):
        if len(line) > MAX_TEXT:
            raise ValueError("LIMIT_EXCEEDED")
        yield line


def discover(root, spec_roots, files=()):
    """Return (relative paths, diagnostics). Never leaves the project root; symlinks are not followed."""
    root = Path(root).resolve()
    found, diags = {}, []
    def consider(path, explicit):
        try:
            if not path.absolute().is_relative_to(root):
                diags.append(dict(path=path.as_posix(), code="PATH_ESCAPE"))
                return
            check_relative_path(root, path.absolute().relative_to(root).as_posix())
            if path.is_file():
                found[path.resolve().relative_to(root).as_posix()] = True
            elif explicit:
                diags.append(dict(path=path.as_posix(), code="NOT_FOUND"))
        except ValueError:
            diags.append(dict(path=path.as_posix(), code="PATH_ESCAPE"))
        except OSError:
            diags.append(dict(path=path.as_posix(), code="ACCESS_DENIED"))
    for name in spec_roots:
        base = root / name
        try:
            check_relative_path(root, str(name))
        except (ValueError, OSError):
            diags.append(dict(path=name, code="PATH_ESCAPE"))
            continue
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False,
                                                    onerror=lambda e: diags.append(dict(path=str(e.filename), code="ACCESS_DENIED"))):
            for d in list(dirnames):
                try:
                    check_relative_path(root, (Path(dirpath) / d).relative_to(root).as_posix())
                except (ValueError, OSError):
                    dirnames.remove(d)
                    diags.append(dict(path=(Path(dirpath) / d).as_posix(), code="PATH_ESCAPE"))
            for f in filenames:
                consider(Path(dirpath) / f, False)
    for name in files:
        p = Path(name)
        consider(p if p.is_absolute() else root / p, True)
    return sorted(found), diags


def _docx_units(path):
    diags = []
    with zipfile.ZipFile(path) as archive:
        try:
            validate_archive(archive, Path.cwd(), max_entries=10000, max_bytes=MAX_ZIP_TOTAL,
                             max_ratio=MAX_ZIP_RATIO, max_depth=16)
        except ValueError as exc:
            raise ValueError("UNSAFE_ARCHIVE") from exc
        infos = archive.infolist()
        total = sum(i.file_size for i in infos)
        if total > MAX_ZIP_TOTAL or any(i.compress_size and i.file_size / i.compress_size > MAX_ZIP_RATIO
                                        and i.file_size > 1024**2 for i in infos):
            raise ValueError("ARCHIVE_BOMB")
        info = archive.getinfo("word/document.xml")
        if info.file_size > MAX_TEXT:
            raise ValueError("LIMIT_EXCEEDED")
        xml = archive.read(info)
    # Restrict to UTF-8 so declarations cannot bypass the byte checks via UTF-16.
    if b"\x00" in xml:
        raise ValueError("XML_ENTITY")
    upper = xml.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ValueError("XML_ENTITY")
    root = ET.fromstring(xml.decode("utf-8-sig"))
    paragraphs = [p for p in root.iter(W + "p")]
    if len(paragraphs) > MAX_UNITS:
        raise ValueError("LIMIT_EXCEEDED")
    for tag, code in (("tbl", "TABLE_UNSTRUCTURED"), ("footnoteReference", "FOOTNOTE_NOT_EXTRACTED"),
                      ("drawing", "FIGURE_NOT_EXTRACTED"), ("pict", "FIGURE_NOT_EXTRACTED")):
        if next(root.iter(W + tag), None) is not None and not any(d["code"] == code for d in diags):
            diags.append(dict(code=code, note="structure parsed by SEC-002; not analysed here"))
    return paragraphs, diags


def inspect(root, rel, cancel_event=None):
    """Validate one source and compute its revision record. No unit processing."""
    from source_index import IndexCancelled
    path = Path(root) / rel
    fmt = path.suffix.lower().lstrip(".")
    doc = dict(documentId=_id("DOC", rel, 12), relativePath=rel, format=fmt, diagnostics=[])
    try:
        if cancel_event is not None and cancel_event.is_set():
            raise IndexCancelled("inventory cancelled")
        digest, size = checked_hash(root, rel, MAX_DOCUMENT, cancel_event)
        doc["byteLength"] = size
    except SourceChanged:
        doc.update(status="STALE")
        doc["diagnostics"].append(dict(code="CHANGED_DURING_READ"))
        return doc
    except ValueError as e:
        doc.update(status="BLOCKED")
        doc["diagnostics"].append(dict(code=str(e) if str(e).isupper() else "PATH_ESCAPE"))
        return doc
    except IndexCancelled:
        doc.update(status="CANCELLED")
        doc["diagnostics"].append(dict(code="CANCELLED"))
        return doc
    except PermissionError:
        doc.update(status="BLOCKED")
        doc["diagnostics"].append(dict(code="ACCESS_DENIED"))
        return doc
    except OSError as e:
        doc.update(status="FAILED")
        doc["diagnostics"].append(dict(code="IO_ERROR", note=str(e)))
        return doc
    doc.update(sha256=digest, revisionId="REV-" + digest[:16].upper(), parserId=PARSER_ID,
               parserVersion=PARSER_VERSION)
    if fmt not in FORMATS:
        doc["status"] = "UNSUPPORTED"
        doc["diagnostics"].append(dict(code="UNSUPPORTED_FORMAT" if fmt in UNSUPPORTED else "UNKNOWN_FORMAT"))
        return doc
    try:
        if fmt == "pdf":
            from pypdf import PdfReader
            with open_checked(root, rel) as stream:
                reader = PdfReader(stream)
                if reader.is_encrypted:
                    doc["status"] = "BLOCKED"
                    doc["diagnostics"].append(dict(code="ENCRYPTED"))
                    return doc
                count = len(reader.pages)
            doc.update(unitKind="page", expectedUnitCount=count)
        elif fmt == "docx":
            with open_checked(root, rel) as stream:
                paragraphs, diags = _docx_units(stream)
            doc.update(unitKind="structure", expectedUnitCount=len(paragraphs), pageCount="unknown")
            doc["diagnostics"].extend(diags)
        else:
            with open_checked(root, rel) as stream:
                lines = 0
                for line in _bounded_lines(stream):
                    if cancel_event is not None and cancel_event.is_set():
                        raise IndexCancelled("inventory cancelled")
                    line.decode("utf-8")
                    lines += 1
            doc.update(unitKind="lineRange", lineCount=lines,
                       expectedUnitCount=max(1, -(-lines // MD_BLOCK_LINES)))
        if doc["expectedUnitCount"] > MAX_UNITS:
            raise ValueError("LIMIT_EXCEEDED")
    except IndexCancelled:
        doc.update(status="CANCELLED")
        doc["diagnostics"].append(dict(code="CANCELLED"))
        return doc
    except ValueError as e:
        doc["status"] = "BLOCKED"
        doc["diagnostics"].append(dict(code=str(e) if str(e).isupper() else "CORRUPT", note=str(e)))
        return doc
    except Exception as e:
        doc["status"] = "FAILED"
        doc["diagnostics"].append(dict(code="CORRUPT", note=type(e).__name__))
        return doc
    if cancel_event is not None and cancel_event.is_set():
        doc.update(status="CANCELLED")
        doc["diagnostics"].append(dict(code="CANCELLED"))
        return doc
    # Parsing opens the source separately. Bind the parsed inventory to the
    # same bytes that supplied its revision, even if the source changed between reads.
    try:
        final_digest, final_size = checked_hash(root, rel, MAX_DOCUMENT, cancel_event)
        if (final_digest, final_size) != (digest, size):
            raise SourceChanged("source changed during parsing")
    except SourceChanged:
        doc.update(status="STALE")
        doc["diagnostics"].append(dict(code="CHANGED_DURING_READ"))
        return doc
    except IndexCancelled:
        doc.update(status="CANCELLED")
        doc["diagnostics"].append(dict(code="CANCELLED"))
        return doc
    except (OSError, ValueError) as e:
        doc.update(status="BLOCKED")
        doc["diagnostics"].append(dict(code="RECHECK_FAILED", note=type(e).__name__))
        return doc
    doc["status"] = "REGISTERED"
    settings = [doc["sha256"], fmt, PARSER_ID, PARSER_VERSION, MD_BLOCK_LINES,
                doc["unitKind"], doc["expectedUnitCount"]]
    doc["processingKey"] = hashlib.sha256(json.dumps(settings, separators=(",", ":")).encode()).hexdigest()
    return doc


def inspect_many(root, paths, cancel_event=None, *, workers=4):
    """Inspect independent originals with a bounded queue, preserving path order."""
    if type(workers) is not int or not 1 <= workers <= 8:
        raise ValueError("workers must be between 1 and 8")
    if workers == 1:
        return [inspect(root, path, cancel_event) for path in paths]
    paths = iter(paths)
    results, pending = [], deque()
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="spec-inspect") as pool:
        def enqueue():
            try:
                path = next(paths)
            except StopIteration:
                return False
            pending.append(pool.submit(inspect, root, path, cancel_event))
            return True
        for _ in range(workers * 2):
            if not enqueue():
                break
        while pending:
            results.append(pending.popleft().result())
            enqueue()
    return results


def _unit(status, **extra):
    return dict(status=status, **extra)


def _text_unit(text, **extra):
    data = text.encode("utf-8")
    if len(data) > MAX_TEXT:
        raise ValueError("LIMIT_EXCEEDED")
    return _unit("EXTRACTED" if text.strip() else "EMPTY_CONFIRMED", charCount=len(text),
                 textSha256=hashlib.sha256(data).hexdigest(), **extra)


def _markdown_units(stream, want, cancel_event=None):
    """Hash requested LF-delimited blocks without loading the whole source."""
    wanted = set(want)
    if not wanted:
        return
    last_wanted = max(wanted)
    number, first, last, chars, content = 1, 1, 0, 0, False
    digest = hashlib.sha256()

    def result():
        return _unit("EXTRACTED" if content else "EMPTY_CONFIRMED", charCount=chars,
                     textSha256=digest.hexdigest(), firstLine=first, lastLine=last)

    for last, raw in enumerate(_bounded_lines(stream), 1):
        if cancel_event is not None and cancel_event.is_set():
            return
        number = (last - 1) // MD_BLOCK_LINES + 1
        if number > last_wanted:
            return
        if number in wanted:
            # Match the inventory's LF line count and normalize CRLF to LF.
            line = raw[:-1] if raw.endswith(b"\n") else raw
            if raw.endswith(b"\r\n"):
                line = line[:-1]
            text = line.decode("utf-8")
            if last != first:
                digest.update(b"\n")
                chars += 1
            digest.update(text.encode("utf-8"))
            chars += len(text)
            content = content or bool(text.strip())
        if last % MD_BLOCK_LINES == 0:
            if number in wanted:
                yield number, result()
            if number == last_wanted:
                return
            first, chars, content = last + 1, 0, False
            digest = hashlib.sha256()
    if last == 0:
        if 1 in wanted:
            yield 1, result()
    elif last % MD_BLOCK_LINES and number in wanted:
        yield number, result()


def process_units(root, doc, pending, cancel_event=None, *, source_path=None):
    """Keep a parser failure local to this document and preserve completed units.

    Failed units remain pending on the next import. Cancellation leaves the
    remaining units unrecorded so the caller can report the interrupted range.
    """
    wanted, completed = list(pending), set()
    try:
        for number, result in _process_units(root, doc, wanted, cancel_event, source_path=source_path):
            completed.add(number)
            yield number, result
    except IndexCancelled:
        return
    except (OSError, ValueError, IndexError, KeyError, ET.ParseError, zipfile.BadZipFile) as error:
        for number in wanted:
            if number not in completed:
                yield number, _unit("FAILED", error=type(error).__name__)


def _process_units(root, doc, pending, cancel_event=None, *, source_path=None):
    """Yield (unit number, result) for requested 1-based unit numbers. One unit in memory at a time."""
    path = Path(source_path) if source_path is not None else Path(root) / doc["relativePath"]
    fmt, want = doc["format"], sorted(pending)
    if not want:
        return
    def open_source():
        if source_path is not None:
            return open_checked(path.parent.parent, "originals/" + path.name)
        return open_checked(root, doc["relativePath"])
    if fmt == "pdf":
        from pypdf import PdfReader
        with open_source() as stream:
            reader = PdfReader(stream)
            for n in want:
                if cancel_event is not None and cancel_event.is_set():
                    return
                try:
                    page = reader.pages[n - 1]
                    text = page.extract_text() or ""
                    if cancel_event is not None and cancel_event.is_set():
                        return
                    if text.strip():
                        yield n, _text_unit(text)
                        continue
                    res = page.get("/Resources") or {}
                    xobj = res.get("/XObject") or {}
                    images = any((xobj[k].get_object().get("/Subtype") == "/Image") for k in xobj)
                    has_content = page.get("/Contents") is not None
                    if images:
                        yield n, _unit("IMAGE_ONLY", note="figure/table analysis required later")
                    elif not has_content:
                        yield n, _unit("EMPTY_CONFIRMED")
                    else:
                        yield n, _unit("EMPTY_UNKNOWN", note="parser cannot tell blank from non-text content")
                except Exception as e:
                    yield n, _unit("FAILED", error=type(e).__name__)
    elif fmt == "docx":
        with open_source() as stream:
            paragraphs, _ = _docx_units(stream)
        for n in want:
            if cancel_event is not None and cancel_event.is_set():
                return
            text = "".join(node.text or "" if node.tag == W + "t" else "\t" if node.tag == W + "tab" else ""
                           for node in paragraphs[n - 1].iter())
            yield n, _text_unit(text)
    else:
        with open_source() as stream:
            yield from _markdown_units(stream, want, cancel_event)


def verify_units(doc, results):
    """Compare expected unit set 1..N with persisted results."""
    expected = doc["expectedUnitCount"]
    nums = [r["unit"] for r in results]
    seen = set(nums)
    return dict(
        missing=[n for n in range(1, expected + 1) if n not in seen],
        duplicate=sorted(n for n, count in Counter(nums).items() if count > 1),
        outOfRange=sorted(n for n in seen if n < 1 or n > expected))


def _atomic(path, data):
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def _load_units(ledger_dir):
    """Last-record-wins by revision and parser settings; ignore torn records."""
    table, path = {}, Path(ledger_dir) / UNITS
    if path.exists():
        with path.open(encoding="utf8", errors="replace") as stream:
            for line in stream:
                try:
                    rec = json.loads(line)
                    key = (rec["revisionId"], rec["processingKey"])
                    table.setdefault(key, {})[rec["unit"]] = rec
                except (ValueError, KeyError, TypeError):
                    continue
    return table


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_references(references, docs):
    """Record declared references. Nothing is fetched; a reference resolves only to an inventoried document."""
    by_path = {d["relativePath"]: d for d in docs}
    by_id = {d["documentId"]: d for d in docs}
    listed, unresolved = [], []
    for ref in references:
        rec = dict(referenceText=ref.get("referenceText", ""), declaredVersion=ref.get("version"),
                   relativePath=ref.get("relativePath"))
        source_id, source_path = ref.get("fromDocumentId"), ref.get("fromPath")
        id_source, path_source = by_id.get(source_id), by_path.get(source_path)
        source_conflict = bool(source_id and source_path and
                               (not id_source or not path_source or id_source["documentId"] != path_source["documentId"]))
        src = None if source_conflict else id_source or path_source
        rec["fromDocumentId"] = src["documentId"] if src else ref.get("fromDocumentId")
        target = by_path.get(ref.get("relativePath")) if ref.get("relativePath") else None
        version = rec["declaredVersion"]
        if source_conflict:
            reason = "source document ID and path do not match"
        elif src is None:
            reason = "source not in inventory"
        elif target is None:
            reason = "target not in inventory"
        elif target.get("status") not in ("REGISTERED", "IMPORTED", "PARTIAL", "UNSUPPORTED") or not target.get("sha256"):
            reason = f"target {target['status']}"
        elif version and version not in (target.get("revisionId"), target.get("sha256")):
            reason = "declared version does not match target revision"
        else:
            reason = None
        if reason is None:
            rec.update(status="RESOLVED", targetDocumentId=target["documentId"],
                       targetRevisionId=target["revisionId"], retrievable=True)
        else:
            rec.update(status="UNRESOLVED", retrievable=False,
                       reason=reason)
            unresolved.append(dict(fromDocumentId=rec["fromDocumentId"], referenceText=rec["referenceText"],
                                   status="UNRESOLVED"))
        listed.append(rec)
    return listed, unresolved


def run(root, spec_roots=("specs",), files=(), ledger_dir=None, *, dry_run=False,
        cancel_event=None, max_units=None, project_id=None, profile_id="default", references=(), now=None):
    if ledger_dir is None:
        import security_confidentiality
        for name in (LEDGER, UNITS, LEDGER + ".tmp"):
            security_confidentiality.check_relative_path(root, ".sael/inventory/" + name)
    if dry_run:
        return _run(root, spec_roots, files, ledger_dir, dry_run=True, cancel_event=cancel_event,
                    max_units=max_units, project_id=project_id, profile_id=profile_id, references=references, now=now)
    from project_write_lock import project_lock
    with project_lock(root, "inventory.lock"):
        return _run(root, spec_roots, files, ledger_dir, cancel_event=cancel_event, max_units=max_units,
                    project_id=project_id, profile_id=profile_id, references=references, now=now)


def _run(root, spec_roots=("specs",), files=(), ledger_dir=None, *, dry_run=False,
        cancel_event=None, max_units=None, project_id=None, profile_id="default", references=(), now=None):
    """Inventory + import. dry_run never writes. max_units simulates a bounded/interrupted run."""
    root = Path(root).resolve()
    ledger_dir = Path(ledger_dir) if ledger_dir else root / ".sael" / "inventory"
    acquired = now or _now()
    project_id = project_id or root.name
    rels, discovery = discover(root, spec_roots, files)
    docs = inspect_many(root, rels, cancel_event)
    for d in docs:
        d["acquiredAt"] = acquired
    owners = {}
    for d in docs:
        owners.setdefault(d["documentId"], []).append(d)
    for same in owners.values():
        if len(same) > 1:
            for d in same:
                d.update(status="BLOCKED")
                d["diagnostics"].append(dict(code="ID_CONFLICT", note="same documentId for different sources: "
                                             + ", ".join(sorted(x["relativePath"] for x in same))))
    stored = _load_units(ledger_dir) if ledger_dir.exists() else {}
    stored_revisions = {key[0] for key in stored}
    prior, history = {}, []
    if (ledger_dir / LEDGER).exists():
        previous = json.loads((ledger_dir / LEDGER).read_text("utf8"))
        prior = {d["documentId"]: d for d in previous["documents"]}
        history = list(previous.get("history", []))
    revision_hashes = {}
    for record in [*prior.values(), *history, *docs]:
        if record.get("revisionId") and record.get("sha256"):
            revision_hashes.setdefault(record["revisionId"], set()).add(record["sha256"])
    for d in docs:
        if len(revision_hashes.get(d.get("revisionId"), ())) > 1:
            d.update(status="BLOCKED")
            d["diagnostics"].append(dict(code="REVISION_ID_CONFLICT"))
    by_hash = {}
    for d in docs:
        if "sha256" in d:
            by_hash.setdefault(d["sha256"], []).append(d["relativePath"])
        old = prior.get(d["documentId"])
        if old and old.get("sha256") and d.get("sha256") and old["sha256"] != d["sha256"]:
            if old.get("revisionId") == d.get("revisionId"):
                d.update(status="BLOCKED")
                if not any(x["code"] == "REVISION_ID_CONFLICT" for x in d["diagnostics"]):
                    d["diagnostics"].append(dict(code="REVISION_ID_CONFLICT"))
            elif not any(h["documentId"] == d["documentId"] and h["sha256"] == old["sha256"] for h in history):
                history.append(dict(documentId=d["documentId"], revisionId=old.get("revisionId"),
                                    sha256=old["sha256"], archivePath=old.get("archivePath"),
                                    note="superseded; not current"))
    for d in docs:
        if "sha256" in d and len(by_hash[d["sha256"]]) > 1:
            d["aliasCandidates"] = [p for p in by_hash[d["sha256"]] if p != d["relativePath"]]
    reprocessed, budget = 0, max_units
    if not dry_run:
        ledger_dir.mkdir(parents=True, exist_ok=True)
    cancelled = any(d["status"] == "CANCELLED" for d in docs)
    for d in docs:
        source_path = None
        if not dry_run and d.get("sha256") and d["status"] not in ("STALE", "CANCELLED"):
            try:
                source_path, _ = pin_source(root, d["relativePath"], d["sha256"], ledger_dir,
                                            MAX_DOCUMENT, cancel_event)
                d["archivePath"] = "originals/" + d["sha256"]
            except SourceChanged:
                d.update(status="STALE")
                d["diagnostics"].append(dict(code="CHANGED_DURING_READ"))
            except IndexCancelled:
                d.update(status="CANCELLED")
                d["diagnostics"].append(dict(code="CANCELLED"))
                cancelled = True
            except (OSError, ValueError) as exc:
                d.update(status="BLOCKED")
                d["diagnostics"].append(dict(code="ARCHIVE_ERROR", note=str(exc)))
        if d["status"] != "REGISTERED":
            continue
        rid, total = d["revisionId"], d["expectedUnitCount"]
        cache_key = (rid, d["processingKey"])
        done = {n: r for n, r in stored.get(cache_key, {}).items()
                if r["status"] in DONE_UNIT and 1 <= n <= total}
        pending = [n for n in range(1, total + 1) if n not in done]
        results = dict(done)
        if dry_run:
            d["status"], d["pendingUnits"] = "REGISTERED", len(pending)
            d["units"] = []
            continue
        d["status"] = "IMPORTING"
        reprocessed += len(pending) if rid in stored_revisions else 0
        if budget is not None:
            pending_run = pending[:max(budget, 0)]
        else:
            pending_run = pending
        unit_path = ledger_dir / UNITS
        needs_separator = False
        if unit_path.exists() and unit_path.stat().st_size:
            with unit_path.open("rb") as stream:
                stream.seek(-1, os.SEEK_END)
                needs_separator = stream.read(1) != b"\n"
        with unit_path.open("a", encoding="utf8") as log:
            if needs_separator:
                log.write("\n")
            tick = time.perf_counter()
            for n, res in process_units(root, d, pending_run, cancel_event, source_path=source_path):
                elapsed, tick = time.perf_counter() - tick, time.perf_counter()
                rec = dict(revisionId=rid, processingKey=d["processingKey"], unit=n,
                           elapsedMs=round(elapsed * 1000, 3), **res)
                log.write(json.dumps(rec, ensure_ascii=True) + "\n")
                log.flush()
                os.fsync(log.fileno())
                results[n] = rec
                stored.setdefault(cache_key, {})[n] = rec
        if budget is not None:
            budget -= len(pending_run)
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
        d["units"] = [results[n] for n in sorted(results)]
        check = verify_units(d, d["units"])
        remaining = [n for n in range(1, total + 1) if results.get(n, {}).get("status") not in DONE_UNIT]
        d["verification"] = check
        d["unprocessedRanges"] = _ranges(remaining)
        d["status"] = ("IMPORTED" if not remaining and not any(check.values())
                       else "CANCELLED" if cancelled else "PARTIAL")
        if not cancelled:
            try:
                current_hash, _ = checked_hash(root, d["relativePath"], MAX_DOCUMENT, cancel_event)
                if current_hash != d["sha256"]:
                    raise SourceChanged("CHANGED_DURING_READ")
            except (OSError, ValueError):
                d.update(status="STALE")
                d["diagnostics"].append(dict(code="CHANGED_DURING_READ"))
            except IndexCancelled:
                d.update(status="CANCELLED")
                d["diagnostics"].append(dict(code="CANCELLED"))
                cancelled = True
    listed, unresolved = resolve_references(references, docs)
    snapshot = sorted((d["relativePath"], d.get("sha256", d["status"])) for d in docs)
    snap_key = json.dumps(snapshot)
    manifest = dict(schema="candidate/inventory-v1", projectId=project_id, profileId=profile_id,
                    snapshotId=_id("SNAP", snap_key, 12),
                    inventoryId=_id("INV", json.dumps([project_id, profile_id, snap_key]), 12),
                    acquiredAt=acquired, documents=docs, referenceDocuments=listed,
                    unresolvedReferences=unresolved, history=history, discovery=discovery,
                    dryRun=dry_run, reprocessedUnits=reprocessed,
                    summary=_summary(docs),
                    notice="IMPORTED means text extraction only; not semantic requirement coverage.")
    if not dry_run:
        _atomic(ledger_dir / LEDGER, json.dumps(manifest, ensure_ascii=True, indent=1).encode())
    return manifest


def _ranges(nums):
    out = []
    for n in nums:
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def _summary(docs):
    counts, units = {}, {}
    for d in docs:
        counts[d["status"]] = counts.get(d["status"], 0) + 1
        for u in d.get("units", ()):
            units[u["status"]] = units.get(u["status"], 0) + 1
    return dict(documentStatus=counts, unitStatus=units)


def read_inventory_manifest(root):
    """Read the default ledger without following project links."""
    import security_confidentiality
    try:
        with security_confidentiality.open_checked(root, ".sael/inventory/" + LEDGER) as stream:
            raw = stream.read(64 * 1024 * 1024 + 1)
    except FileNotFoundError:
        return None
    if len(raw) > 64 * 1024 * 1024:
        raise ValueError("inventory ledger exceeds viewer limit")
    return json.loads(raw)


def inventory_page(root, document_id=None, offset=0, limit=100):
    """Read the default ledger without opening or modifying source documents."""
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("invalid inventory page")
    manifest = read_inventory_manifest(root)
    if manifest is None:
        return dict(available=False, documents=[], units=[], total=0)
    docs = manifest["documents"]
    if document_id is None:
        items = docs
        page = [dict((k, v) for k, v in d.items() if k != "units") for d in items[offset:offset + limit]]
        units = []
    else:
        doc = next((d for d in docs if d["documentId"] == document_id), None)
        if doc is None:
            raise KeyError("unknown document")
        items = doc.get("units", [])
        page, units = [], items[offset:offset + limit]
    return dict(available=True, inventoryId=manifest["inventoryId"], snapshotId=manifest["snapshotId"],
                summary=manifest["summary"], documents=page, units=units, total=len(items),
                offset=offset, nextOffset=offset + limit if offset + limit < len(items) else None)


def original_pdf(root, document_id):
    """Return only the registered PDF revision, after verifying the original bytes."""
    import security_confidentiality
    manifest = read_inventory_manifest(root)
    doc = next((d for d in (manifest or {}).get("documents", []) if d["documentId"] == document_id), None)
    if not doc:
        raise KeyError("unknown inventory document")
    if doc.get("format") != "pdf" or not doc.get("sha256"):
        raise ValueError("registered PDF required")
    with security_confidentiality.open_checked(root, doc["relativePath"]) as stream:
        data = stream.read(MAX_DOCUMENT + 1)
    if len(data) > MAX_DOCUMENT:
        raise ValueError("PDF exceeds viewer limit")
    if hashlib.sha256(data).hexdigest() != doc["sha256"]:
        raise ValueError("original changed; resume inventory first")
    return data


class InventoryJobs:
    """Bounded local jobs. The inventory ledger remains the resumable source of truth."""
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = OrderedDict()

    def start(self, root, snapshot, profile):
        root = str(Path(root).resolve())
        with self.lock:
            for job in self.jobs.values():
                if job["root"] == root and job["state"] == "RUNNING":
                    raise ValueError("inventory job already running")
            while len(self.jobs) >= 32:
                old = next((k for k, j in self.jobs.items() if j["state"] != "RUNNING"), None)
                if old is None:
                    raise ValueError("inventory job queue is full")
                del self.jobs[old]
            jid = "INVJOB-" + uuid.uuid4().hex.upper()
            job = dict(root=root, snapshot=snapshot, state="RUNNING", cancel=threading.Event())
            self.jobs[jid] = job

        def work():
            try:
                prior = read_inventory_manifest(root)
                options = {}
                if prior:
                    options["files"] = [d["relativePath"] for d in prior["documents"]]
                    options["project_id"] = prior.get("projectId")
                    options["references"] = [
                        dict(fromDocumentId=r.get("fromDocumentId"), referenceText=r.get("referenceText"),
                             version=r.get("declaredVersion"), relativePath=r.get("relativePath"))
                        for r in prior.get("referenceDocuments", [])]
                result = run(root, cancel_event=job["cancel"], profile_id=profile, **options)
                state = "CANCELLED" if job["cancel"].is_set() else "COMPLETED"
                with self.lock:
                    job.update(state=state, summary=result["summary"], inventoryId=result["inventoryId"])
            except Exception as exc:
                with self.lock:
                    job.update(state="FAILED", error=type(exc).__name__)

        threading.Thread(target=work, name="sael-inventory", daemon=True).start()
        return jid

    def status(self, jid, root, snapshot, cancel=False):
        with self.lock:
            job = self.jobs.get(jid)
            if not job or job["root"] != str(Path(root).resolve()) or job["snapshot"] != snapshot:
                raise KeyError("unknown inventory job")
            if cancel and job["state"] == "RUNNING":
                job["cancel"].set()
            return dict(jobId=jid, state=job["state"], cancelRequested=job["cancel"].is_set(),
                        summary=job.get("summary"), error=job.get("error"), inventoryId=job.get("inventoryId"))

    def active(self, root, snapshot):
        root = str(Path(root).resolve())
        with self.lock:
            return next((jid for jid, job in self.jobs.items()
                         if job["root"] == root and job["snapshot"] == snapshot
                         and job["state"] == "RUNNING"), None)


INVENTORY_JOBS = InventoryJobs()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--specs", nargs="*", default=["specs"])
    parser.add_argument("--file", nargs="*", default=[])
    parser.add_argument("--ledger")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--project-id")
    parser.add_argument("--profile-id", default="default")
    parser.add_argument("--references", help="JSON file: list of {fromPath, referenceText, version, relativePath}")
    args = parser.parse_args()
    refs = json.loads(Path(args.references).read_text("utf8")) if args.references else []
    report = run(args.project, args.specs, args.file, args.ledger, dry_run=args.dry_run,
                 project_id=args.project_id, profile_id=args.profile_id, references=refs)
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
