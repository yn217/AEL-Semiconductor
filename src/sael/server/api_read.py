"""Read-only OpenAPI v1 view. Build once per published snapshot."""

from sael.project.resources import RESOURCE_ROOT
from collections import defaultdict, OrderedDict
from concurrent.futures import Future
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import threading

from model_loader import fields, profiles
from interval_index import IntervalIndex
from source_index import Changed, PAGE

INVENTORY_MAX_LINES = 200_000
SOURCE_UNIT_FIELDS = frozenset({"id", "artifactRef", "kind", "ordinal", "parentUnitId", "startLine", "endLine",
                                "startColumn", "endColumn", "contentDigest", "empty", "anchorRefs", "disposition",
                                "level", "row", "column"})


class RequestError(Exception):
    pass


def require(ok, status=400, message="Invalid query"):
    if not ok:
        raise RequestError(status, message)


def number(value):
    require(re.fullmatch("[1-9][0-9]{0,14}", value))
    return int(value)


class View:
    def __init__(self, model):
        self.model = model
        self.typed_components = model.typed_components
        self.snapshot = model.snapshot_id
        self.created = datetime.now(timezone.utc).isoformat()
        self.key = secrets.token_bytes(32)
        self.records = {}
        self.outgoing = defaultdict(list)
        self.incoming = defaultdict(list)
        self.by_anchor = defaultdict(list)
        self.intervals = defaultdict(list)
        self.patterns = defaultdict(list)
        self.matrix = []
        unavailable_specs = []
        self.reviewed = {r["targetId"] for r in model.by_kind.get("Review", [])}
        self.denied = {d["entityId"] for d in model.diagnostics if d["ruleId"] == "SEC-001"}
        for rid, r in sorted(model.records.items()):
            scope = profiles(r)
            if scope and model.profile not in scope:
                continue
            self.records[rid] = r
            if r["kind"] == "Artifact" and r.get("artifactKind") == "spec" and rid not in model.sources:
                unavailable_specs.append(rid)
            if r["kind"] == "Trace":
                self.outgoing[r["from"]["id"]].append(r)
                self.incoming[r["to"]["id"]].append(r)
                for a in r["anchors"]:
                    self.by_anchor[a["anchorId"]].append(r)
            elif r["kind"] == "Requirement":
                for aid in r["sourceAnchors"]:
                    self.by_anchor[aid].append(r)
            elif r["kind"] == "VerificationPattern":
                for req in [None, *r["requirements"]]:
                    self.patterns[req].append(r)
            elif r["kind"] == "Anchor" and rid in model.anchor_spans:
                s = model.anchor_spans[rid]
                self.intervals[r["artifact"]].append(
                    ((s["startLine"], s["startColumn"]), (s["endLine"], s["endColumn"]), rid))
        # Records are visited in ID order. Snapshot publication fixes source
        # availability, so each inventory page can reuse this small index.
        self.unavailable_specs = tuple(unavailable_specs)
        self.interval_indexes = {}
        for art, spans in self.intervals.items():
            spans.sort()
            self.interval_indexes[art] = IntervalIndex(spans)
        self.inventory_spans = self._inventory_spans(self.records)
        for r in self.records.values():
            if r["kind"] == "Requirement":
                self.matrix.append(self._row(r))
        self.lock = threading.Lock()
        self.inventory_lock = threading.Lock()
        self.inventory_cache = OrderedDict()
        self.inventory_builds = {}
        self.inventory_slots = threading.BoundedSemaphore(2)
        self.plan_lock = threading.Lock()
        self.plan_projection = None
        self.assessment_projection = None
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.execute("CREATE VIRTUAL TABLE hits USING fts5(id,kind UNINDEXED,title,body, tokenize='trigram')")
        with self.db:
            self.db.executemany("INSERT INTO hits VALUES (?,?,?,?)", self._entries())

    def _entries(self):
        for rid, r in self.records.items():
            body = [str(r.get(k, "")) for k in ("statement", "rationale", "condition", "symbol")]
            for key, field in (("expected", "expected"), ("stimulus", "action"), ("acceptance", "expected")):
                body.extend(x[field] for x in r.get(key, []))
            yield rid, r["kind"], r["title"], " ".join(body).casefold()
        for d in self.model.diagnostics:
            yield d["entityId"], "Diagnostic", d["ruleId"], d["message"].casefold()

    def _search(self, p, offset, limit):
        q = p.get("q", "").strip().casefold()
        require(q and len(q) <= 512)
        if len(q) < 3:
            where = "instr(lower(id || ' ' || title || ' ' || body), ?) > 0"
            args = [q]
        else:
            where = "hits MATCH ?"
            args = ['"' + q.replace('"', '""') + '"']
        if "kind" in p:
            where += " AND kind = ?"
            args.append(p["kind"])
        with self.lock:
            rows = self.db.execute(
                "SELECT id,kind,title,substr(body,1,200) FROM hits WHERE " + where +
                " ORDER BY lower(id)=? DESC,lower(title)=? DESC,id,rowid LIMIT ? OFFSET ?",
                [*args, q, q, limit+1, offset]).fetchall()
        return [dict(entityId=k, kind=t, title=name, excerpt=b) for k,t,name,b in rows]

    def _state(self, t):
        rid = t["id"]
        if rid in self.reviewed and (rid not in self.model.reviews or rid not in self.model.valid_traces):
            return "stale"
        review = self.model.reviews.get(rid, {})
        state = review.get("decision", "proposed")
        return "reproposed" if state == "proposed" and review.get("reproposalOf") else state

    def _row(self, r):
        cells = []
        for rel in r["requiredRelations"]:
            counts = dict(approved=0, proposed=0, reproposed=0, deferred=0, stale=0, missing=0)
            for t in self.outgoing.get(r["id"], []):
                if t["relation"] != rel:
                    continue
                state = self._state(t)
                if state != "rejected":
                    counts[state if t["id"] in self.model.valid_traces or state == "stale" else "missing"] += 1
            if not any(counts.values()):
                counts["missing"] = 1
            cells.append(dict(relation=rel, applicability="applicable", **counts))
        return dict(requirementId=r["id"], title=r["title"], profileId=self.model.profile,
                    executionAudit=getattr(self.model, "execution_audit", {}).get(r["id"]),
                    cells=cells, executionState=getattr(self.model, "execution", {}).get(r["id"], "not_run") if cells else "NA")

    def _at(self, art, start, end):
        index = self.interval_indexes.get(art)
        if index is None:
            return
        # Preserve inclusion of anchors beginning at the queried end coordinate.
        stop = (end[0], end[1] + 1)
        for _, _, aid in index.overlap(start, stop):
            yield from self.by_anchor.get(aid, [])

    def _source(self, rid):
        require(rid not in self.denied, 403, "Source access denied")
        require(self.records.get(rid, {}).get("kind") == "Artifact", 404, "Unknown artifact")
        require(rid in self.model.sources, 422, "Unresolved source")
        return self.model.sources[rid]

    @staticmethod
    def _inventory_spans(records):
        """Group requirement anchors once per snapshot, independent of artifact requests."""
        grouped = defaultdict(list)
        for record in records.values():
            if record.get("kind") != "Requirement":
                continue
            # A generated draft is a candidate. Its evidence must not clear
            # the source inventory's unprocessed queue before adoption.
            proposal = (record.get("extensions") or {}).get("aiProposal")
            if record.get("lifecycle") == "draft" and isinstance(proposal, dict) and proposal.get("status") == "candidate":
                continue
            for aid in record.get("sourceAnchors", []):
                anchor = records.get(aid)
                span = ((anchor or {}).get("snapshot") or {}).get("span")
                if (anchor and anchor.get("artifact") and anchor.get("valid") is not False
                        and isinstance(span, dict) and all(type(span.get(k)) is int for k in
                            ("startLine", "startColumn", "endLine", "endColumn"))):
                    grouped[anchor["artifact"]].append((aid, span))
        return grouped

    def _source_inventory(self, artifact, source):
        """Build once per immutable snapshot, with bounded concurrent builds."""
        import source_inventory
        require(source.lines <= INVENTORY_MAX_LINES, 422, "Specification exceeds the inventory line limit")
        require(source.stamp[2] <= 128 * 1024**2, 422, "Specification exceeds the inventory byte limit")
        # Cached results cannot hide a source replaced after snapshot publication.
        with source.path.open("rb") as stream:
            source.check(stream)
        with self.inventory_lock:
            if artifact in self.inventory_cache:
                self.inventory_cache.move_to_end(artifact)
                return self.inventory_cache[artifact]
            future = self.inventory_builds.get(artifact)
            owner = future is None
            if owner:
                future = self.inventory_builds[artifact] = Future()
        if not owner:
            return future.result()
        try:
            with self.inventory_slots:
                lines = source_inventory.IndexedLines(source)
                spans = self.inventory_spans.get(artifact, ())
                try:
                    built = source_inventory.build_paged(artifact, lines, spans)
                except ValueError as exc:
                    if str(exc) == "Line window exceeds 1 MiB":
                        raise RequestError(422, "Specification line exceeds the inventory window") from exc
                    raise
                with source.path.open("rb") as stream:
                    source.check(stream)
        except BaseException as exc:
            with self.inventory_lock:
                self.inventory_builds.pop(artifact, None)
                future.set_exception(exc)
            raise
        with self.inventory_lock:
            self.inventory_cache[artifact] = built
            while len(self.inventory_cache) > 2:
                self.inventory_cache.popitem(last=False)
            self.inventory_builds.pop(artifact, None)
            future.set_result(built)
        return built

    def _trace(self, p):
        direction = p.get("direction", "both")
        require(direction in ("both", "in", "out"))
        entity = p.get("entity")
        direct = {}

        def add_edges(rid, field=None):
            for side, index, ignore in (("from",self.outgoing,"in"), ("to",self.incoming,"out")):
                if direction == ignore:
                    continue
                for t in index.get(rid, []):
                    if not field or t[side].get("fieldId") == field:
                        direct[t["id"]] = (t, side == "to", [])

        if entity:
            require(not {"artifact", "line", "column"}.intersection(p))
            require(entity in self.records, 404, "Unknown entity")
            require("fieldId" not in p or p["fieldId"] in fields(self.records[entity]), 404, "Unknown field")
            add_edges(entity, p.get("fieldId"))
        else:
            require("entity" not in p and "fieldId" not in p and {"artifact","line","column"} <= p.keys())
            art = p["artifact"]
            line, col = number(p["line"]), number(p["column"])
            source = self._source(art)
            require(line <= source.lines and col <= len(source.read(line, 1)[0]) + 1)
            for r in self._at(art, (line,col), (line,col)):
                if r["kind"] == "Requirement":
                    add_edges(r["id"])
                elif direction != "out":
                    direct[r["id"]] = (r, True, [])
        links = dict(direct)
        for t, reverse, _ in direct.values():
            mid = t["from" if reverse else "to"]["id"]
            if self.records.get(mid, {}).get("kind") == "VerificationPattern":
                index = self.incoming if reverse else self.outgoing
                for u in index.get(mid, []):
                    links.setdefault(u["id"], (u, reverse, [t["id"]]))
        return sorted(links.values(), key=lambda v: (bool(v[2]), v[0]["id"]))

    def _link(self, t, reverse, path):
        target = t["from" if reverse else "to"]
        spans = []
        for item in sorted(t["anchors"], key=lambda x:x["order"]):
            aid = item["anchorId"]
            a = self.records.get(aid)
            if not a or a["kind"] != "Anchor":
                continue
            ref = dict(anchorId=aid, artifactId=a["artifact"], role=item["role"])
            if aid in self.model.anchor_spans:
                ref["span"] = self.model.anchor_spans[aid]
            spans.append(ref)
        if t["id"] in self.model.valid_traces:
            state = "resolved"
        elif any(ref["anchorId"] in self.model.ambiguous_anchors for ref in spans):
            state = "ambiguous"
        elif any("span" in ref for ref in spans):
            state = "partial"
        else:
            state = "missing"
        link = dict(id=t["id"], relation=t["relation"], direct=not path, reviewState=self._state(t),
                    resolutionState=state, targetId=target["id"], spans=spans,
                    path=path + [t["id"]], rationale=t["rationale"])
        if "fieldId" in target:
            link["targetFieldId"] = target["fieldId"]
        if self.records.get(target["id"], {}).get("kind") == "Artifact":
            link["targetArtifactId"] = target["id"]
        return link

    def get(self, path, params):
        try:
            return self._get(path, params)
        except RequestError as e:
            code, message = e.args
        except (Changed, FileNotFoundError):
            code, message = 409, "Source changed; refresh snapshot"
        except PermissionError:
            code, message = 403, "Access denied"
        except ValueError:
            code, message = 422, "Unreadable source window"
        return code, dict(code=f"HTTP_{code}", message=message, diagnosticId=None, retryable=code==409, details={})

    def _get(self, path, p):
        m = self.model
        require(path.startswith("/api/v1/"), 404, "Unknown route")
        route, _, rid = path[8:].partition("/")
        current = path == "/api/v1/snapshots/current"
        require(p.get("profile") and (current or p.get("snapshot")))
        require(p["profile"] == m.profile and (current or p["snapshot"] == self.snapshot), 409, "Snapshot/profile conflict")
        require(all(v and "\x00" not in v for v in p.values()))
        limit = number(p.get("limit", "100"))
        require(limit <= 500)
        identity = json.dumps([path, {k:v for k,v in p.items() if k != "cursor"}], sort_keys=True)

        def cursor(n):
            sig = hmac.new(self.key, (identity+str(n)).encode(), hashlib.sha256).hexdigest()
            return f"{n}.{sig}"

        offset = 0
        if "cursor" in p:
            offset = number(p["cursor"].partition(".")[0])
            require(p["cursor"].isascii() and hmac.compare_digest(cursor(offset), p["cursor"]))
        following = None

        def page(items, skip=offset, size=limit):
            nonlocal following
            if len(items) > skip + size:
                following = cursor(offset + size)
            return items[skip:skip+size]

        if current:
            data = dict(snapshotId=self.snapshot, profileId=m.profile, revision=self.snapshot,
                        dirty=bool(m.stale), createdAt=self.created,
                        indexState="failed" if m.fatal else "ready" if m.complete else "partial")
        elif route in ("entities","evidence") and rid:
            data = self.records.get(rid)
            require(data and (route != "evidence" or data["kind"]=="EvidenceRun"),404,"Unknown record")
            if data["kind"] == "Component" and rid in self.typed_components:
                data = dict(data, typedComponent=self.typed_components[rid])
        elif route in ("source", "documents") and rid:
            source = self._source(rid)
            data = dict(artifactId=rid, contentHash=source.hash)
            if route == "source":
                first = number(p.get("start", "1"))
                last = number(p["end"]) if "end" in p else min(source.lines, first + PAGE - 1)
                require(first <= last <= source.lines and last-first < PAGE)
                data.update(startLine=first, endLine=last, totalLines=source.lines,
                            parseLevel="L0", text="\n".join(source.read(first, last-first+1)))
            else:
                require(self.records[rid]["artifactKind"] == "spec",422,"Not a specification")
                blocks = []
                for n, text in enumerate(source.read(offset+1, min(limit,PAGE)), offset+1):
                    ids = {r["id"] for r in self._at(rid,(n,1),(n,len(text)+1)) if r["kind"]=="Requirement"}
                    span = dict(startLine=n, endLine=n, startColumn=1, endColumn=len(text)+1)
                    blocks.append(dict(blockId=f"{rid}:{n}",kind="line",text=text,
                                       sourceSpan=span, requirementIds=sorted(ids)))
                if offset+len(blocks) < source.lines:
                    following = cursor(offset+len(blocks))
                data["blocks"] = blocks
        elif route == "reference-scoreboard" and rid == "registered":
            from sael.verification.reference_scoreboard_project import project_view
            require(not (set(p) - {"snapshot", "profile"}), 400, "Invalid registered scoreboard query")
            if getattr(m, "root", None) is None:
                from sael.verification import reference_scoreboard
                data = dict(reference_scoreboard.view({}, [], [], None, self.snapshot, m.profile),
                            registration=dict(status="unknown", reason="not_registered"))
            else:
                data = project_view(m.root, self.snapshot, m.profile)
        elif rid:
            raise RequestError(404, "Unknown resource")
        elif route == "trace":
            data = dict(selectedEntityId=p.get("entity"), links=[self._link(*v) for v in page(self._trace(p))])
        elif route == "trace-neighbors":
            from sael.traceability.trace_neighbors import neighbors
            try:
                data, next_offset = neighbors(self, p, offset, limit)
            except KeyError:
                raise RequestError(404, "Unknown trace entity")
            except ValueError as exc:
                raise RequestError(400, str(exc)) from exc
            if next_offset is not None:
                following = cursor(next_offset)
        elif route == "search":
            data = page(self._search(p, offset, limit), skip=0)
        elif route == "source-inventory":
            import source_inventory
            # Candidate contract (docs/verification-obligation-discovery-contract.md section 2); read-only.
            artifact = p.get("artifact")
            require(artifact, 400, "artifact is required")
            source = self._source(artifact)
            require(self.records[artifact].get("artifactKind") == "spec", 422, "Not a specification")
            built = self._source_inventory(artifact, source)
            disposition = p.get("disposition")
            require(disposition is None or disposition in ("extracted", "partial", "unprocessed"))
            kind = p.get("kind")
            require(kind is None or kind in source_inventory.UNIT_KINDS)
            unavailable = list(self.unavailable_specs)
            units, total = built["pages"].page(offset, limit, disposition, kind)
            units = [{k: v for k, v in unit.items() if k in SOURCE_UNIT_FIELDS} for unit in units]
            if total > offset + limit:
                following = cursor(offset + limit)
            data = dict({k: v for k, v in built.items() if k != "pages"}, snapshotId=self.snapshot, profileId=m.profile, contentHash=source.hash,
                        complete=built["complete"] and not unavailable, unavailableArtifacts=unavailable, units=units)
        elif route == "engineering-preview":
            from sael.analysis.engineering_preview import evaluate_preview
            raw = p.get("records", "{}")
            require(len(raw) <= 16000, 400, "Preview input exceeds limit")
            try:
                record = json.loads(raw)
                require(isinstance(record, dict), 422, "Expected preview input")
                data = evaluate_preview(record.get("kind"), record, self.snapshot, m.profile)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                raise RequestError(422, "Invalid engineering preview: " + str(exc)) from exc
        elif route == "defect-regression":
            from sael.review.defect_regression_view import build_regression_review
            raw = p.get("records", "{}")
            require(len(raw) <= 16000, 400, "Defect input exceeds limit")
            try:
                record = json.loads(raw)
                require(isinstance(record, dict) and isinstance(record.get("current"), dict)
                        and record["current"].get("snapshotId") == self.snapshot
                        and record["current"].get("profileId") == m.profile, 409, "Defect scope conflict")
                data = build_regression_review(record["defect"], record.get("occurrence"), record.get("before"),
                    record.get("after"), record.get("baseline"), record["current"], record.get("case"), record.get("fix"))
                data["candidateOnly"] = True
            except (ValueError, TypeError, KeyError) as exc:
                raise RequestError(422, "Invalid defect review: " + str(exc)) from exc
        elif route == "performance-compare":
            from sael.analysis.performance_comparison_preview import compare_pinned
            raw = p.get("records", "{}")
            require(len(raw) <= 16000, 400, "Performance comparison input exceeds limit")
            try:
                record = json.loads(raw)
                require(isinstance(record, dict) and record.get("scopeB") == [self.snapshot, m.profile],
                        409, "Target performance scope conflict")
                data = compare_pinned(record.get("a"), record.get("b"), record.get("scopeA"),
                                      record["scopeB"], record.get("bases"), record.get("cycleDomains"))
                data["candidateOnly"] = True
            except (ValueError, TypeError, KeyError) as exc:
                raise RequestError(422, "Invalid performance comparison: " + str(exc)) from exc
        elif route == "physical-consistency":
            from sael.core.physical_consistency import compare_measurement, power_reduction
            raw = p.get("records", "{}")
            require(len(raw) <= 16000, 400, "Physical comparison input exceeds limit")
            try:
                record = json.loads(raw)
                require(isinstance(record, dict) and isinstance(record.get("expected"), dict)
                        and isinstance(record.get("observed"), dict), 422, "Expected physical records")
                require(all(r.get("profileId") == m.profile and r.get("snapshotId") == self.snapshot
                            for r in (record["expected"], record["observed"])), 409, "Physical scope conflict")
                kind = record.get("kind")
                require(kind in ("measurement", "power_reduction"), 422, "Unknown physical comparison")
                compare = compare_measurement if kind == "measurement" else power_reduction
                data = dict(kind=kind, finding=compare(record["expected"], record["observed"]), candidateOnly=True)
            except (ValueError, TypeError, KeyError) as exc:
                raise RequestError(422, "Invalid physical records: " + str(exc)) from exc
        elif route == "ip-compatibility":
            from sael.core.ip_compat import compare_releases, compatibility_record, record_status
            raw = p.get("records", "{}")
            require(len(raw) <= 16000, 400, "IP comparison input exceeds limit")
            try:
                record = json.loads(raw)
                require(isinstance(record, dict), 422, "Expected release pair")
                report = compare_releases(record["old"], record["new"], record.get("consumer"))
                report["scope"] = dict(snapshotId=self.snapshot, profileId=m.profile)
                data = compatibility_record(report)
                data["recordStatus"] = record_status(record.get("previousRecord"), record["old"], record["new"])
            except (ValueError, TypeError, KeyError) as exc:
                raise RequestError(422, "Invalid IP release pair: " + str(exc)) from exc
        elif route == "bit-mapping":
            from sael.core.bit_mapping import mapping_window
            raw = p.get("records", "{}")
            require(len(raw) <= 16000, 400, "Bit mapping input exceeds limit")
            try:
                record = json.loads(raw)
                require(isinstance(record, dict) and isinstance(record.get("segments"), list)
                        and len(record["segments"]) <= 1000 and isinstance(record.get("widths"), dict),
                        422, "Invalid bit mapping")
                data = mapping_window(record["segments"], record["widths"], record["target"],
                                      record.get("first", 0), record.get("size", 64))
                data["candidateOnly"] = True
            except (ValueError, TypeError, KeyError) as exc:
                raise RequestError(422, "Invalid bit mapping: " + str(exc)) from exc
        elif route == "backpressure":
            from sael.core.backpressure import trace_pressure
            raw = p.get("records", "{}")
            require(len(raw) <= 16000, 400, "Backpressure input exceeds limit")
            try:
                record = json.loads(raw)
                require(isinstance(record, dict) and isinstance(record.get("edges"), list)
                        and len(record["edges"]) <= 2000, 422, "Invalid pressure graph")
                source = record.get("source")
                domains = record.get("domains")
                require(isinstance(source, str) and source and isinstance(domains, dict) and domains,
                        422, "Source and explicit domains are required")
                data = dict(stalled=trace_pressure(record["edges"], source, True, domains),
                            clear=trace_pressure(record["edges"], source, False, domains), candidateOnly=True)
            except (ValueError, TypeError, KeyError) as exc:
                raise RequestError(422, "Invalid pressure graph: " + str(exc)) from exc
        elif route == "transaction-lifecycle":
            from sael.analysis.transaction_lifecycle_view import timeline
            raw = p.get("records", "[]")
            require(len(raw) <= 16000, 400, "Lifecycle input exceeds limit")
            try:
                events = json.loads(raw)
                require(isinstance(events, list) and len(events) <= 500, 422, "Expected up to 500 events")
                data = timeline(events)
                data["candidateOnly"] = True
            except (ValueError, TypeError, KeyError) as exc:
                raise RequestError(422, "Invalid lifecycle input: " + str(exc)) from exc
        elif route == "resource-ownership":
            import resource_ownership as ownership
            raw = p.get("records", "{}")
            require(len(raw) <= 16000, 400, "Ownership input exceeds limit")
            try:
                record = json.loads(raw)
                require(isinstance(record, dict) and isinstance(record.get("contract"), dict), 422, "Invalid ownership input")
                contract = record["contract"]
                require(contract.get("profileId") == m.profile, 409, "Ownership profile conflict")
                refs = contract.get("sourceAnchorRefs", [])
                require(isinstance(refs, list) and refs and all(
                    isinstance(ref, str) and ref not in self.denied and
                    self.records.get(ref, {}).get("kind") == "Anchor" and ref in m.anchor_spans
                    for ref in refs), 422, "Registered source anchors are required")
                for edge in record.get("edges", []):
                    for operation in edge.get("operations", []):
                        ref = operation.get("evidenceRef")
                        if ref and (ref not in self.records or ref in self.denied or
                                    self.records[ref].get("kind") != "Anchor" or ref not in m.anchor_spans):
                            raise RequestError(422, "Unresolved ownership evidence anchor")
                data = ownership.ownership_history(contract, record.get("instance"), record.get("coordinates"),
                                                   record.get("basis"), record.get("edges"))
                data["candidateOnly"] = True
            except (ValueError, TypeError, KeyError) as exc:
                raise RequestError(422, "Invalid ownership input: " + str(exc)) from exc
        elif route == "signal-validity":
            # Read-only candidate evaluation. Source references must be registered anchors.
            import signal_validity as sv
            raw = p.get("records", "{}")
            require(len(raw) <= 16000, 400, "Validity input exceeds limit")
            try:
                record = json.loads(raw)
                require(isinstance(record, dict), 400, "Expected validity input")
                width = record.get("width")
                require(type(width) is int and 1 <= width <= 1000000, 422, "Invalid width")
                contract = sv.parse_contract(record.get("contract"), width)
                require(contract.profileId == m.profile, 409, "Validity profile conflict")
                samples = record.get("samples")
                require(isinstance(samples, list) and len(samples) <= 100, 422, "Invalid samples")
                lines = []
                for ref in contract.sourceAnchorRefs:
                    anchor = self.records.get(ref, {})
                    span = m.anchor_spans.get(ref)
                    if anchor.get("kind") != "Anchor" or not span or ref in self.denied:
                        continue
                    source = self._source(anchor["artifact"])
                    first, last = span["startLine"], span["endLine"]
                    require(last - first < 200, 422, "Validity anchor exceeds line limit")
                    word = re.compile(r"(?<![A-Za-z0-9_$])" + re.escape(contract.validPredicate["signal"]) + r"(?![A-Za-z0-9_$])")
                    for n, line in enumerate((line for start in range(first, last + 1, PAGE)
                                              for line in source.read(start, min(PAGE, last - start + 1))), first):
                        if word.search(line.split("//", 1)[0]):
                            lines.append(dict(path=anchor["artifact"], line=n, anchorRef=ref))
                for sample in samples:
                    require(isinstance(sample, dict) and isinstance(sample.get("eventRef"), str)
                            and isinstance(sample.get("signals"), dict), 422, "Invalid sample")
                scope = {k: record[k] for k in ("domainRef", "phase") if isinstance(record.get(k), str)}
                scope["profileId"] = m.profile
                capabilities = record.get("capabilities")
                require(capabilities is None or (isinstance(capabilities, list)
                        and all(c in sv.KINDS for c in capabilities)), 422, "Invalid capabilities")
                diags = sv.check_static(contract, signal_widths=sv.observed_widths(samples), scope=scope,
                                        capabilities=capabilities)
                if any(d["obligationId"] is None for d in diags):
                    data = dict(rows=[], diagnostics=diags, aggregate="not_run", truncated=False, candidateOnly=True)
                else:
                    rows = []
                    require(len(contract.obligations) * len(samples) <= 500, 422, "Too many evaluations")
                    for index, sample in enumerate(samples):
                        prior = samples[index - 1]["signals"] if index else None
                        for obligation in contract.obligations:
                            reason = next((d["reason"] for d in diags if d["obligationId"] == obligation.id), None)
                            rows.append(dict(sv.evaluate(contract, obligation, sample, self.snapshot, prior, reason),
                                             validLines=lines))
                    data = dict(rows=rows[:500], diagnostics=diags, aggregate=sv.aggregate(rows),
                                truncated=len(rows) > 500, candidateOnly=True)
            except (sv.ContractError, TypeError, ValueError, KeyError) as exc:
                raise RequestError(422, "Invalid validity input: " + str(exc)) from exc
        elif route == "design-decisions":
            # Explicit candidate input only. This endpoint never writes requirements or grants approval.
            from sael.core.design_decision import read_records
            artifact = p.get("artifact")
            require(not (artifact and "records" in p), 400, "Choose an artifact or inline records")
            if artifact:
                source = self._source(artifact)
                require(source.path.suffix.lower() == ".json" and source.lines <= 2000
                        and source.path.stat().st_size <= 1024 * 1024, 422, "Expected a bounded JSON artifact")
                raw = "\n".join(line for first in range(1, source.lines + 1, PAGE)
                                for line in source.read(first, PAGE))
            else:
                raw = p.get("records", "[]")
                require(len(raw) <= 16000, 400, "Design decision input exceeds limit")
            try:
                decisions = json.loads(raw)
            except ValueError:
                raise RequestError(400, "Invalid design decision JSON")
            if artifact and isinstance(decisions, dict):
                decisions = [decisions]
            require(isinstance(decisions, list) and len(decisions) <= 100, 400, "Expected up to 100 decisions")
            data = read_records(decisions,
                (r for r in self.records.values() if r["kind"] == "Requirement" and r["id"] not in getattr(self, "denied", ())),
                (r for r in self.records.values() if r["kind"] == "Anchor" and r["id"] in m.anchor_spans
                 and r["id"] not in getattr(self, "denied", ())))
            data.update(snapshot=self.snapshot, profile=m.profile, candidateOnly=True, artifactId=artifact)
        elif route == "arbitration-contract":
            # Candidate contract (docs/43 9.4); read-only, judged by the Core.
            import arbitration_contract
            artifact = p.get("artifact")
            require(artifact, 400, "artifact is required")
            source = self._source(artifact)
            require(self.records[artifact].get("artifactKind") == "spec", 422, "Not a specification")
            require(source.lines <= 20000, 422, "Specification too large")
            requests = p.get("requests")
            require(requests is None or re.fullmatch("[01]{1,64}", requests))
            state = p.get("state")
            require(state is None or re.fullmatch("[A-Za-z_]{1,32}", state))
            events = None
            if "events" in p:
                require(len(p["events"]) <= 8000)
                try:
                    events = json.loads(p["events"])
                except ValueError:
                    raise RequestError(400, "Invalid events")
                require(isinstance(events, list) and len(events) <= 500 and all(
                    isinstance(e, dict) and isinstance(e.get("kind"), str) and type(e.get("cycle")) is int and
                    (e.get("requester") is None or type(e["requester"]) is int) for e in events))
            text = "\n".join(line for first in range(1, source.lines + 1, PAGE)
                             for line in source.read(first, PAGE))
            try:
                data = arbitration_contract.view(
                    text, self.snapshot, m.profile,
                    None if requests is None else [int(c) for c in requests], state, events)
            except ValueError as exc:
                raise RequestError(400, str(exc)) from exc
            data["artifactId"] = artifact
        elif route == "dft-contract":
            # Candidate contract (docs/49 9.4); read-only. The DFT plan and external report are supplied by the caller
            # and judged by the Core; nothing is inferred from the RTL.
            import dft_contract
            parsed = {}
            for key in ("contract", "report"):
                if key in p:
                    require(len(p[key]) <= 16000)
                    try:
                        parsed[key] = json.loads(p[key])
                    except ValueError:
                        raise RequestError(400, f"Invalid {key}")
                    require(isinstance(parsed[key], dict), 400, f"Invalid {key}")
            require("contract" in parsed, 400, "contract is required")
            contract = parsed["contract"]
            require(contract.get("profile") == m.profile and contract.get("snapshot") == self.snapshot,
                    409, "Contract snapshot/profile conflict")
            for key in ("modes", "chains", "memories", "memoryTests"):
                require(isinstance(contract.get(key, []), list) and all(isinstance(r, dict) for r in contract.get(key, [])))
            results = parsed.get("report", {}).get("results", [])
            require(isinstance(results, list) and all(isinstance(r, dict) for r in results))
            try:
                data = dft_contract.build_view(contract, parsed.get("report"), m.profile, self.snapshot)
            except ValueError as exc:
                raise RequestError(400, str(exc)) from exc
        elif route == "verification-pattern-detail":
            # docs/56 9.4; read-only. Checkpoints are supplied by the caller; nothing is inferred from RTL.
            import verification_pattern_detail
            require("checkpoints" in p and len(p["checkpoints"]) <= 16000, 400, "checkpoints is required")
            try:
                checkpoints = json.loads(p["checkpoints"])
            except ValueError:
                raise RequestError(400, "Invalid checkpoints")
            require(isinstance(checkpoints, list) and all(isinstance(c, dict) for c in checkpoints), 400, "Invalid checkpoints")
            try:
                data = verification_pattern_detail.pattern_verdict(m.profile, self.snapshot, checkpoints)
            except ValueError as exc:
                raise RequestError(400, str(exc)) from exc
        elif route == "reference-scoreboard":
            # docs/64 9.3; read-only. Model record, RTL digests and evidence are supplied by the caller; nothing is run.
            import reference_scoreboard
            parsed = {}
            for key, default in (("model", None), ("rtlDigests", []), ("evidence", []), ("runner", None)):
                if key in p:
                    require(len(p[key]) <= 16000, 400, f"Invalid {key}")
                    try:
                        parsed[key] = json.loads(p[key])
                    except ValueError:
                        raise RequestError(400, f"Invalid {key}")
                else:
                    parsed[key] = default
            require(parsed["model"] is not None, 400, "model is required")
            try:
                data = reference_scoreboard.view(parsed["model"], parsed["rtlDigests"], parsed["evidence"],
                                                 parsed["runner"], self.snapshot, m.profile)
            except ValueError as exc:
                raise RequestError(400, str(exc)) from exc
        elif route == "verification-plan" and "obligation" in p:
            import verification_plan
            oid = p["obligation"]
            ob = m.records.get(oid, {})
            require(ob.get("kind") == "VerificationObligation" and ob.get("profileId") == m.profile
                    and ob.get("lifecycle") != "deprecated", 404, "Unknown verification obligation")
            with self.plan_lock:
                if self.plan_projection is None:
                    import plan_assessments
                    self.plan_projection = verification_plan.build(m)
                    self.assessment_projection = plan_assessments.ProjectionCache(m, self.plan_projection["keys"])
                entry = self.plan_projection["patternIndex"].get(oid, dict(count=0, patterns=[]))
            links = dict(count=entry["count"], patterns=entry["patterns"][offset:offset+limit])
            if offset + limit < links["count"]:
                following = cursor(offset + limit)
            data = dict(obligationId=oid, **links)
        elif route == "verification-plan":
            import verification_plan
            import plan_assessments
            with self.plan_lock:
                if self.plan_projection is None:
                    self.plan_projection = verification_plan.build(m)
                    self.assessment_projection = plan_assessments.ProjectionCache(m, self.plan_projection["keys"])
                plan = self.plan_projection
            scope = p.get("filter", "all")
            require(scope in ("all", "unplanned"), 400, "Invalid verification plan filter")
            selected_rows = plan["unplannedRows"] if scope == "unplanned" else plan["rows"]
            page(selected_rows)
            rows = verification_plan.page(plan, offset, limit, selected_rows)
            visible_pairs = {(row["requirementId"], row["acceptanceId"]) for row in rows}
            counts, assessments = self.assessment_projection.page(visible_pairs)
            for row in rows:
                for cell in row["cells"]:
                    cell["assessmentState"] = assessments.get(
                        (row["requirementId"], row["acceptanceId"], cell["viewpoint"]), "not_assessed")
            data = dict({k: v for k, v in plan.items() if k not in ("rows", "cells", "keys", "unplannedRows", "acceptance", "coverageSets", "coverageMembers", "patternIndex")},
                        rows=rows, assessmentCounts=counts,
                        viewpointGate=plan_assessments.viewpoint_gate(counts, len(plan["keys"]) * len(plan["viewpoints"])),
                        filteredTotal=len(selected_rows), filter=scope)
        elif route == "plan-assessment":
            import plan_assessments
            require(all(p.get(k) for k in ("requirement", "acceptance", "viewpoint")))
            data = plan_assessments.load(m, p["requirement"], p["acceptance"], p["viewpoint"])
        elif route == "partition-drafts":
            import partition_drafts
            require(all(p.get(k) for k in ("requirement", "acceptance", "viewpoint")))
            data = dict(drafts=partition_drafts.list_drafts(m, p["requirement"], p["acceptance"], p["viewpoint"]))
        elif route == "partition-frontier":
            import partition_frontier
            from plan_assessments import Conflict
            require(p.get("scope"))
            try:
                data = partition_frontier.targets(m, p["scope"], p.get("start", "0"), limit)
            except Conflict as exc:
                raise RequestError(409, str(exc)) from exc
        elif route == "soc-evaluation":
            # Candidate contract (docs/99 8.4): returns recorded fixture inputs; the evaluator runs in the viewer.
            import soc_evaluation_fixture as socfx
            from pathlib import Path
            kind = p.get("kind")
            require(kind in socfx.SCENARIO_KINDS, 400, "Unknown scenario kind")
            data = socfx.scenario_for(RESOURCE_ROOT / "examples" / "soc_eval",
                                      kind, p.get("targetProfile"), p.get("version"))
            require(data is not None, 404, "SoC evaluation fixture unavailable")
        elif route == "register-map":
            # Candidate contract (docs/37 8.4): Core builds the view, the viewer only draws it.
            import register_map_view
            from pathlib import Path
            radix = p.get("radix", "hex")
            require(radix in ("hex", "dec"), 400, "radix must be hex or dec")
            data = register_map_view.view_for(RESOURCE_ROOT / "examples" / "register_map",
                                              p.get("targetProfile"), radix, snapshot=self.snapshot)
            require(data is not None, 404, "Register map unavailable")
        elif route == "performance-contract":
            # Candidate contract (docs/48 9.4): Core builds the view, the viewer only draws it.
            import performance_view
            import evaluation_window
            from pathlib import Path
            try:
                spec = json.loads(p["evaluationWindow"]) if p.get("evaluationWindow") else None
                window = evaluation_window.window_from_spec(spec, p.get("targetSnapshot") or self.snapshot,
                                                            p.get("targetProfile") or m.profile)
            except (ValueError, TypeError) as error:
                require(False, 400, "evaluationWindow is invalid: %s" % error)
            data = performance_view.view_for(RESOURCE_ROOT / "examples" / "performance_contract",
                                             p.get("targetProfile"), p.get("targetSnapshot"), window)
            require(data is not None, 404, "Performance contract fixture unavailable")
        elif route == "hwfw-consistency":
            import hwfw_view
            require(p.get("targetProfile") in (None, m.profile) and
                    p.get("targetSnapshot") in (None, self.snapshot), 409,
                    "HW/FW model belongs to the current snapshot and profile")
            artifact = p.get("artifact")
            if artifact:
                data = hwfw_view.artifact_view(self._source(artifact), artifact)
            else:
                data = hwfw_view.fixture_view()
            data.update(snapshot=self.snapshot, profile=m.profile)
        elif route == "wait-cycles":
            import wait_cycle_view
            from pathlib import Path
            artifact = p.get("artifact")
            if artifact:
                require(p.get("targetProfile") in (None, m.profile) and
                        p.get("targetSnapshot") in (None, self.snapshot), 409,
                        "Registered wait model belongs to the current snapshot and profile")
                source = self._source(artifact)
                try:
                    data = wait_cycle_view.read_model(source, snapshot=self.snapshot, profile=m.profile,
                                                      artifact=artifact)
                except ValueError as exc:
                    raise RequestError(422, str(exc)) from exc
            else:
                data = wait_cycle_view.view_for(RESOURCE_ROOT / "examples" / "wait_cycles",
                                                p.get("targetProfile"), p.get("targetSnapshot"))
            require(data is not None, 404, "Wait model unavailable")
        elif route == "chiplet-contract":
            # Candidate contract (docs/53 9.2/9.4): Core judges, the viewer only draws it.
            import chiplet_view
            from pathlib import Path
            data = chiplet_view.view_for(RESOURCE_ROOT / "examples" / "chiplet_contract",
                                         p.get("targetProfile", m.profile), p.get("targetSnapshot", self.snapshot))
            require(data is not None, 404, "Chiplet contract fixture unavailable")
        elif route == "regression-management":
            from sael.verification.regression_project import project_view
            if p.get("targetProfile", m.profile) != m.profile or p.get("targetSnapshot", self.snapshot) != self.snapshot:
                data = dict(status="rejected", reason="requested_scope_mismatch", batches=[],
                            snapshotId=self.snapshot, profileId=m.profile)
            elif getattr(m, "root", None) is None:
                data = dict(status="unknown", reason="regression_not_registered", batches=[],
                            snapshotId=self.snapshot, profileId=m.profile)
            else:
                data = project_view(m.root, self.snapshot, m.profile)
        elif route == "failure-analysis":
            # docs/62 9.3: Core builds the three-column view; the viewer only draws it.
            import failure_analysis
            from pathlib import Path
            from sael.source.model_loader import safe_path
            project = getattr(m, "root", None)
            registered = project is not None and safe_path(project, "analysis/failure-analysis.json").is_file()
            if registered:
                try:
                    dependency_limit = int(p.get("dependencyLimit", "100"))
                    if not 1 <= dependency_limit <= 1000:
                        raise ValueError()
                except (TypeError, ValueError):
                    data = dict(status="rejected", reason="invalid_dependency_limit")
                else:
                    data = failure_analysis.project_view(project, self.snapshot, m.profile,
                        p.get("dependencyFailure"), dependency_limit, p.get("sourceDigest"), model=m)
                if p.get("targetProfile", m.profile) != m.profile or p.get("targetSnapshot", self.snapshot) != self.snapshot:
                    data = dict(status="rejected", reason="requested_scope_mismatch")
            else:
                data = failure_analysis.view_for(RESOURCE_ROOT / "examples" / "failure_analysis",
                                                 p.get("targetProfile"), p.get("targetSnapshot"))
                require(data is not None, 404, "Failure analysis fixture unavailable")
        elif route == "patterns":
            data = page(self.patterns.get(p.get("requirement"), []))
        elif route == "matrix":
            state = p.get("state")
            data = page([r for r in self.matrix if r["executionState"] == state or
                         any(c.get(state) for c in r["cells"])] if state else self.matrix)
        elif route == "diagnostics":
            data = page([d for d in m.diagnostics if d["severity"] == p["severity"]]
                        if "severity" in p else m.diagnostics)
        else:
            raise RequestError(404, "Unknown route")
        return 200, dict(snapshotId=self.snapshot, profileId=m.profile, data=data,
                         diagnostics=m.diagnostics[:20], nextCursor=following)
