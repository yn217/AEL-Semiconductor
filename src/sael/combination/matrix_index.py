"""Snapshot-local server index for paginated traceability matrix results."""
from array import array
from collections import defaultdict, OrderedDict
from heapq import merge
from concurrent.futures import Future, wait
from threading import BoundedSemaphore, Event, Lock
from time import monotonic


class MatrixBusy(Exception):
    """The snapshot's search scan slots are occupied."""


class MatrixCancelled(Exception):
    """A caller no longer needs this search."""


def check_cancel(cancel, position=0):
    if position % 128 == 0 and cancel and cancel.is_set():
        raise MatrixCancelled()


class MatrixSearches:
    """Track cancellable requests, including cancellation arriving before GET."""
    def __init__(self):
        self.lock = Lock()
        self.entries = OrderedDict()

    def _prune(self):
        now = monotonic()
        for key, (event, active, expires) in list(self.entries.items()):
            if not active and (expires < now or len(self.entries) >= 1024):
                del self.entries[key]

    def begin(self, key):
        with self.lock:
            self._prune()
            event, active, _ = self.entries.get(key, (Event(), False, 0))
            if event.is_set():
                raise MatrixCancelled()
            if active or len(self.entries) >= 1024:
                raise MatrixBusy()
            self.entries[key] = (event, True, 0)
            return event

    def cancel(self, key):
        with self.lock:
            self._prune()
            event, active, _ = self.entries.get(key, (Event(), False, 0))
            event.set()
            if len(self.entries) < 1024 or key in self.entries:
                self.entries[key] = (event, active, monotonic() + 30)

    def finish(self, key):
        with self.lock:
            entry = self.entries.get(key)
            if entry and entry[0].is_set():
                self.entries[key] = (entry[0], False, monotonic() + 30)
            else:
                self.entries.pop(key, None)


def scoped_links(fields, owner, field):
    """Return unscoped links and links for this field without scanning siblings."""
    by_field = fields.get(owner, {})
    return by_field.get(None, []) + (by_field.get(field, []) if field is not None else [])


def resolved_link(trace, entities):
    if trace.get("relation") == "implemented_by" and not trace.get("anchors"):
        return False
    return all(entities.get(anchor["anchorId"], {}).get("valid") is True
               for anchor in trace.get("anchors", ()))


def approved_link(trace, entities):
    # An approval cannot establish coverage after its source range stops resolving.
    return trace.get("reviewState") == "approved" and resolved_link(trace, entities)


def candidate_pattern_link(direct, pattern_id=None, field_id=None):
    return any(t["relation"] == "verified_by" and t.get("reviewState") != "approved"
               and (pattern_id is None or t["to"]["id"] == pattern_id)
               and (field_id is None or t["to"].get("fieldId") in (None, field_id)) for t in direct)


class MatrixIndex:
    def __init__(self, records, profile, cancel=None):
        entities = {}
        for i, item in enumerate(records):
            check_cancel(cancel, i)
            entities[item["id"]] = item
        obligations, links, checkpoints, runs, measured = (defaultdict(list) for _ in range(5))
        requirements = []
        for i, item in enumerate(records):
            check_cancel(cancel, i)
            if item.get("lifecycle") == "deprecated":
                continue
            kind = item["kind"]
            if kind == "Requirement":
                if item["verificationScope"] == "leaf" and profile in item["applicability"]["profiles"]:
                    requirements.append(item)
            elif kind == "VerificationObligation":
                if item["profileId"] == profile:
                    obligations[item["requirementId"]].append(item)
            elif kind == "Trace":
                if item["reviewState"] != "rejected" and profile in item["scope"]:
                    links[item["from"]["id"]].append(item)
            elif kind == "VerificationPattern":
                if profile in item["profiles"]:
                    for checkpoint in item["expected"]:
                        for key in checkpoint["obligationRefs"]:
                            checkpoints[key].append({"pattern": item, "cp": checkpoint})
            elif kind == "EvidenceRun":
                if item["profileId"] != profile:
                    item = dict(item, freshness="other_profile")
                for result in item["results"]:
                    runs[result["patternId"] + "/" + result["checkpointId"]].append(
                        {"run": item, "result": result})
                if item["profileId"] == profile:
                    if item.get("freshness") == "current" and item.get("provenance") != "synthetic":
                        for measurement in item.get("coverageMeasurements", ()):
                            artifact = entities.get(measurement["artifactId"], {})
                            if (artifact.get("artifactKind") == "coverage" and
                                    artifact.get("contentHash") == measurement.get("contentHash")):
                                measured[measurement["requirementId"]].append(dict(
                                    runId=item["runId"], artifactId=measurement["artifactId"],
                                    metric=measurement["metric"], covered=measurement["covered"], total=measurement["total"]))

        for values in measured.values():
            values.sort(key=lambda value: (value["runId"], value["artifactId"], value["metric"]))
        fields = defaultdict(lambda: defaultdict(list))
        for i, (owner, traces) in enumerate(links.items()):
            check_cancel(cancel, i)
            for j, trace in enumerate(traces):
                check_cancel(cancel, j)
                fields[owner][trace["from"].get("fieldId") or None].append(trace)
        self.rows = []
        self._entities = entities
        self._fields = fields
        self._runs = runs
        run_summaries = {}
        def run_summary(key):
            if key not in run_summaries:
                entries = runs.get(key, ())
                payload, labels = [], []
                current = evidence = demo = failed = False
                live_count, live_result = 0, None
                for i, entry in enumerate(entries):
                    check_cancel(cancel, i)
                    run, result = entry["run"], entry["result"]
                    synthetic = run["provenance"] == "synthetic"
                    artifact = entities.get(result.get("artifactId"), {})
                    artifact_valid = artifact.get("kind") == "Artifact" and artifact.get("artifactKind") in ("log", "other")
                    live = run.get("freshness") == "current" and not synthetic
                    executed = live and result["status"] != "not_run"
                    if live:
                        live_count += 1
                        live_result = result
                    current |= executed
                    demo |= synthetic
                    failed |= live and artifact_valid and result["status"] == "fail"
                    labels.append(("DEMO " if synthetic else (run.get("freshness") or "版未照合") + " ")
                                  + result["status"].upper())
                    payload.append(dict(runId=run["runId"], profileId=run["profileId"],
                        freshness=run.get("freshness", "unknown"), provenance=run.get("provenance"),
                        status=result["status"], artifactId=result.get("artifactId"), artifactValid=artifact_valid))
                # Competing or duplicate results and unresolved statuses cannot
                # establish a single current checkpoint outcome.
                if live_count == 1:
                    result = live_result
                    artifact = entities.get(result.get("artifactId"), {})
                    evidence = (result.get("status") in ("pass", "fail") and artifact.get("kind") == "Artifact"
                                and artifact.get("artifactKind") in ("log", "other"))
                run_summaries[key] = dict(payload=payload, labels=labels, current=current,
                                          evidence=evidence, demo=demo, failed=failed)
            return run_summaries[key]

        for i, req in enumerate(sorted(requirements, key=lambda item: item["id"])):
            check_cancel(cancel, i)
            registered = defaultdict(list)
            for obligation in obligations[req["id"]]:
                registered[obligation["acceptanceId"]].append(obligation)
            for acceptance in req["acceptance"]:
                targets = registered[acceptance["id"]] or [None]
                direct = scoped_links(fields, req["id"], acceptance["id"])
                verified = set()
                for j, trace in enumerate(direct):
                    check_cancel(cancel, j)
                    if trace["relation"] == "verified_by" and approved_link(trace, entities):
                        verified.add((trace["to"]["id"], trace["to"].get("fieldId")))
                for obligation in targets:
                    row = self._row(req, acceptance, obligation, direct,
                                    verified, checkpoints, fields, run_summary, entities, cancel)
                    values = measured[req["id"]]
                    row["measuredCoverage"] = dict(count=len(values), items=values[:5])
                    self.rows.append(row)

        # Sorted compact postings allow state filters to skip unrelated rows.
        self._flag_rows = defaultdict(lambda: array("I"))
        self.summary = dict(requirements=len(requirements), n=0, a=0, na=0, undecided=0, missing=0, linked=0, rtl=0)
        for i, row in enumerate(self.rows):
            check_cancel(cancel, i)
            for flag in row["flags"]:
                self._flag_rows[flag].append(i)
            self.summary["n"] += row["ob"] is not None
            self.summary["a"] += row["applicable"]
            self.summary["na"] += bool(row["ob"] and row["ob"].get("naApproved"))
            self.summary["missing"] += row["ob"] is None
            self.summary["linked"] += bool(row["applicable"] and row["cps"]
                                           and not {"パターン未リンク", "パターン候補のみ"} & set(row["flags"]))
            self.summary["rtl"] += bool(row["applicable"] and row["counts"].get("rtl"))
        self.summary["undecided"] = self.summary["n"] - self.summary["a"] - self.summary["na"]
        check_cancel(cancel)
        self._filters = OrderedDict()
        self._ordered = OrderedDict()
        self._detail_text = OrderedDict()
        self._detail_chars = 0
        self._detail_char_limit = 8 * 1024 * 1024
        self._pending = {}
        self._lock = Lock()
        self._search_slots = BoundedSemaphore(2)

    @staticmethod
    def _row(req, acceptance, obligation, direct, verified, checkpoints, links, run_summary, entities, cancel=None):
        flags = []

        def flag(value):
            if value not in flags:
                flags.append(value)

        applicable = bool(obligation and obligation["applicability"] == "applicable")
        approved_na = bool(obligation and obligation.get("naApproved"))
        if not applicable and not approved_na:
            flag("適用未決")
        if not obligation:
            flag("義務未登録")
        if obligation and obligation["applicability"] == "NA":
            flag("対象外・承認済み" if approved_na else "対象外の申請")
        cps = checkpoints[obligation["id"]] if obligation else []
        observations = []
        evidence_complete = bool(cps)
        # A requirement can link thousands of checkpoints. Index candidate
        # links once instead of scanning every direct trace for each checkpoint.
        candidate_targets = set()
        for i, trace in enumerate(direct):
            check_cancel(cancel, i)
            if trace["relation"] == "verified_by" and trace.get("reviewState") != "approved":
                candidate_targets.add((trace["to"]["id"], trace["to"].get("fieldId")))
        for i, item in enumerate(cps):
            check_cancel(cancel, i)
            pattern, cp = item["pattern"], item["cp"]
            linked = ((pattern["id"], None) in verified or (pattern["id"], cp["id"]) in verified)
            if not approved_na and not linked:
                candidate = ((pattern["id"], None) in candidate_targets or
                             (pattern["id"], cp["id"]) in candidate_targets)
                flag("パターン候補のみ" if candidate else "パターン未リンク")
            key = pattern["id"] + "/" + cp["id"]
            support = scoped_links(links, pattern["id"], cp["id"])
            checks = [t for t in support if t["relation"] == "observed_by"
                      and t["from"].get("fieldId") == cp["id"] and approved_link(t, entities)]
            if not approved_na and not checks:
                flag("観測未リンク")
            evidence = run_summary(key)
            evidence_complete &= evidence["evidence"]
            if not approved_na and not evidence["current"]:
                flag("未実施")
            if evidence["demo"]:
                flag("DEMO")
            if evidence["failed"]:
                flag("FAIL 記録")
            observations.extend(evidence["labels"])
        if not approved_na and not cps:
            flag("期待未登録")
        if not approved_na and not evidence_complete:
            flag("証跡不足")

        counts = {}
        implementation = []
        related = {trace["id"]: trace for trace in direct}
        direct_ids = set(related)
        for i, item in enumerate(cps):
            check_cancel(cancel, i)
            pattern, cp = item["pattern"], item["cp"]
            support = scoped_links(links, pattern["id"], cp["id"])
            related.update((t["id"], t) for t in support)
        for i, trace in enumerate(related.values()):
            check_cancel(cancel, i)
            kind = entities.get(trace["to"]["id"], {}).get("artifactKind")
            if not kind:
                continue
            current = resolved_link(trace, entities)
            if kind == "rtl" and trace["relation"] == "implemented_by" and trace["id"] in direct_ids:
                implementation.append({"traceId": trace["id"], "artifactId": trace["to"]["id"],
                                       "reviewState": trace.get("reviewState", "proposed"),
                                       "state": "confirmed" if current and approved_link(trace, entities)
                                       else "unresolved" if not current else "candidate"})
            if not approved_na and not current:
                flag("範囲未解決")
            if current and approved_link(trace, entities) and (kind != "rtl" or trace["relation"] == "implemented_by"):
                counts[kind] = counts.get(kind, 0) + 1
        if not approved_na and not counts.get("rtl") and "implemented_by" in req["requiredRelations"]:
            flag("RTL 不足")
            if any(t["relation"] == "implemented_by" and t.get("reviewState") != "approved"
                   and entities.get(t["to"]["id"], {}).get("artifactKind") == "rtl" for t in related.values()):
                flag("RTL 候補のみ")
        if (not approved_na and "verified_by" in req["requiredRelations"]
                and not any(t["relation"] == "verified_by" and approved_link(t, entities) for t in direct)):
            flag("パターン候補のみ" if candidate_pattern_link(direct) else "パターン未リンク")
        text = " ".join(str(value) for value in (
            req["id"], req["title"], req["statement"], acceptance["id"], acceptance["expected"],
            obligation["id"] if obligation else "", obligation.get("condition", "") if obligation else "",
            obligation.get("viewpoint", "") if obligation else "",
            obligation.get("reason", "") if obligation else "", *flags)).lower()
        execution = []
        for i, item in enumerate(cps):
            check_cancel(cancel, i)
            execution.append({"patternId": item["pattern"]["id"], "checkpointId": item["cp"]["id"],
                              "runs": run_summary(item["pattern"]["id"] + "/" + item["cp"]["id"])["payload"]})
        return {"req": req, "ac": acceptance, "ob": obligation, "applicable": applicable,
                "counts": counts, "cps": cps, "observations": observations,
                "implementation": implementation,
                "executionEvidence": execution,
                "flags": flags, "text": text}

    def _details(self, row):
        """Build expanded evidence only for rows being displayed or searched."""
        details = []
        related = {trace["id"]: trace for trace in
                   scoped_links(self._fields, row["req"]["id"], row["ac"]["id"])}
        for item in row["cps"]:
            pattern, cp = item["pattern"], item["cp"]
            key = pattern["id"] + "/" + cp["id"]
            support = scoped_links(self._fields, pattern["id"], cp["id"])
            related.update((trace["id"], trace) for trace in support)
            checks = [trace for trace in support if trace["relation"] == "observed_by"
                      and trace["from"].get("fieldId") == cp["id"] and approved_link(trace, self._entities)]
            for entry in self._runs.get(key, ()):
                run, outcome = entry["run"], entry["result"]
                details.append(run["runId"] + " · " + key + " · " + outcome["status"] + " · " + outcome["reason"])
            details.append(key + "　" + cp["expected"] + "　" +
                           (", ".join(trace["id"] for trace in checks) if checks else "観測未リンク"))
        for trace in related.values():
            kind = self._entities.get(trace["to"]["id"], {}).get("artifactKind")
            if not kind:
                continue
            current = resolved_link(trace, self._entities)
            details.append(trace["id"] + " → " + trace["to"]["id"] + "　" +
                           trace["reviewState"] + " · " + ("resolved" if current else "範囲未解決"))
        return details

    def _matching(self, term, flag, cancel=None):
        if cancel and cancel.is_set():
            raise MatrixCancelled()
        key = term, flag
        with self._lock:
            if key in self._filters:
                self._filters.move_to_end(key)
                return self._filters[key]
            pending = self._pending.get(key)
            if pending is None:
                if term and not self._search_slots.acquire(blocking=False):
                    raise MatrixBusy()
                pending = self._pending[key] = Future()
                owner = True
                # A longer substring can only match rows from a shorter query.
                candidates = [ids for (previous, previous_flag), ids in self._filters.items()
                              if previous_flag == flag and previous in term]
                mode, selected = flag if isinstance(flag, tuple) else ("all", (flag,) if flag else ())
                source = min(candidates, key=len) if candidates else range(len(self.rows))
                postings = [self._flag_rows.get(f, ()) for f in selected]
                if postings and mode == "all":
                    smallest = min(postings, key=len)
                    if len(smallest) < len(source):
                        source = smallest
                elif postings and sum(map(len, postings)) < len(source):
                    def unique_postings():
                        previous = -1
                        for index in merge(*postings):
                            if index != previous:
                                yield index
                                previous = index
                    source = unique_postings()
            else:
                owner = False
        if not owner:
            try:
                if not cancel:
                    return pending.result()
                while not cancel.is_set():
                    if wait((pending,), timeout=0.1).done:
                        return pending.result()
                raise MatrixCancelled()
            except MatrixCancelled:
                if cancel and cancel.is_set():
                    raise
                return self._matching(term, flag, cancel)
        mode, selected = flag if isinstance(flag, tuple) else ("all", (flag,) if flag else ())
        def matching_ids():
            for position, i in enumerate(source):
                if position % 128 == 0 and cancel and cancel.is_set():
                    raise MatrixCancelled()
                row = self.rows[i]
                matched = not selected or (any(f in row["flags"] for f in selected) if mode == "any"
                                           else all(f in row["flags"] for f in selected))
                if (matched and
                        (not term or term in row["text"] or term in self._search_details(i))):
                    yield i
        try:
            matches = array("I", matching_ids())
            if cancel and cancel.is_set():
                raise MatrixCancelled()
        except BaseException as error:
            with self._lock:
                self._pending.pop(key, None)
                pending.set_exception(error)
            raise
        finally:
            if term:
                self._search_slots.release()
        with self._lock:
            if len(matches) <= 2_000_000:
                self._filters[key] = matches
                while (len(self._filters) > 4 or
                       sum(map(len, self._filters.values())) > 2_000_000):
                    self._filters.popitem(last=False)
            self._pending.pop(key, None)
            pending.set_result(matches)
        return matches

    def _search_details(self, index):
        """Reuse expanded link text across searches within this immutable snapshot."""
        with self._lock:
            if index in self._detail_text:
                self._detail_text.move_to_end(index)
                return self._detail_text[index]
        value = " ".join(self._details(self.rows[index])).lower()
        # Large individual rows remain searchable without displacing the cache.
        if len(value) > min(65536, self._detail_char_limit):
            return value
        with self._lock:
            if index in self._detail_text:
                self._detail_text.move_to_end(index)
                return self._detail_text[index]
            self._detail_text[index] = value
            self._detail_chars += len(value) + 1
            while self._detail_chars > self._detail_char_limit or len(self._detail_text) > 65536:
                _, removed = self._detail_text.popitem(last=False)
                self._detail_chars -= len(removed) + 1
        return value

    def page(self, *, term="", flag="", flags="", match="all", order="source", start=0, size=100, ticket=0, cancel=None):
        if not isinstance(start, int) or not isinstance(size, int) or not isinstance(ticket, int) or not 0 <= start <= 10**9 or not 1 <= size <= 100:
            raise ValueError("Invalid matrix page")
        term = term.strip().lower()
        selected = tuple(sorted(set(([flag] if flag else []) + (flags.split("|") if flags else []))))
        if order not in ("source", "requirement", "gaps") or match not in ("all", "any") or len(selected) > 16 or any(not f or len(f) > 64 for f in selected):
            raise ValueError("Invalid matrix state filter")
        matches = self._matching(term, (match, selected), cancel)
        total = len(matches)
        if order != "source":
            if cancel and cancel.is_set():
                raise MatrixCancelled()
            key = (term, match, selected, order)
            with self._lock:
                ordered = self._ordered.get(key)
                if ordered is not None:
                    self._ordered.move_to_end(key)
            if ordered is None:
                def sort_key(i):
                    row = self.rows[i]
                    req = row["req"]["id"]
                    return (-len(row["flags"]), req, i) if order == "gaps" else (req, i)
                ordered = array("I", sorted(matches, key=sort_key))
                if cancel and cancel.is_set():
                    raise MatrixCancelled()
                with self._lock:
                    if len(ordered) <= 1_000_000:
                        self._ordered[key] = ordered
                        while len(self._ordered) > 2:
                            self._ordered.popitem(last=False)
            matches = ordered
            if cancel and cancel.is_set():
                raise MatrixCancelled()
        items = [self._public_row(self.rows[i]) for i in matches[start:start + size]]
        return {"summary": self.summary, "ticket": ticket, "start": start,
                "total": total, "items": items}

    def _public_row(self, row):
        """Send only fields the table renders; keep search text and shared models server-side."""
        req, ac, ob = row["req"], row["ac"], row["ob"]
        return {
            "req": {key: req[key] for key in ("id", "title", "statement", "requiredRelations") if key in req},
            "ac": {key: ac[key] for key in ("id", "expected") if key in ac},
            "ob": ({key: ob[key] for key in ("id", "viewpoint", "condition", "reason", "applicability", "naApproved")
                    if key in ob}
                   if ob else None),
            "applicable": row["applicable"],
            "counts": row["counts"],
            "implementation": row["implementation"],
            "executionEvidence": row["executionEvidence"],
            "cps": [{"pattern": {"id": item["pattern"]["id"]},
                     "cp": {key: item["cp"][key] for key in ("id", "expected") if key in item["cp"]}}
                    for item in row["cps"]],
            "observations": row["observations"],
            "measuredCoverage": row["measuredCoverage"],
            "details": self._details(row),
            "flags": row["flags"],
        }
