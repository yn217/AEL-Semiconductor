"""SAEL v1 sidecar validation. No source or record edits."""

from sael.project.resources import RESOURCE_ROOT
import hashlib
import json
import math
import os
import re
import stat
import threading
from collections import Counter, defaultdict, OrderedDict
from concurrent.futures import Future, TimeoutError as FutureTimeout
from datetime import datetime, timezone
from fnmatch import fnmatch
from functools import lru_cache
from pathlib import Path, PureWindowsPath

import source_index
from sael.core import interrupt_model
from sael.core import power_contract
from module_index_cache import ModuleIndexCache
from sael.verification.verification_pattern_detail import PHASES, is_tbd

VIEWPOINTS = frozenset("FUNC BND CONC RES BP SEQ FSM RST ARB ERR CFG CDC RDC CLK PWR PERF END".split())
SIDECAR_LIMIT = 4 * 1024**2
_CANONICAL_ENCODER = json.JSONEncoder(sort_keys=True, separators=(",", ":"),
                                      ensure_ascii=False, allow_nan=False)


def diagnostic_sort_key(d):
    """Stable even when span fields were inserted in a different order."""
    return (d["severity"], d["ruleId"], d["entityId"], d.get("artifactId", ""),
            tuple(sorted(d.get("span", {}).items())), d["message"], canonical_bytes(d))


def approved_na(model, obligation):
    """A current approval authorizes NA; an explicit review ID must match."""
    review = model.reviews.get(obligation["id"], {})
    return (obligation["applicability"] == "NA"
            and review.get("decision") == "approved"
            and obligation.get("reviewId") in (None, review.get("id")))


def digest(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def canonical_bytes(value):
    # The encoder keeps configuration only. Each encode call has its own
    # traversal state, so concurrent readers can share it.
    return _CANONICAL_ENCODER.encode(value).encode("utf-8")


class CanonicalCache:
    def __init__(self):
        self.parts = OrderedDict()
        self.size = 0
        self.lock = threading.Lock()

    def encode(self, obj):
        key = id(obj)
        with self.lock:
            entry = self.parts.get(key)
            if entry is not None and entry[0] is obj:
                self.parts.move_to_end(key)
                return entry[1]
        raw = canonical_bytes(obj)
        if len(raw) <= 8 * 1024**2:
            with self.lock:
                old = self.parts.pop(key, None)
                if old:
                    self.size -= len(old[1])
                self.parts[key] = (obj, raw)
                self.size += len(raw)
                while self.size > 8 * 1024**2 or len(self.parts) > 4096:
                    _, (_, removed) = self.parts.popitem(last=False)
                    self.size -= len(removed)
        return raw


def snapshot_id(config, profile, records, sources, manifest, *, record_digests=None):
    return digest(["sael-v1/range-v2-raw", config, profile, manifest,
                   record_digests if record_digests is not None else
                   {key: digest(r) for key, r in records.items()},
                   {key: s.hash for key, s in sources.items()}])


def record_hashes(records, previous=None):
    """Reuse hashes only for objects shared with the immutable previous snapshot."""
    hashes = getattr(previous, "record_digests", {})
    return {key: hashes[key] if key in hashes and previous.records.get(key) is record
            else digest(record) for key, record in records.items()}


def unique(pairs):
    obj = {}
    for key, val in pairs:
        if not isinstance(key, str) or key in obj:
            raise ValueError("non-string or duplicate key")
        obj[key] = val
    return obj


def read_object(path, manifest=None, *, root=None):
    if root is None:
        stream = path.open("rb")
    else:
        from sael.integration.security_confidentiality import open_checked
        stream = open_checked(root, path.relative_to(Path(root).resolve()).as_posix())
    with stream as f:
        before = source_index.version(os.fstat(f.fileno())) if root is not None else None
        # Avoid allocating the full safety limit for every small sidecar.
        data = f.read(16384)
        if len(data) == 16384:
            data += f.read(SIDECAR_LIMIT + 1 - len(data))
        if root is not None and source_index.version(os.fstat(f.fileno())) != before:
            raise source_index.Changed
    if len(data) > SIDECAR_LIMIT:
        raise ValueError("sidecar exceeds 4 MiB")
    if manifest is not None:
        manifest[path] = hashlib.sha256(data).hexdigest()
    return parse_object(data, path)


def parse_object(data, path):
    if len(data) > SIDECAR_LIMIT:
        raise ValueError("sidecar exceeds 4 MiB")
    text = data.decode("utf-8-sig")
    if path.suffix.lower() == ".json" or text.lstrip().startswith("{"):
        def finite_float(value):
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("non-finite JSON number")
            return number

        def reject_constant(value):
            raise ValueError("non-finite JSON constant: " + value)

        obj = json.loads(text, object_pairs_hook=unique, parse_float=finite_float,
                         parse_constant=reject_constant)
        # JSON guarantees string keys and JSON values. Escaped surrogate
        # code points still require the UTF-8 check performed by canonical_bytes.
        needs_digest = "\\u" in text
    else:
        import yaml

        class Loader(yaml.SafeLoader):
            def compose_node(self, parent, index):
                if self.check_event(yaml.AliasEvent):
                    raise ValueError("YAML aliases disabled")
                return super().compose_node(parent, index)

            def construct_mapping(self, node, deep=False):
                return unique(self.construct_pairs(node, deep=deep))

        try:
            obj = yaml.load(text, Loader=Loader)
        except yaml.YAMLError as exc:
            raise ValueError("invalid YAML") from exc
        needs_digest = True  # reject non-JSON YAML scalars and non-finite numbers
    if not isinstance(obj, dict):
        raise ValueError("expected one object")
    if needs_digest:
        digest(obj)
    return obj


def timestamp(text):
    return datetime.fromisoformat(text.upper().replace("Z", "+00:00"))


def inline_local_refs(schema, defs, visiting=frozenset()):
    """Expand pure local references in the bundled schema to avoid repeated resolution."""
    if not isinstance(schema, dict):
        return schema
    if any(key in schema for key in ("$id", "$dynamicRef", "$anchor", "$dynamicAnchor")):
        raise ValueError("Schema uses reference scope; retain the original validator")
    if set(schema) == {"$ref"}:
        ref = schema["$ref"]
        prefix = "#/$defs/"
        name = ref[len(prefix):] if isinstance(ref, str) and ref.startswith(prefix) else None
        if name in defs and name not in visiting:
            return inline_local_refs(defs[name], defs, visiting | {name})
        return schema
    result = dict(schema)
    for key in ("properties", "patternProperties", "dependentSchemas"):
        if key in schema:
            result[key] = {name: inline_local_refs(value, defs, visiting)
                           for name, value in schema[key].items()}
    for key in ("allOf", "anyOf", "oneOf", "prefixItems"):
        if key in schema:
            result[key] = [inline_local_refs(value, defs, visiting) for value in schema[key]]
    for key in ("items", "additionalProperties", "unevaluatedProperties", "contains", "not",
                "if", "then", "else", "propertyNames", "unevaluatedItems"):
        if key in schema:
            result[key] = inline_local_refs(schema[key], defs, visiting)
    return result


@lru_cache(maxsize=1)
def schema_formats():
    from jsonschema import FormatChecker
    formats = FormatChecker()

    @formats.checks("date-time", raises=ValueError)
    def date_time(text):
        if not isinstance(text, str):
            return True
        return bool(re.fullmatch(r"\d{4}-\d\d-\d\d[Tt]\d\d:\d\d:\d\d(?:\.\d+)?(?:[Zz]|[+-]\d\d:\d\d)", text)
                    and timestamp(text).tzinfo)

    return formats


@lru_cache(maxsize=1)
def project_validator():
    from jsonschema import Draft202012Validator
    schema = read_object(RESOURCE_ROOT / "contracts/schemas/project.schema.json")
    return Draft202012Validator(schema, format_checker=schema_formats())


@lru_cache(maxsize=1)
def validators():
    from jsonschema import Draft202012Validator
    formats = schema_formats()
    folder = RESOURCE_ROOT / "contracts" / "schemas"
    defs = read_object(folder / "record.schema.json")["$defs"]
    result = {None: project_validator()}
    for schema in defs.values():
        kind_tag = schema.get("properties", {}).get("kind", {})
        if "const" in kind_tag:
            kind = kind_tag["const"]
            try:
                expanded = inline_local_refs(schema, defs)
            except ValueError:
                expanded = schema
            result[kind] = Draft202012Validator(dict(expanded, **{"$defs": defs}), format_checker=formats)
    return result


@lru_cache(maxsize=1)
def anchor_locator_validators():
    """Specialize disjoint locator branches using the schema's required tag."""
    base = validators()["Anchor"]
    schema = base.schema
    locator = schema.get("properties", {}).get("locator", {})
    branches = locator.get("oneOf")
    if set(locator) != {"oneOf"} or not isinstance(branches, list):
        return {}
    result = {}
    for branch in branches:
        if not isinstance(branch, dict) or branch.get("type") != "object" or "type" not in branch.get("required", []):
            return {}
        tag = branch.get("properties", {}).get("type", {}).get("const")
        if not isinstance(tag, str) or tag in result:
            return {}
        specialized = dict(schema, properties=dict(schema["properties"], locator=branch))
        result[tag] = base.evolve(schema=specialized)
    return result


@lru_cache(maxsize=1)
def non_ai_trace_validator():
    """Skip the AI-only conditional for explicitly non-AI trace origins."""
    base = validators()['Trace']
    schema = base.schema
    branches = schema.get('allOf')
    if (not isinstance(branches, list) or len(branches) != 1 or not isinstance(branches[0], dict)
            or set(branches[0]) != {'if', 'then'}
            or branches[0].get('if') != {'properties': {'origin': {'const': 'ai'}}}
            or 'origin' not in schema.get('required', [])
            or schema.get('properties', {}).get('origin', {}).get('enum') != ['manual', 'imported', 'ai']):
        return None
    specialized = dict(schema)
    del specialized['allOf']
    return base.evolve(schema=specialized)


def load_code_coverage_candidate(path):
    """Validate a code coverage candidate file (docs/58 9.1); returns the object or raises ValueError."""
    from jsonschema import Draft202012Validator
    import coverage_report
    doc = read_object(Path(path))
    schema = read_object(RESOURCE_ROOT / "contracts" / "schemas" / "code-coverage-candidate.schema.json")
    problems = [e.message for e in Draft202012Validator(schema).iter_errors(doc)]
    if not problems:
        problems = coverage_report.check_code_coverage(doc)
    if problems:
        raise ValueError("invalid code coverage candidate: " + "; ".join(problems[:10]))
    return doc


def load_wave_candidate(obj):
    """Validate one docs/61 9.1 candidate record (WaveArtifact, SignalBinding or WaveEvent); raises ValueError."""
    from jsonschema import Draft202012Validator
    from sael.verification import wave_model
    schema = read_object(RESOURCE_ROOT / "contracts" / "schemas" / "waveform-analysis-candidate.schema.json")
    problems = [e.message for e in Draft202012Validator(schema).iter_errors(obj)]
    if problems:
        raise ValueError("invalid wave candidate: " + "; ".join(problems[:10]))
    check = next(f for key, f in (("artifactRef", wave_model.check_artifact),
                                  ("waveSignalId", wave_model.check_binding),
                                  ("signalId", wave_model.check_event)) if key in obj)
    return check(obj)


@lru_cache(maxsize=1)
def migration_candidate_validator():
    from jsonschema import Draft202012Validator
    schema = read_object(RESOURCE_ROOT / "contracts" / "schemas" / "schema-migration-candidate.schema.json")
    return Draft202012Validator(schema)


def validate_migration_candidate(obj, plan=None):
    """Check a MigrationPlan/MigrationJournal candidate (docs/94 8.1); raises ValueError."""
    error = next(migration_candidate_validator().iter_errors(obj), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message[:240]}")
    if obj["type"] == "MigrationPlan":
        source, target = obj["sourceVersions"], obj["targetVersions"]
        if any(target[key] < source[key] for key in source):
            raise ValueError("downgrade is not allowed")
        ids = [step["id"] for step in obj["steps"]]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate step id")
    elif plan is not None:
        validate_migration_candidate(plan)
        if obj["planDigest"] != digest(plan):
            raise ValueError("planDigest mismatch")
        if not set(obj["completedSteps"]) <= {step["id"] for step in plan["steps"]}:
            raise ValueError("completedSteps not in plan")


@lru_cache(maxsize=1)
def _schema_field_names():
    """Only names declared by the shipped schemas may appear in diagnostics."""
    names = set()
    def visit(value):
        if isinstance(value, dict):
            properties = value.get('properties')
            if isinstance(properties, dict):
                names.update(properties)
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    for filename in ('record.schema.json', 'project.schema.json'):
        visit(read_object(RESOURCE_ROOT / 'contracts' / 'schemas' / filename))
    return frozenset(names)


def _schema_error_location(error):
    known = _schema_field_names()
    location = '$' + ''.join(f'[{part}]' if type(part) is int else '.' + part if part in known else '.*'
                             for part in error.absolute_path)
    if error.validator == 'required' and isinstance(error.instance, dict):
        missing = sorted(k for k in error.validator_value if k in known and k not in error.instance)
        if missing:
            location += '.' + missing[0]
    return location


def validate(obj, project=False):
    kind = obj.get("kind")
    if not project and (not isinstance(kind, str) or kind not in validators()):
        raise ValueError("unknown record kind")
    validator = project_validator() if project else validators()[kind]
    if not project and kind == 'Trace' and obj.get('origin') in ('manual', 'imported'):
        specialized = non_ai_trace_validator()
        if specialized is not None and specialized.is_valid(obj):
            return
    if not project and kind == "Anchor" and isinstance(obj.get("locator"), dict):
        tag = obj["locator"].get("type")
        specialized = anchor_locator_validators().get(tag) if isinstance(tag, str) else None
        if specialized is not None and specialized.is_valid(obj):
            return
    # jsonschema messages can include the entire rejected input. Do not expose
    # values or arbitrary mapping keys in CLI diagnostics.
    error = next(validator.iter_errors(obj), None)
    if error:
        location = _schema_error_location(error)
        raise ValueError(f"{location}: schema constraint failed ({error.validator})")
    if not project and kind == "VerificationPattern" and missing_pattern_expectation(obj):
        raise ValueError("Checkpoint expectation, timing and observations must contain text")
    if not project and kind == "VerificationPattern" and obj.get("lifecycle") in ("reviewed", "approved"):
        if any(is_tbd(cp.get("expected")) for cp in obj.get("expected", [])):
            raise ValueError("expected: TBD cannot be reviewed or approved (docs/56 keeps TBD as draft)")


@lru_cache(maxsize=1)
def interface_contract_validator():
    from jsonschema import Draft202012Validator
    return Draft202012Validator(read_object(
        RESOURCE_ROOT / "contracts" / "schemas" / "interface-contract-candidate.schema.json"))


def validate_interface_contract(obj):
    error = next(interface_contract_validator().iter_errors(obj), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message[:240]}")


def check_interface_contracts(records, instance_ids=None, anchor_ids=None, external_ids=None):
    """Candidate-only checks: shape, duplicate ids, one profile/snapshot, dangling refs.

    instanceRef, source anchors and references to records outside the bundle are resolved
    only when instance_ids / anchor_ids / external_ids are given."""
    problems, by_id = [], {}
    for index, record in enumerate(records):
        try:
            validate_interface_contract(record)
        except ValueError as exc:
            problems.append((index, str(exc)))
            continue
        if record["id"] in by_id:
            problems.append((index, f"duplicate id {record['id']}"))
        by_id.setdefault(record["id"], record)
    scopes = {(r["profileId"], r["baseSnapshotId"]) for r in by_id.values()}
    if len(scopes) > 1:
        problems.append((None, "records mix profile/snapshot"))
    for rid, record in by_id.items():
        refs = []
        kind = record["kind"]
        if kind == "InterfaceDefinition":
            refs = [("channelRefs", r, "Channel") for r in record["channelRefs"]]
            refs.append(("protocolRef", record["protocolRef"], None))
        elif kind == "Channel":
            refs = [("payloadRefs", r, None) for r in record["payloadRefs"]]
            refs += [(f, record[f], None) for f in ("acceptPredicate", "stabilityRule", "orderingRef") if record[f]]
        elif kind == "Endpoint":
            refs = [("domainRefs", r, None) for r in record["domainRefs"]]
            refs += [("typeRef", record["typeRef"], None)] if record["typeRef"] else []
        elif kind == "Binding":
            refs = [(f, record[f], "Endpoint") for f in ("producerRef", "consumerRef") if record[f]]
            refs += [("adapterRef", record["adapterRef"], None)] if record["adapterRef"] else []
        elif kind == "Clause":
            refs = [("predicateRef", record["predicateRef"], None)]
            refs += [(f, record[f], None) for f in ("eventRef",) if record[f]]
            refs += [("endpointRef", record["endpointRef"], "Endpoint")] if record["endpointRef"] else []
        for field, ref, expected in refs:
            target = by_id.get(ref)
            if expected is None:
                if external_ids is not None and target is None and ref not in external_ids:
                    problems.append((None, f"{rid}.{field}: {ref} does not resolve"))
                if field == "protocolRef" and isinstance(external_ids, dict) and ref in external_ids:
                    protocol = external_ids[ref]
                    if not isinstance(protocol, dict) or protocol.get("kind") != "Protocol":
                        problems.append((None, f"{rid}.{field}: {ref} is not an evidenced Protocol"))
                    elif (protocol.get("version") != record["version"] or
                          protocol.get("profileId") != record["profileId"] or
                          protocol.get("baseSnapshotId") != record["baseSnapshotId"]):
                        problems.append((None, f"{rid}.{field}: protocol version or scope differs"))
                continue
            if target is None or target["kind"] != expected:
                problems.append((None, f"{rid}.{field}: {ref} is not a {expected} in this bundle"))
        if anchor_ids is not None:
            for field in ("sourceAnchorRefs", "sourceAnchors"):
                for aid in record.get(field) or []:
                    if aid not in anchor_ids:
                        problems.append((None, f"{rid}.{field}: {aid} does not resolve"))
        if instance_ids is not None and record["kind"] == "Endpoint" and record["instanceRef"] not in instance_ids:
            problems.append((None, f"{rid}.instanceRef: {record['instanceRef']} does not resolve"))
    return problems


@lru_cache(maxsize=1)
def fsm_candidate_validator():
    from jsonschema import Draft202012Validator
    schema = read_object(RESOURCE_ROOT / "contracts" / "schemas" / "fsm-contract-candidate.schema.json")
    return Draft202012Validator(schema)


def _fsm_anchor_problems(records, anchor_ids):
    problems = []
    for record in records:
        refs = set(record["sourceAnchors"])
        if record["kind"] == "Transition":
            refs.update(record["priorityAnchors"])
        if record["kind"] == "Fsm":
            for field in ("resetRule", "illegalStatePolicy"):
                refs.update(record[field].get("anchors", []))
        for ref in sorted(refs - anchor_ids):
            problems.append(("FSM-ANCHOR", record["id"], "Unresolved source anchor: " + ref))
    return problems


def check_fsm_candidates(records, anchor_ids=None):
    """Schema-check candidate FSM records, then run the Core consistency checks.

    Schema failures are returned as FSM-SCH diagnostics and skip the cross-record
    checks, so malformed records never produce summaries. Source anchors are
    resolved only when anchor_ids (the Anchor record ids) is given.
    """
    from semiconductor_model import check_fsm_records
    diagnostics = []
    for index, record in enumerate(records):
        error = next(fsm_candidate_validator().iter_errors(record), None)
        if error:
            rid = record.get("id", "#" + str(index)) if isinstance(record, dict) else "#" + str(index)
            diagnostics.append(("FSM-SCH", rid, error.message[:240]))
    if diagnostics:
        return {}, diagnostics
    summaries, found = check_fsm_records(records)
    if anchor_ids is not None:
        found = found + _fsm_anchor_problems(records, set(anchor_ids))
    return summaries, found


DFT_KINDS = ("TestMode", "ScanChain", "MemoryTest")
_DFT_FIELDS = {
    "TestMode": ("entryConditions", "exitConditions", "clockRefs", "resetRules", "scanEnableRule", "allowedFunctionalOperations"),
    "ScanChain": ("orderedElementRefs", "clockDomainRef", "modeRef"),
    "MemoryTest": ("memoryRef", "algorithmRef", "coverageScope", "startEvent", "doneEvent", "resultRule", "repairPolicy"),
}


@lru_cache(maxsize=1)
def _dft_validator():
    from jsonschema import Draft202012Validator
    path = RESOURCE_ROOT / "contracts" / "schemas" / "dft-contract-candidate.schema.json"
    return Draft202012Validator(read_object(path))


def _instance_cycles(instances):
    """Ids whose parentRef chain reaches a cycle, in linear time."""
    resolved = {}
    for start in instances:
        if start in resolved:
            continue
        path, seen, cur = [], set(), start
        while cur in instances and cur not in seen and cur not in resolved:
            path.append(cur)
            seen.add(cur)
            cur = instances[cur].get("parentRef")
        cyclic = cur in seen or resolved.get(cur, False)
        for node in path:
            resolved[node] = cyclic
    return {node for node, cyclic in resolved.items() if cyclic}


def check_dft_records(records, profile, snapshot, known_ids=None, anchor_ids=None, component_ids=None, instances=None,
                      memory_ids=None, algorithm_ids=None, functional_operation_ids=None, element_ids=None):
    """Candidate check of docs/49 section 9.1 records; nothing is inferred.

    Returns {"findings", "undetermined"}. A marker value ({"status": ...}) is reported as
    undetermined, never as a value; an empty list stays a specified empty value.
    sourceAnchorRefs, componentRef and instancePath are resolved only against the
    anchor_ids / component_ids / instances (docs/89 Instance: parentRef, pathSegments)
    given; a reference whose source is None is reported with status "unchecked". Instances with a parentRef cycle
    are rejected.
    """
    findings, undetermined, by_id = [], [], {}
    for record in records:
        kind = record.get("kind") if isinstance(record, dict) else None
        rid = record.get("id") if isinstance(record, dict) else None
        if kind not in DFT_KINDS:
            findings.append(dict(code="UNKNOWN_KIND", id=rid, kind=kind))
            continue
        error = next(_dft_validator().iter_errors(record), None)
        if error:
            findings.append(dict(code="SCHEMA", id=rid, kind=kind, message=f"{error.json_path}: {error.message[:240]}"))
            continue
        if rid in by_id:
            findings.append(dict(code="DUPLICATE_ID", id=rid))
            continue
        by_id[rid] = record
        if record["profileId"] != profile:
            findings.append(dict(code="PROFILE_MISMATCH", id=rid, profileId=record["profileId"]))
        if record["baseSnapshotId"] != snapshot:
            findings.append(dict(code="STALE_SNAPSHOT", id=rid, baseSnapshotId=record["baseSnapshotId"]))
        for name in _DFT_FIELDS[kind]:
            value = record[name]
            if isinstance(value, dict):
                undetermined.append(dict(id=rid, field=name, status=value["status"]))
    known = None if known_ids is None else set(known_ids)
    modes = {i for i, r in by_id.items() if r["kind"] == "TestMode"
             and r["profileId"] == profile and r["baseSnapshotId"] == snapshot}
    paths, cyclic = set(), set()
    if instances is not None:
        cyclic = _instance_cycles(instances)
        dangling = {k for k, v in instances.items() if v.get("parentRef") is not None
                    and v.get("parentRef") not in instances}
        children = defaultdict(list)
        for k, v in instances.items():
            children[v.get("parentRef")].append(k)
        invalid = set(cyclic) | dangling
        pending = list(dangling)
        while pending:
            for child in children[pending.pop()]:
                if child not in invalid:
                    invalid.add(child)
                    pending.append(child)
        paths = {tuple(v["pathSegments"]) for k, v in instances.items() if k not in invalid}
        for iid in sorted(cyclic):
            findings.append(dict(code="INSTANCE_CYCLE", id=iid))
        for iid in sorted(dangling):
            findings.append(dict(code="INSTANCE_PARENT_MISSING", id=iid, parentRef=instances[iid]["parentRef"]))
    def resolve(rid, field, value, source, code="UNRESOLVED_REF"):
        refs = [value] if isinstance(value, str) else value if isinstance(value, list) else []
        if source is None:
            if refs:
                undetermined.append(dict(id=rid, field=field, status="unchecked"))
            return
        for ref in refs:
            if ref not in source:
                findings.append(dict(code=code, id=rid, field=field, ref=ref))

    for rid, record in by_id.items():
        resolve(rid, "sourceAnchorRefs", record["sourceAnchorRefs"], anchor_ids, "UNRESOLVED_ANCHOR")
        resolve(rid, "componentRef", record["componentRef"], component_ids, "UNRESOLVED_COMPONENT")
        if instances is None:
            undetermined.append(dict(id=rid, field="instancePath", status="unchecked"))
        elif tuple(record["instancePath"]) not in paths:
            findings.append(dict(code="UNRESOLVED_INSTANCE", id=rid, path=list(record["instancePath"])))
        if record["kind"] == "TestMode":
            resolve(rid, "clockRefs", record["clockRefs"], known)
            resolve(rid, "allowedFunctionalOperations", record["allowedFunctionalOperations"], functional_operation_ids)
        if record["kind"] == "MemoryTest":
            resolve(rid, "memoryRef", record["memoryRef"], memory_ids)
            resolve(rid, "algorithmRef", record["algorithmRef"], algorithm_ids)
        if record["kind"] == "ScanChain" and isinstance(record["modeRef"], str) and record["modeRef"] not in modes:
            findings.append(dict(code="UNRESOLVED_REF", id=rid, field="modeRef", ref=record["modeRef"]))
        elif record["kind"] == "ScanChain" and isinstance(record["modeRef"], str):
            mode = by_id[record["modeRef"]]
            if (mode["componentRef"], mode["instancePath"]) != (record["componentRef"], record["instancePath"]):
                findings.append(dict(code="REF_INSTANCE_MISMATCH", id=rid, field="modeRef", ref=record["modeRef"]))
        if record["kind"] == "ScanChain":
            resolve(rid, "clockDomainRef", record["clockDomainRef"], known)
            resolve(rid, "orderedElementRefs", record["orderedElementRefs"], element_ids)
    return dict(findings=findings, undetermined=undetermined)


@lru_cache(maxsize=1)
def transaction_ordering_validator():
    from jsonschema import Draft202012Validator
    path = RESOURCE_ROOT / "contracts" / "schemas" / "transaction-ordering-candidate.schema.json"
    return Draft202012Validator(read_object(path))


def load_transaction_ordering(records, profile=None, snapshot=None, anchor_ids=None):
    """Validate docs/51 9.1 candidate records; unknown slots stay unknown.

    sourceAnchorRefs are resolved only when anchor_ids is given; otherwise they
    are format-checked and explicitly left unresolved."""
    by_id = {}
    for r in records:
        error = next(transaction_ordering_validator().iter_errors(r), None)
        if error:
            raise ValueError(f"{error.json_path}: {error.message[:240]}")
        if r["id"] in by_id:
            raise ValueError(f"duplicate id {r['id']}")
        if profile is not None and r["profileId"] != profile:
            raise ValueError(f"{r['id']}: profile mismatch")
        if snapshot is not None and r["baseSnapshotId"] != snapshot:
            raise ValueError(f"{r['id']}: snapshot mismatch")
        if by_id and _version_key(r) != _version_key(next(iter(by_id.values()))):
            raise ValueError(f"{r['id']}: profile or snapshot mixed in one load")
        by_id[r["id"]] = r
    if anchor_ids is not None:
        known = set(anchor_ids)
        for r in by_id.values():
            slots = [r["sourceAnchorRefs"]]
            slots += [v["sourceAnchorRefs"] for v in r.values()
                      if isinstance(v, dict) and v.get("state") == "defined" and "sourceAnchorRefs" in v]
            for aid in (a for refs in slots for a in refs):
                if aid not in known:
                    raise ValueError(f"{r['id']}: unresolved source anchor {aid}")
    for r in by_id.values():
        refs = (r["orderingRules"] if r["kind"] == "TransactionContract" and isinstance(r["orderingRules"], list)
                else [])
        for ref in refs:
            rule = by_id.get(ref)
            if rule is None or rule["kind"] != "OrderingRule":
                raise ValueError(f"{r['id']}: unresolved ordering rule {ref}")
            if _scope_key(rule) != _scope_key(r):
                raise ValueError(f"{r['id']}: ordering rule {ref} differs in profile, snapshot or instance")
        if r["kind"] == "TransactionInstance":
            contract = by_id.get(r["contractRef"])
            if contract is None or contract["kind"] != "TransactionContract":
                raise ValueError(f"{r['id']}: unresolved contract {r['contractRef']}")
            if _scope_key(contract) != _scope_key(r):
                raise ValueError(f"{r['id']}: contract profile, snapshot or instance differs")
    return by_id


def _version_key(record):
    return (record["profileId"], record["baseSnapshotId"])


def _scope_key(record):
    return (record["profileId"], record["baseSnapshotId"], tuple(record["instancePath"]))


@lru_cache(maxsize=1)
def coherency_candidate_validator():
    from jsonschema import Draft202012Validator
    schema = read_object(RESOURCE_ROOT / "contracts/schemas/coherency-contract-candidate.schema.json")
    return Draft202012Validator(schema)


_COHERENCY_SECTIONS = ("models", "lineStates", "operations", "litmus")


def load_coherency_candidate(obj, *, known_instance_ids=None, known_anchor_ids=None):
    """Check a docs/52 9.1 candidate document. Returns errors and unknown fields; never fills values.

    Missing instancePath/sourceAnchorRefs are reported as unknown. When known_* sets are given, refs must resolve."""
    errors, unknown = [], []
    for error in coherency_candidate_validator().iter_errors(obj):
        errors.append(f"{error.json_path}: {error.message[:240]}")
    if errors:
        return {"ok": False, "errors": errors, "unknown": unknown}
    seen = set()
    for section in _COHERENCY_SECTIONS:
        for index, item in enumerate(obj.get(section, [])):
            path = f"$.{section}[{index}]"
            if item["id"] in seen:
                errors.append(f"{path}: duplicate id {item['id']}")
            seen.add(item["id"])
            for key in ("snapshotId", "profileId"):
                if item[key] != obj[key]:
                    errors.append(f"{path}.{key}: {item[key]!r} differs from document {obj[key]!r}")
            unknown.extend(f"{path}.{key}" for key, value in item.items() if value == "unknown")
            if not item.get("instancePath"):
                unknown.append(f"{path}.instancePath")
            elif known_instance_ids is not None and item["instancePath"] not in known_instance_ids:
                errors.append(f"{path}.instancePath: {item['instancePath']!r} does not resolve")
            if not item.get("sourceAnchorRefs"):
                unknown.append(f"{path}.sourceAnchorRefs")
            elif known_anchor_ids is not None:
                errors.extend(f"{path}.sourceAnchorRefs: {a!r} does not resolve"
                              for a in item["sourceAnchorRefs"] if a not in known_anchor_ids)
    models = obj.get("models", [])
    agents = {a for m in models for a in m["agentRefs"]}
    states = {s["id"] for m in models for s in m["stateRefs"]}
    for index, m in enumerate(models):
        ids = [s["id"] for s in m["stateRefs"]]
        counts = Counter(ids)
        errors.extend(f"$.models[{index}].stateRefs: duplicate state {s!r}"
                      for s in sorted(counts) if counts[s] > 1)
    declared_transient = [t for m in models for t in (m["transientStates"] if isinstance(m["transientStates"], list) else [])]
    all_transient_declared = bool(models) and all(isinstance(m["transientStates"], list) for m in models)
    for index, item in enumerate(obj.get("lineStates", [])):
        path = f"$.lineStates[{index}]"
        owner_known = item["owner"] not in (None, "unknown")
        if not models:
            unknown.extend(f"{path}.{key}" for key in ("agentRef", "stateRef") if item[key] != "unknown")
            if owner_known:
                unknown.append(f"{path}.owner")
            continue
        if item["agentRef"] not in agents | {"unknown"}:
            errors.append(f"{path}.agentRef: {item['agentRef']!r} not in any model agentRefs")
        if item["stateRef"] not in states | {"unknown"}:
            errors.append(f"{path}.stateRef: {item['stateRef']!r} not in any model stateRefs")
        if owner_known and item["owner"] not in agents:
            errors.append(f"{path}.owner: {item['owner']!r} not in any model agentRefs")
        if isinstance(item["sharers"], list):
            errors.extend(f"{path}.sharers: {s!r} not in any model agentRefs"
                          for s in item["sharers"] if s not in agents)
        if isinstance(item["transientRefs"], list):
            for t in item["transientRefs"]:
                if t in declared_transient:
                    continue
                if all_transient_declared:
                    errors.append(f"{path}.transientRefs: {t!r} not in any model transientStates")
                else:
                    unknown.append(f"{path}.transientRefs")
                    break
    for index, item in enumerate(obj.get("operations", [])):
        path = f"$.operations[{index}]"
        if not models:
            unknown.append(f"{path}.requesterRef")
        elif item["requesterRef"] not in agents | {"unknown"}:
            errors.append(f"{path}.requesterRef: {item['requesterRef']!r} not in any model agentRefs")
    return {"ok": not errors, "errors": errors, "unknown": unknown}


def load_uvm_environment_candidate(obj, *, snapshot_id=None, profile_id=None):
    import uvm_environment_model
    return uvm_environment_model.load_candidate(obj, snapshot_id=snapshot_id, profile_id=profile_id)


AI_SPEC_AUTHORING_TYPES = ("AuthoringPlan", "ChapterDraft", "RequirementCandidate", "DecisionItem")


@lru_cache(maxsize=1)
def ai_spec_authoring_validators():
    from jsonschema import Draft202012Validator
    schema = read_object(RESOURCE_ROOT / "contracts" / "schemas" / "ai-spec-authoring-candidate.schema.json")
    return {name: Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": schema["$defs"]})
            for name in AI_SPEC_AUTHORING_TYPES}


def load_ai_spec_authoring_candidate(obj, type_name, *, snapshot_id=None, profile_id=None):
    """Check a docs/79 7.1 candidate object by type name; raises ValueError. Nothing is filled or confirmed."""
    from sael.ai import ai_spec_authoring as authoring
    validator = ai_spec_authoring_validators().get(type_name)
    if validator is None:
        raise ValueError(f"unknown ai spec authoring type: {type_name!r}")
    error = next(validator.iter_errors(obj), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message[:240]}")
    checks = {"AuthoringPlan": authoring.validate_plan, "ChapterDraft": authoring.validate_chapter_draft,
              "RequirementCandidate": authoring.validate_requirement_candidate,
              "DecisionItem": authoring.validate_decision}
    errors = checks[type_name](obj)
    if type_name == "AuthoringPlan" and snapshot_id is not None and profile_id is not None:
        errors += authoring.plan_mismatches(obj, snapshot_id=snapshot_id, profile_id=profile_id)
    if errors:
        raise ValueError("; ".join(errors[:10]))
    return obj


EXTERNAL_SELECTION_KINDS = ("instance", "port", "net", "signal_slice", "time_range", "diagram_element")


@lru_cache(maxsize=1)
def external_candidate_validator():
    from jsonschema import Draft202012Validator
    path = RESOURCE_ROOT / "contracts" / "schemas" / "external-integration-candidate.schema.json"
    return Draft202012Validator(read_object(path))


def check_external_candidate(obj, *, snapshot_id=None, profile_id=None):
    """Classify a docs/95 8.1 candidate as valid, unsupported or invalid."""
    def invalid(reason):
        return {"status": "invalid", "reason": reason[:240]}
    def first_error(value):
        error = next(external_candidate_validator().iter_errors(value), None)
        return f"{error.json_path}: {error.message}" if error else None
    if not isinstance(obj, dict):
        return invalid("$: not an object")
    kind = obj.get("selectionKind")
    if obj.get("type") == "SelectionMessage" and isinstance(kind, str) and kind not in EXTERNAL_SELECTION_KINDS:
        # Unknown kinds keep an opaque payload; the envelope must still be valid.
        problem = first_error(dict(obj, selectionKind="diagram_element", selectionPayload={"elementId": "x"}))
        return invalid(problem) if problem else {"status": "unsupported", "reason": "unknown selectionKind"}
    problem = first_error(obj)
    if problem:
        return invalid(problem)
    if obj["type"] == "SelectionMessage":
        payload = obj["selectionPayload"]
        coordinate = payload.get("coordinate")
        if coordinate:
            low, high = (("startEdge", "endEdge") if coordinate["kind"] == "localEdge" else ("start", "end"))
            if coordinate[low] > coordinate[high]:
                return invalid("$.selectionPayload.coordinate: start after end")
        bits = payload.get("bitRange")
        if bits and bits["msb"] < bits["lsb"]:
            return invalid("$.selectionPayload.bitRange: msb below lsb")
        if obj["artifactRef"]["profileId"] != obj["profileId"]:
            return invalid("$.artifactRef.profileId: differs from message profileId")
        if snapshot_id is not None and obj["snapshotId"] != snapshot_id:
            return invalid("$.snapshotId: differs from current snapshot")
        if profile_id is not None and obj["profileId"] != profile_id:
            return invalid("$.profileId: differs from current profile")
    return {"status": "valid"}


@lru_cache(maxsize=2048)
def _checked_json(raw):
    """Cache schema success by value, never by filename, mtime or mutable object."""
    validate(json.loads(raw))


def check_record(r):
    raw = json.dumps(r, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(raw) <= 8192:
        _checked_json(raw)
    else:
        validate(r)


CONFIGURATION_SCHEMA = RESOURCE_ROOT / "contracts/schemas/configuration-contract-candidate.schema.json"
_CONFIGURATION_KINDS = {"Parameter": "parameter", "VariantConstraint": "variantConstraint",
                        "ConfigurationProfile": "profile", "VariantResult": "variantResult"}


@lru_cache(maxsize=1)
def configuration_validators():
    from jsonschema import Draft202012Validator
    schema = read_object(CONFIGURATION_SCHEMA)
    return {kind: Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": schema["$defs"]})
            for kind, name in _CONFIGURATION_KINDS.items()}


def check_configuration_records(records):
    """Check candidate docs/44 9.1 records. Unresolved refs are diagnostics, never legal/illegal."""
    errors, by_id = [], {}
    for index, record in enumerate(records):
        kind = record.get("kind") if isinstance(record, dict) else None
        validator = configuration_validators().get(kind) if isinstance(kind, str) else None
        if validator is None:
            errors.append(dict(index=index, rule="unknown-kind", message="unknown configuration record kind"))
            continue
        error = next(validator.iter_errors(record), None)
        if error:
            errors.append(dict(index=index, rule="schema", message=f"{error.json_path}: {error.message[:240]}"))
        elif record["id"] in by_id:
            errors.append(dict(index=index, rule="duplicate-id", id=record["id"], message="duplicate record id"))
        else:
            by_id[record["id"]] = record
    for record in by_id.values():
        refs = []
        if record["kind"] == "Parameter":
            refs = record["dependencyRefs"]
        elif record["kind"] == "ConfigurationProfile":
            refs = [b["parameterRef"] for b in record["parameterBindings"]]
            seen_bindings = set()
            for ref in refs:
                if ref in seen_bindings:
                    errors.append(dict(rule="duplicate-binding", id=record["id"], ref=ref,
                                       message="parameter has multiple profile bindings"))
                seen_bindings.add(ref)
        for ref in refs:
            target = by_id.get(ref)
            if target is None or target["kind"] != "Parameter":
                errors.append(dict(rule="unresolved-ref", id=record["id"], ref=ref, message="reference does not resolve"))
            elif (target["baseSnapshotId"], target["profileId"]) != (record["baseSnapshotId"], record["profileId"]):
                errors.append(dict(rule="snapshot-profile-mismatch", id=record["id"], ref=ref,
                                   message="reference crosses snapshot or profile"))
            elif target["instancePath"] != record["instancePath"]:
                errors.append(dict(rule="instance-mismatch", id=record["id"], ref=ref,
                                   message="parameter reference crosses instance scope"))
    return errors


def validate_bundle_chunk(members, start):
    """Process-pool entry point for bounded schema-validation chunks."""
    for offset, member in enumerate(members, start):
        try:
            if not isinstance(member, dict):
                raise ValueError("Expected a record object")
            check_record(member)
        except (ValueError, TypeError, RecursionError) as exc:
            raise ValueError(f"records[{offset}]: {exc}") from exc


def validate_bundle_members(members, pool, check_cancelled):
    """Keep a bounded validation window in flight and report errors in record order."""
    from concurrent.futures.process import BrokenProcessPool
    for base in range(0, len(members), 512):
        jobs = []
        for position in range(base, min(base + 512, len(members)), 128):
            check_cancelled()
            chunk = members[position:position + 128]
            try:
                # A generated or imported bundle may contain fewer than 128
                # records. Validation is CPU-bound under the GIL, so dispatch
                # substantial tails as well as full chunks to the process pool.
                job = pool.submit(validate_bundle_chunk, chunk, position) if pool and len(chunk) >= 32 else None
            except BrokenProcessPool:
                job = None
            jobs.append((job, chunk, position))
        for job, chunk, position in jobs:
            check_cancelled()
            try:
                if job:
                    job.result()
                else:
                    validate_bundle_chunk(chunk, position)
            except BrokenProcessPool:
                validate_bundle_chunk(chunk, position)


def validate_record_batch(records):
    """Validate independent files without losing per-file diagnostics."""
    errors = []
    for record in records:
        try:
            check_record(record)
            errors.append(None)
        except (ValueError, TypeError, RecursionError) as exc:
            errors.append(str(exc))
    return errors

@lru_cache(maxsize=1)
def arbitration_validator():
    from jsonschema import Draft202012Validator
    return Draft202012Validator(read_object(RESOURCE_ROOT / "contracts" / "schemas" / "arbitration-contract-candidate.schema.json"))


def _specified(record, name):
    field = record.get(name)
    return field["value"] if isinstance(field, dict) and field.get("state") == "specified" else None


def check_arbitration_contract(records, *, snapshot_id, profile, anchor_ids=None, instance_paths=None):
    """Candidate docs/43 §9.1 check. Never fills a missing rule: unspecified fields are listed in `unresolved`.

    anchor_ids / instance_paths (real Anchor record IDs / known instance paths) are matched only when
    given; otherwise anchorRef / instancePath are reported as unjudged, not accepted as resolved."""
    findings, unresolved, valid = [], [], []

    def finding(code, record, **extra):
        findings.append(dict(code=code, id=record.get("id") if isinstance(record, dict) else None, **extra))

    for record in records:
        error = next(arbitration_validator().iter_errors(record), None) if isinstance(record, dict) else True
        if error:
            finding("SCHEMA", record, message=str(getattr(error, "message", "not an object"))[:240])
            continue
        if record["snapshotId"] != snapshot_id:
            finding("SNAPSHOT_MISMATCH", record, expected=snapshot_id, actual=record["snapshotId"])
            continue
        if record["profile"] != profile:
            finding("PROFILE_MISMATCH", record, expected=profile, actual=record["profile"])
            continue
        if anchor_ids is not None and record["anchorRef"] not in anchor_ids:
            finding("ANCHOR_UNRESOLVED", record, anchorRef=record["anchorRef"])
            continue
        if instance_paths is not None and tuple(record["instancePath"]) not in instance_paths:
            finding("INSTANCE_UNRESOLVED", record, instancePath=record["instancePath"])
            continue
        valid.append(record)
        if anchor_ids is None:
            unresolved.append(dict(id=record["id"], field="anchorRef", state="unjudged"))
        if instance_paths is None:
            unresolved.append(dict(id=record["id"], field="instancePath", state="unjudged"))
    ids = Counter(r["id"] for r in valid)
    duplicates = {name for name, count in ids.items() if count > 1}
    for name in sorted(duplicates):
        finding("DUPLICATE_ID", {"id": name})
    valid = [r for r in valid if r["id"] not in duplicates]
    unresolved = [u for u in unresolved if u["id"] not in duplicates]
    arbiters = {r["id"]: r for r in valid if r["kind"] == "Arbiter"}
    fairness = {r["id"]: r for r in valid if r["kind"] == "Fairness"}
    requesters = {}
    for arbiter in arbiters.values():
        requesters.setdefault(tuple(arbiter["instancePath"]), set()).update(arbiter["requesterRefs"])
    for record in valid:
        kind = record["kind"]
        for name, field in record.items():
            if isinstance(field, dict) and field.get("state") in ("unknown", "unjudged", "notApplicable"):
                unresolved.append(dict(id=record["id"], field=name, state=field["state"]))
        if kind == "Fairness" and not record["assumptions"]:
            unresolved.append(dict(id=record["id"], field="assumptions", state="unjudged"))
        if kind == "Arbiter":
            ref = _specified(record, "fairnessRef")
            if ref is not None and ref not in fairness:
                finding("FAIRNESS_REF_MISSING", record, fairnessRef=ref)
            elif ref is not None and fairness[ref]["instancePath"] != record["instancePath"]:
                finding("FAIRNESS_INSTANCE_MISMATCH", record, fairnessRef=ref)
            grant, accept = _specified(record, "grantEvent"), _specified(record, "acceptEvent")
            if grant is not None and grant == accept:
                finding("GRANT_ACCEPT_CONFLATED", record, event=grant)
        elif kind == "Fairness":
            if _specified(record, "bound") is not None and not record["assumptions"]:
                finding("FAIRNESS_ASSUMPTIONS_MISSING", record)
            if _specified(record, "bound") is not None and _specified(record, "unit") is None:
                finding("FAIRNESS_UNIT_MISSING", record)
        else:
            known = requesters.get(tuple(record["instancePath"]), set())
            if record["requesterRef"] not in known:
                finding("REQUESTER_UNKNOWN", record, requesterRef=record["requesterRef"])
            owner = _specified(record, "lockOwner")
            if owner is not None and owner not in known:
                finding("LOCK_OWNER_UNKNOWN", record, lockOwner=owner)
            present, accept = _specified(record, "presentEvent"), _specified(record, "acceptEvent")
            if present is not None and present == accept:
                finding("GRANT_ACCEPT_CONFLATED", record, event=present)
            for name in ("pointerPre", "pointerPost"):
                value = _specified(record, name)
                if value is not None and known and value >= len(known):
                    finding("POINTER_OUT_OF_RANGE", record, field=name, value=value, requesters=len(known))
    return dict(findings=findings, unresolved=unresolved, accepted=[r["id"] for r in valid])


def load_arbitration_contract(path, *, snapshot_id, profile, anchor_ids=None, instance_paths=None):
    """Read a candidate JSON array with duplicate-key rejection, then run the same check."""
    with Path(path).open("rb") as stream:
        data = stream.read(SIDECAR_LIMIT + 1)
    if len(data) > SIDECAR_LIMIT:
        raise ValueError("sidecar exceeds 4 MiB")
    def reject_constant(value):
        raise ValueError("non-finite JSON constant: " + value)

    records = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique, parse_constant=reject_constant)
    if not isinstance(records, list):
        raise ValueError("arbitration contract candidate file must be a JSON array")
    return check_arbitration_contract(records, snapshot_id=snapshot_id, profile=profile,
                                      anchor_ids=anchor_ids, instance_paths=instance_paths)


def load_register_map_candidate(records, snapshot, profile, *, known_anchor_ids=None):
    """docs/37 8.1 candidate types: read records, check them, never repair.

    Returns ok, diagnostics and the Field IDs whose reset bits are partly or wholly unknown."""
    import semiconductor_model
    records = [r for r in records]
    diagnostics = semiconductor_model.validate_register_map(records, snapshot, profile, anchor_ids=known_anchor_ids)
    unknown = []
    for rec in records:
        if (isinstance(rec, dict) and rec.get("kind") == "Field" and type(rec.get("lsb")) is int
                and type(rec.get("msb")) is int and 0 <= rec["lsb"] <= rec["msb"]) and None in semiconductor_model.reset_bits(rec):
            unknown.append(rec.get("id"))
    return {"ok": not diagnostics, "diagnostics": diagnostics, "unknownResetFields": unknown}


@lru_cache(maxsize=1)
def address_space_validator():
    from jsonschema import Draft202012Validator
    path = RESOURCE_ROOT / "contracts/schemas/address-space-candidate.schema.json"
    return Draft202012Validator(json.loads(path.read_text("utf8")))


def load_address_space_candidates(records, snapshot, profile):
    """docs/50 9.1 candidate types: schema, identity and reference checks only.

    Overlap/priority analysis is out of scope; word-unit bounds are reported as unknown
    because the spec gives no word width.
    """
    validator = address_space_validator()
    accepted, findings, seen = {}, [], set()

    def finding(code, record_id, detail):
        findings.append({"code": code, "id": record_id, "detail": detail})

    for record in records:
        rid = record.get("id") if isinstance(record, dict) else None
        errors = sorted(validator.iter_errors(record), key=lambda e: list(e.path)) if isinstance(record, dict) else ["not an object"]
        if errors:
            finding("schema", rid, str(errors[0].message if hasattr(errors[0], "message") else errors[0]))
            continue
        if rid in seen:
            accepted.pop(rid, None)
            finding("duplicate-id", rid, "id appears more than once; neither record can resolve references")
            continue
        seen.add(rid)
        if record["baseSnapshotId"] != snapshot:
            finding("stale-snapshot", rid, "record snapshot %s != %s" % (record["baseSnapshotId"], snapshot))
            continue
        if record["profileId"] != profile:
            finding("profile-mismatch", rid, "record profile %s != %s" % (record["profileId"], profile))
            continue
        accepted[rid] = record

    def kind_of(ref):
        return accepted.get(ref, {}).get("kind")

    for rid, rec in accepted.items():
        kind = rec["kind"]
        if kind == "AddressSpace":
            for ref in rec["regionRefs"]:
                if kind_of(ref) != "Region":
                    finding("unresolved-ref", rid, "regionRefs: %s is not an accepted Region" % ref)
            for ref in rec["regionRefs"]:
                region = accepted.get(ref)
                if not region or region["kind"] != "Region":
                    continue
                if rec["unit"] != "byte":
                    finding("bounds-unknown", ref, "word-unit span cannot be bounded without a word width")
                elif (int(region["base"]) + int(region["size"]) - 1).bit_length() > rec["addressBits"]:
                    finding("out-of-range", ref, "base+size exceeds 2^%d" % rec["addressBits"])
        elif kind == "Region":
            for field in ("aliasRef", "translationRef"):
                ref = rec[field]
                if ref is not None and kind_of(ref) != ("Region" if field == "aliasRef" else "Translation"):
                    finding("unresolved-ref", rid, "%s: %s not found" % (field, ref))
        elif kind == "Translation":
            for field in ("sourceSpaceRef", "targetSpaceRef"):
                if kind_of(rec[field]) != "AddressSpace":
                    finding("unresolved-ref", rid, "%s: %s is not an accepted AddressSpace" % (field, rec[field]))
    return {"records": accepted, "findings": findings}


def safe_path(root, name):
    """Apply the shared project path policy, including every Windows path component."""
    from sael.integration.security_confidentiality import check_relative_path
    if not isinstance(name, str) or not name or PureWindowsPath(name).anchor:
        raise ValueError("unsafe relative path")
    root = Path(os.path.abspath(root))
    ancestor = root
    while not ancestor.exists() and ancestor != ancestor.parent:
        ancestor = ancestor.parent
    if ancestor == root:
        return check_relative_path(root, name)
    # Some publication paths refer to a directory that has not been created yet.
    prefix = root.relative_to(ancestor).as_posix()
    return check_relative_path(ancestor, prefix + "/" + PureWindowsPath(name).as_posix())


def safe_child_file(parent, name, *, with_stamp=False):
    """Validate one os.walk filename below an already validated directory."""
    win = PureWindowsPath(name)
    if (win.anchor or len(win.parts) != 1 or ".." in win.parts or ":" in name
            or "\0" in name or win.is_reserved()):
        raise ValueError("unsafe relative path")
    path = parent / name
    try:
        st = path.lstat()
    except FileNotFoundError:
        if with_stamp:
            raise
        return path
    if (stat.S_ISLNK(st.st_mode)
            or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("link or junction forbidden")
    return (path, source_index.version(st)) if with_stamp else path


def fields(record):
    return {item["id"]: key for key in ("acceptance", "stimulus", "preconditions", "expected")
            for item in record.get(key, [])}


def missing_pattern_expectation(record):
    """Identify AT-013 omissions even when schema validation rejects the record."""
    if not isinstance(record, dict) or record.get("kind") != "VerificationPattern":
        return False
    expected = record.get("expected")
    def has_text(value):
        return isinstance(value, str) and bool(value.strip())

    def missing_checkpoint_text(cp):
        if not isinstance(cp, dict):
            return True  # A malformed checkpoint cannot supply an expectation.
        observations = cp.get("observables")
        return (not has_text(cp.get("expected")) or not has_text(cp.get("timing"))
                or not isinstance(observations, list) or not observations
                or any(not has_text(value) for value in observations))

    return (not isinstance(expected, list) or not expected
            or any(missing_checkpoint_text(cp) for cp in expected))


PROVENANCE_KEYS = {"instanceRef", "artifactDigest", "sourceRef", "approvalState", "sourceAnchorRefs"}
STEP_KEYS = {"stepRef", "domainRef", "eventRef", "offset", "repeat", "dependsOn", "parallelGroup",
             "endCondition"} | PROVENANCE_KEYS
BINDING_KEYS = {"patternRef", "checkpointRef", "signalRefs", "phase", "checkerAnchorRefs",
                "expectedOrigin", "sourceAnchorRefs"} | PROVENANCE_KEYS
DETAIL_KEYS = {"patternRef", "snapshotId", "profileId", "stepSchedules", "observationBindings"}
BASIS_UNSTATED = {"", "guess", "unknown"}
INVALID_DETAIL_CODES = {"pattern-ref-mismatch", "unknown-checkpoint", "unknown-step", "duplicate-step",
                        "dependency-cycle", "repeat-not-positive", "tbd-approved",
                        "snapshot-mismatch", "profile-mismatch", "unresolved-ref"}
UNKNOWN_DETAIL_CODES = {"stimulus-only", "observation-only", "expected-time-missing", "unknown-phase",
                        "missing-basis", "cross-domain-offset", "snapshot-missing", "profile-missing",
                        "tbd-draft", "expected-tbd-draft", "expected-value-missing", "end-condition-missing"}


def _has_tbd(value):
    if isinstance(value, list):
        return any(_has_tbd(v) for v in value)
    return isinstance(value, str) and is_tbd(value)


@lru_cache(maxsize=1)
def _pattern_detail_validator():
    from jsonschema import Draft202012Validator
    path = RESOURCE_ROOT / "contracts/schemas/verification-pattern-detail-candidate.schema.json"
    return Draft202012Validator(read_object(path))


def check_pattern_detail_schema(detail):
    """Return error strings against the candidate schema; empty means well-formed, not verified."""
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
            for e in _pattern_detail_validator().iter_errors(detail)]


def inspect_pattern_detail(pattern, detail, *, snapshot=None, profile=None, known_refs=None):
    """Check docs/56 9.1/9.2 extension candidates; never executes them (MVP) nor fills TBD.

    known_refs: ids of signals and anchors that exist in the pinned input; None leaves them unverified.
    """
    schema_errors = check_pattern_detail_schema(detail)
    if schema_errors:
        return {"executable": False, "diagnostics": [], "manualReview": [], "unknownAttributes": [],
                "schemaErrors": schema_errors, "status": "invalid"}
    diags, manual, unknown = [], [], []

    def diag(code, ref):
        diags.append({"code": code, "ref": ref})

    pid = pattern.get("id")
    unknown += [{"ref": pid, "attribute": k} for k in detail if k not in DETAIL_KEYS]
    if "patternRef" in detail and detail["patternRef"] != pid:
        diag("pattern-ref-mismatch", pid)
    for key, want, label in (("snapshotId", snapshot, "snapshot"), ("profileId", profile, "profile")):
        if want is None:
            continue
        if key not in detail:
            diag(f"{label}-missing", pid)
        elif detail[key] != want:
            diag(f"{label}-mismatch", pid)
    approved = pattern.get("lifecycle") in ("reviewed", "approved")
    expected = {e.get("id"): e for e in pattern.get("expected", []) if isinstance(e, dict)}
    for e in expected.values():
        if is_tbd(e.get("expected")):
            diag("tbd-approved" if approved else "expected-tbd-draft", e.get("id"))
        elif e.get("expected") in (None, ""):
            diag("expected-value-missing", e.get("id"))
    known_steps = {s.get("id") for s in pattern.get("stimulus", []) if isinstance(s, dict)}
    steps = detail.get("stepSchedules", [])
    bindings = detail.get("observationBindings", [])

    def tbd_in_extension(item, ref):
        if any(_has_tbd(v) for v in item.values()):
            diag("tbd-approved" if approved else "tbd-draft", ref)

    by_step = {}
    for s in steps:
        if s.get("stepRef") in by_step:
            diag("duplicate-step", s.get("stepRef"))
        by_step[s.get("stepRef")] = s
    for s in steps:
        ref = s.get("stepRef")
        unknown += [{"ref": ref, "attribute": k} for k in s if k not in STEP_KEYS]
        tbd_in_extension(s, ref)
        if ref not in known_steps:
            diag("unknown-step", ref)
        if isinstance(s.get("endCondition"), str):
            manual.append({"ref": ref, "field": "endCondition", "value": s["endCondition"]})
        rep = s.get("repeat")
        if isinstance(rep, str):
            manual.append({"ref": ref, "field": "repeat", "value": rep})
            if not s.get("endCondition"):
                diag("end-condition-missing", ref)
        elif isinstance(rep, bool) or not isinstance(rep, int) or rep <= 0:
            diag("repeat-not-positive", ref)
        for dep in s.get("dependsOn", []):
            if dep not in by_step:
                diag("unknown-step", ref)
            elif by_step[dep].get("domainRef") != s.get("domainRef") and s.get("offset") not in (0, None):
                diag("cross-domain-offset", ref)
    state = {}

    def visit(ref):
        if state.get(ref) == 2:
            return
        if state.get(ref) == 1:
            diag("dependency-cycle", ref)
            return
        state[ref] = 1
        for dep in by_step[ref].get("dependsOn", []):
            if dep in by_step:
                visit(dep)
        state[ref] = 2

    for ref in list(by_step):
        visit(ref)
    for b in bindings:
        ref = b.get("checkpointRef")
        unknown += [{"ref": ref, "attribute": k} for k in b if k not in BINDING_KEYS]
        tbd_in_extension(b, ref)
        if b.get("patternRef") != pid:
            diag("pattern-ref-mismatch", ref)
        if ref not in expected:
            diag("unknown-checkpoint", ref)
        if not b.get("phase"):
            diag("expected-time-missing", ref)
        elif b["phase"] not in PHASES:
            diag("unknown-phase", ref)
        if (not b.get("signalRefs") or not b.get("sourceAnchorRefs")
                or str(b.get("expectedOrigin", "")).strip().lower() in BASIS_UNSTATED):
            diag("missing-basis", ref)
        if known_refs is not None:
            for key in ("signalRefs", "checkerAnchorRefs", "sourceAnchorRefs"):
                for target in b.get(key, []):
                    if target not in known_refs:
                        diag("unresolved-ref", target)
    if (steps or pattern.get("stimulus")) and not bindings:
        diag("stimulus-only", pid)
    if bindings and not steps and not pattern.get("stimulus"):
        diag("observation-only", pid)
    codes = {d["code"] for d in diags}
    if codes & INVALID_DETAIL_CODES:
        status = "invalid"
    elif unknown or manual or codes & UNKNOWN_DETAIL_CODES:
        status = "unknown"
    else:
        status = "checked"
    return {"executable": False, "diagnostics": diags, "manualReview": manual,
            "unknownAttributes": unknown, "schemaErrors": [], "status": status}


def profiles(record):
    if record["kind"] == "Requirement":
        return record["applicability"]["profiles"]
    if "profileId" in record:
        return [record["profileId"]]
    return record.get("profiles", record.get("scope", []))


_SCOREBOARD_REFS = {
    "matched": ({"expectedRef", "actualRef"}, set()),
    "wrong-value": ({"expectedRef", "actualRef"}, set()),
    "order-violation": ({"expectedRef", "actualRef"}, set()),
    "duplicate": ({"actualRef"}, set()),
    "extra": ({"actualRef"}, {"expectedRef"}),
    "unmatched": ({"expectedRef"}, {"actualRef"}),
    "missing": ({"expectedRef"}, {"actualRef"}),
}


@lru_cache(maxsize=1)
def _scoreboard_validator():
    from jsonschema import Draft202012Validator
    path = RESOURCE_ROOT / "contracts/schemas/reference-scoreboard-candidate.schema.json"
    return Draft202012Validator(read_object(path))


def check_reference_scoreboard(obj):
    """Return error strings for a candidate document; empty means well-formed, not verified."""
    errors = [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
              for e in _scoreboard_validator().iter_errors(obj)]
    if errors:
        return errors
    seen = set()
    for i, item in enumerate(obj.get("referenceModels", [])):
        if item["id"] in seen:
            errors.append(f"referenceModels/{i}: duplicate id {item['id']!r}")
        seen.add(item["id"])
    seen = set()
    for i, item in enumerate(obj.get("expectedTransactions", [])):
        ident = (item["key"], item["epoch"], item["acceptOrder"])
        if ident in seen:
            errors.append(f"expectedTransactions/{i}: duplicate key/epoch/acceptOrder {ident!r}")
        seen.add(ident)
    for i, policy in enumerate(obj.get("comparisonPolicies", [])):
        names = [rule["fieldRef"] for rule in policy["fieldRules"]]
        if len(names) != len(set(names)):
            errors.append(f"comparisonPolicies/{i}: duplicate fieldRef")
    for i, m in enumerate(obj.get("matchResults", [])):
        cls = m["classification"]
        need, forbid = _SCOREBOARD_REFS.get(cls, (set(), set()))
        errors += [f"matchResults/{i}: {cls} requires {ref}" for ref in sorted(need - m.keys())]
        errors += [f"matchResults/{i}: {cls} must not have {ref}" for ref in sorted(forbid & m.keys())]
        if cls == "wrong-value" and not m["fieldMismatches"]:
            errors.append(f"matchResults/{i}: wrong-value requires fieldMismatches")
        if cls == "missing" and not m["timeEvidence"]:
            errors.append(f"matchResults/{i}: missing requires timeEvidence; otherwise use unmatched or unknown")
    return errors


_SCOREBOARD_TYPED_LISTS = {"referenceModels": "ReferenceModel", "comparisonPolicies": "ComparisonPolicy",
                           "expectedTransactions": "ExpectedTransaction", "matchResults": "MatchResult"}


def preserve_unknown_attributes(obj):
    """Move attributes outside the candidate schema aside, keeping raw values, so they are reported as unknown."""
    defs = _scoreboard_validator().schema["$defs"]
    unknown = []

    def strip(path, item, typ):
        if not isinstance(item, dict):
            return item
        kept = {}
        for name, value in item.items():
            if name in defs[typ]["properties"]:
                kept[name] = value
            else:
                unknown.append(dict(path=path, name=name, raw=value))
        return kept

    doc = dict(obj)
    for key, typ in _SCOREBOARD_TYPED_LISTS.items():
        if isinstance(obj.get(key), list):
            doc[key] = [strip(f"{key}/{i}", item, typ) for i, item in enumerate(obj[key])]
    for i, policy in enumerate(doc.get("comparisonPolicies", [])):
        if isinstance(policy, dict) and isinstance(policy.get("fieldRules"), list):
            policy["fieldRules"] = [strip(f"comparisonPolicies/{i}/fieldRules/{j}", rule, "FieldRule")
                                    for j, rule in enumerate(policy["fieldRules"])]
    return dict(document=doc, unknownAttributes=unknown, status="unknown" if unknown else "checked")


def check_reference_bindings(obj, anchors, artifacts, fields):
    """Return errors for references in a well-formed candidate that do not resolve to the given names."""
    errors = []
    keys = {f"{t['key']}@{t['epoch']}#{t['acceptOrder']}" for t in obj.get("expectedTransactions", [])}
    for i, m in enumerate(obj.get("referenceModels", [])):
        if m["implementationArtifactRef"] not in artifacts:
            errors.append(f"referenceModels/{i}: unresolved implementationArtifactRef {m['implementationArtifactRef']!r}")
        errors += [f"referenceModels/{i}: unresolved sourceAnchorRef {r!r}"
                   for r in m["sourceAnchorRefs"] if r not in anchors]
    for i, t in enumerate(obj.get("expectedTransactions", [])):
        errors += [f"expectedTransactions/{i}: unresolved sourceRef {r!r}" for r in t["sourceRefs"] if r not in anchors]
    for i, p in enumerate(obj.get("comparisonPolicies", [])):
        errors += [f"comparisonPolicies/{i}: unresolved fieldRef {r['fieldRef']!r}"
                   for r in p["fieldRules"] if r["fieldRef"] not in fields]
    for i, m in enumerate(obj.get("matchResults", [])):
        if "expectedRef" in m and m["expectedRef"] not in keys:
            errors.append(f"matchResults/{i}: unresolved expectedRef {m['expectedRef']!r}")
        errors += [f"matchResults/{i}: unresolved fieldRef {f.get('fieldRef')!r}"
                   for f in m["fieldMismatches"] if f.get("fieldRef") is not None and f["fieldRef"] not in fields]
    return errors


class Model:
    def __init__(self, project, profile, strict):
        self.root = Path(project).resolve()
        self.manifest = {}
        self.config = read_object(safe_path(self.root, "sael.project.yaml"), self.manifest, root=self.root)
        validate(self.config, project=True)
        self.profiles = {p["id"]: p for p in self.config["profiles"]}
        self.profile = profile or self.config["defaultProfile"]
        if len(self.profiles) != len(self.config["profiles"]):
            raise ValueError("ID-001: duplicate profile")
        if self.profile not in self.profiles or self.config["defaultProfile"] not in self.profiles:
            raise ValueError("REF-001: unknown profile")
        self.strict = strict
        self.records = {}
        self.sources = {}
        self.diagnostics = []
        self.resolved = set()
        self.sv_checked = set()
        self.anchor_spans = {}
        self.ambiguous_anchors = set()
        self.sv_indexes = ModuleIndexCache(max_entries=16, max_nodes=200_000)
        self.sv_module_indexes = ModuleIndexCache()
        self.rtl_candidate_indexes = ModuleIndexCache(max_entries=4, max_nodes=100_000)
        self.rtl_reverse_indexes = ModuleIndexCache(max_entries=4, max_nodes=100_000)
        self._rtl_trace_span_lock = threading.Lock()
        self._rtl_trace_spans = None
        self._rtl_instance_lock = threading.Lock()
        self._rtl_instances = None
        self.sv_module_names = {}
        self._profile_module_sources = {}
        self._profile_module_builds = {}
        self._hdl_paths = None
        from sv_unit_cache import UnitBoundaryCache, DerivedUnitCache
        self.sv_unit_ranges = UnitBoundaryCache()
        self._sv_unit_builds = {}
        self._sv_named_builds = {}
        self._sv_derived_builds = {}
        self._sv_named_cache = DerivedUnitCache(weight=lambda value: len(value[1]))
        self._sv_unit_lock = threading.Lock()
        self._sv_outlines = DerivedUnitCache()
        self._sv_fold_units = DerivedUnitCache()
        self._sv_fold_ends = OrderedDict()
        self._sv_fold_details = DerivedUnitCache(max_files=8)
        self.sv_unit_lookup = DerivedUnitCache()
        self.sv_review_unit_lookup = DerivedUnitCache(weight=lambda value: len(value[1]))
        self.sv_anchor_indexes = OrderedDict()
        self._sv_anchor_lock = threading.Lock()
        self._digest_cache = CanonicalCache()
        self.valid_traces = set()
        self.reviews = {}
        self.by_kind = defaultdict(list)
        self.typed_components = {}
        self.complete = True
        self.fatal = False

    def report(self, rule, entity, msg, *, warning=False, partial=False, fatal=False, **extra):
        self.fatal |= fatal
        self.complete &= not (partial or fatal)
        self.diagnostics.append(dict(ruleId=rule, severity="warning" if warning else "error",
                                     entityId=entity, profileId=self.profile, message=msg,
                                     blocking=not warning or (self.strict and partial), **extra))

    def ignored(self, path):
        rel = path.relative_to(self.root).as_posix()
        # Local reviewer grants are operator policy, not project AEL records.
        if rel == ".sael/human-review-policy.json":
            return True
        # Workbench ledgers and manifests are derived local state. They have
        # independent versions and must never become AEL entity inputs.
        workbench = (Path(self.config["roots"]["sidecar"]) / "coverage").as_posix()
        if rel == workbench or rel.startswith(workbench + "/"):
            return True
        return any(fnmatch(rel, p) or fnmatch(rel + "/", p) for p in self.config["ignore"])

    def collect(self, previous=None, cancel_event=None, verify=False, progress=None):
        # A reused model must rebuild snapshot-derived lookup tables.
        self.__dict__.pop("_rtl_anchor_span_lookup", None)
        self.__dict__.pop("_pattern_context_index", None)
        def check_cancelled():
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("project indexing canceled")
        # Only reuse inputs from an immutable published snapshot. CLI full
        # checks and the write conflict gate always read authoritative files.
        self.inputs = {}
        previous_inputs = previous.inputs if previous and previous.root == self.root else {}
        roots = self.config["roots"]
        sidecar = safe_path(self.root, roots["sidecar"])
        if not sidecar.is_dir() or self.ignored(sidecar):
            raise ValueError("sidecar directory missing or ignored")
        self.allowed = [safe_path(self.root, p) for key in ("specs", "rtl", "verif") for p in roots[key]]
        for p in self.profiles.values():
            for name in p["orderedSources"] + p["includeDirs"]:
                path = safe_path(self.root, name)
                if self.ignored(path) or not path.exists():
                    self.report("REF-001", p["id"], f"Missing or ignored input: {name}", partial=True)

        def fail(error):
            raise error

        duplicates = {}
        record_sources = {}
        worker_count, batch_limit = 4, 512
        collected = 0

        def candidates():
            for directory, dirs, files in os.walk(sidecar, onerror=fail):
                base = Path(directory)
                dirs[:] = sorted(d for d in dirs if not self.ignored(base / d))
                files.sort()
                for child in dirs:
                    safe_path(base, child)
                for filename in files:
                    if Path(filename).suffix.lower() not in {".json", ".yaml", ".yml"}:
                        continue
                    path = base / filename
                    if self.ignored(path):
                        continue
                    path, stamp = safe_child_file(base, filename, with_stamp=True)
                    yield path, path.relative_to(self.root).as_posix(), stamp, previous_inputs.get(path)

        def read_candidate(path, stamp, old, defer_validation=False):
            check_cancelled()
            if old and verify:
                # The write gate verifies bytes even when timestamps match.
                # Reuse the validated object only after its raw digest matches.
                digest = hashlib.sha256()
                size = 0
                from sael.integration.security_confidentiality import open_checked
                with open_checked(self.root, path.relative_to(self.root).as_posix()) as stream:
                    if source_index.version(os.fstat(stream.fileno())) != stamp:
                        raise source_index.Changed
                    while chunk := stream.read(1024 * 1024):
                        check_cancelled()
                        size += len(chunk)
                        if size > SIDECAR_LIMIT:
                            raise ValueError("sidecar exceeds 4 MiB")
                        digest.update(chunk)
                if source_index.version(path.stat()) != stamp:
                    raise source_index.Changed
                if digest.hexdigest() == previous.manifest[path]:
                    return old[1], True, None, None
            if old and old[0] == stamp and not verify:
                return old[1], True, None, None
            local_manifest = {}
            record = read_object(path, local_manifest, root=self.root)
            validation_error = None
            try:
                if "records" in record and "kind" not in record:
                    if not self.allow_bundles:
                        raise ValueError("Record bundles require explicit allow_bundles=True")
                    if (set(record) != {"schemaVersion", "records"} or type(record["schemaVersion"]) is not int
                            or record["schemaVersion"] != 1 or not isinstance(record["records"], list)
                            or not 1 <= len(record["records"]) <= 10000):
                        raise ValueError("Invalid sidecar record bundle")
                    members = record["records"]
                    validate_bundle_members(members, schema_pool, check_cancelled)
                elif not defer_validation:
                    check_record(record)
            except (ValueError, TypeError, RecursionError) as exc:
                validation_error = exc
            deferred = defer_validation and not ("records" in record and "kind" not in record)
            if not deferred and source_index.version(path.stat()) != stamp:
                raise source_index.Changed
            check_cancelled()
            return record, False, local_manifest[path], validation_error

        def accept_candidate(item, loaded):
            nonlocal collected
            collected += 1
            if progress and collected % batch_limit == 0:
                progress("records", collected, None)
            path, entity, stamp, old = item
            if isinstance(loaded, Exception):
                self.report("SCH-001", entity, str(loaded), fatal=True)
                return
            try:
                record, reused, content_digest, validation_error = loaded
            except (ValueError, TypeError, RecursionError) as exc:
                self.report("SCH-001", entity, str(exc), fatal=True)
                return
            if reused:
                self.manifest[path] = previous.manifest[path]
            else:
                self.manifest[path] = content_digest
            if validation_error:
                self.report("SCH-001", entity, str(validation_error), fatal=True)
                # A rejected bundle remains atomic. Surface missing expectations
                # by pattern ID as well as the bundle's schema error.
                members = (record.get("records") if isinstance(record, dict) and "kind" not in record
                           else [record])
                for member in members if isinstance(members, list) else [record]:
                    if missing_pattern_expectation(member):
                        pattern_id = member.get("id")
                        self.report("VP-001", pattern_id if isinstance(pattern_id, str) else entity,
                                    "Missing expectation or observable")
                return
            self.inputs[path] = (stamp, record)
            members = record["records"] if "records" in record and "kind" not in record else [record]
            for member in members:
                check_cancelled()
                accept_record(member, entity)

        def accept_record(record, entity):
            source_path = entity
            if isinstance(record.get("id"), str):
                entity = record["id"]
            if entity in self.records or entity in duplicates:
                duplicates.setdefault(entity, {record_sources[entity]}).add(source_path)
                self.records.pop(entity, None)
                return
            self.records[entity] = record
            record_sources[entity] = source_path

        def flush_batch():
            nonlocal pool, schema_pool
            if not batch:
                return
            check_cancelled()
            if pool is None:
                from concurrent.futures import ThreadPoolExecutor
                pool = ThreadPoolExecutor(max_workers=worker_count)
            defer = len(batch) >= 128
            tasks = [pool.submit(read_candidate, path, stamp, old, defer)
                     for path, _, stamp, old in batch]
            loaded_batch = []
            for task in tasks:
                check_cancelled()
                try:
                    loaded = task.result()
                except (ValueError, TypeError, RecursionError) as exc:
                    loaded = exc
                loaded_batch.append(loaded)
            if defer:
                indexes = [i for i, item in enumerate(loaded_batch)
                           if not isinstance(item, Exception) and not item[1] and item[3] is None
                           and not ("records" in item[0] and "kind" not in item[0])]
                if indexes:
                    if schema_pool is None and len(indexes) >= 128:
                        from concurrent.futures import ProcessPoolExecutor
                        from multiprocessing import get_context
                        schema_pool = ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1),
                                                          mp_context=get_context("spawn"))
                    from concurrent.futures.process import BrokenProcessPool
                    chunks = [indexes[i:i + 128] for i in range(0, len(indexes), 128)]
                    jobs = []
                    for chunk in chunks:
                        check_cancelled()
                        records = [loaded_batch[i][0] for i in chunk]
                        try:
                            job = schema_pool.submit(validate_record_batch, records) if schema_pool else None
                        except BrokenProcessPool:
                            job = None
                        jobs.append((chunk, records, job))
                    for chunk, records, job in jobs:
                        check_cancelled()
                        try:
                            errors = job.result() if job else validate_record_batch(records)
                        except BrokenProcessPool:
                            errors = validate_record_batch(records)
                        for i, error in zip(chunk, errors):
                            if error:
                                loaded_batch[i] = (*loaded_batch[i][:3], ValueError(error))
                    # Validation was deferred beyond the reader's version
                    # check. Reject changes made while workers were running.
                    for i in indexes:
                        path, _, stamp, _ = batch[i]
                        if source_index.version(path.stat()) != stamp:
                            raise source_index.Changed
            for candidate, loaded in zip(batch, loaded_batch):
                check_cancelled()
                accept_candidate(candidate, loaded)
            batch.clear()

        pool = None
        schema_pool = None
        if self.allow_bundles:
            from concurrent.futures import ProcessPoolExecutor
            from multiprocessing import get_context
            schema_pool = ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1),
                                              mp_context=get_context("spawn"))
        batch = []
        batch_bytes = 0
        try:
            for item in candidates():
                check_cancelled()
                if item[3] and item[3][0] == item[2] and not verify:
                    flush_batch()
                    batch_bytes = 0
                    accept_candidate(item, read_candidate(item[0], item[2], item[3]))
                    continue
                if batch and batch_bytes + item[2][2] > 8 * 1024**2:
                    flush_batch()
                    batch_bytes = 0
                batch.append(item)
                batch_bytes += item[2][2]
                if len(batch) == batch_limit:
                    flush_batch()
                    batch_bytes = 0
            flush_batch()
        finally:
            if pool is not None:
                pool.shutdown(wait=True, cancel_futures=True)
            if schema_pool is not None:
                schema_pool.shutdown(wait=True, cancel_futures=True)
        if progress:
            progress("records", collected, collected)
        for entity, paths in sorted(duplicates.items()):
            self.report("ID-001", entity, "Duplicate record ID", partial=True, sourcePaths=sorted(paths))
        self.paths = {}
        for position, (rid, r) in enumerate(self.records.items()):
            if position % 128 == 0:
                check_cancelled()
            self.by_kind[r["kind"]].append(r)
            if r["kind"] != "Artifact" or self.profile not in r["profiles"]:
                continue
            try:
                path = safe_path(self.root, r["path"])
                if self.ignored(path) or not any(path.is_relative_to(p) for p in self.allowed):
                    raise ValueError("ignored or outside source roots")
            except ValueError as exc:
                self.report("SEC-001", rid, str(exc), fatal=True)
                continue
            if not path.is_file():
                self.report("ANC-001", rid, "Missing source file", partial=True)
                continue
            self.paths[rid] = path

    def ref(self, owner, target, kind=None, field=None, field_kind=None):
        obj = self.records.get(target)
        field_types = fields(obj) if obj and field else {}
        if (not obj or (kind and obj["kind"] != kind) or
                (field and (field not in field_types or field_kind and field_types[field] != field_kind))):
            self.report("REF-001", owner, f"Invalid reference: {target}" + (f"/{field}" if field else ""))
            return None
        return obj

    def sv_index(self, art, cancel_event=None):
        from sv_adapter import parse
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled('SV analysis canceled')
        build = lambda: parse(self.sources[art], cancel=cancel_event)
        if isinstance(self.sv_indexes, ModuleIndexCache):
            return self.sv_indexes.get_or_build(art, build, cancel=cancel_event)
        index = self.sv_indexes.get(art)
        if index is None:
            index = build()
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled('SV analysis canceled')
            self.sv_indexes[art] = index
        return index

    def sv_units(self, art, cancel_event=None):
        from sv_adapter import module_units, cached_module_units, MODULE_CACHE_MIN_BYTES
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("SV unit indexing canceled")
            with self._sv_unit_lock:
                if art in self.sv_unit_ranges:
                    return self.sv_unit_ranges[art]
                future = self._sv_unit_builds.get(art)
                owner = future is None
                if owner:
                    future = self._sv_unit_builds[art] = Future()
            if owner:
                try:
                    source = self.sources[art]
                    if getattr(self, 'root', None) is not None and source.stamp[2] > MODULE_CACHE_MIN_BYTES:
                        units = cached_module_units(self.root, source, cancel_event)
                    else:
                        units = module_units(source, cancel_event)
                except BaseException as error:
                    with self._sv_unit_lock:
                        self._sv_unit_builds.pop(art, None)
                        future.set_exception(error)
                    raise
                with self._sv_unit_lock:
                    self.sv_unit_ranges[art] = units
                    self._sv_unit_builds.pop(art, None)
                    future.set_result(units)
                return units
            try:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise source_index.IndexCancelled("SV unit indexing canceled")
                    try:
                        return future.result(timeout=0.1)
                    except FutureTimeout:
                        if future.done():
                            raise
            except source_index.IndexCancelled:
                # The owner may have canceled its own scan. Other callers
                # can retry independently without publishing partial units.
                if cancel_event is not None and cancel_event.is_set():
                    raise

    def sv_named_units(self, art, cancel_event=None):
        """Share one named-unit scan between selective resolution passes."""
        from sv_adapter import named_design_units
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled('SV named-unit indexing canceled')
            with self._sv_unit_lock:
                cached = self._sv_named_cache.get(art)
                if cached is not None:
                    return cached
                future = self._sv_named_builds.get(art)
                owner = future is None
                if owner:
                    future = self._sv_named_builds[art] = Future()
            if owner:
                try:
                    by_name = named_design_units(self.sources[art], cancel_event)
                    ordered = sorted(unit for group in by_name.values() for unit in group)
                    if cancel_event is not None and cancel_event.is_set():
                        raise source_index.IndexCancelled('SV named-unit indexing canceled')
                    result = (by_name, ordered)
                except BaseException as error:
                    with self._sv_unit_lock:
                        self._sv_named_builds.pop(art, None)
                        future.set_exception(error)
                    raise
                with self._sv_unit_lock:
                    self._sv_named_cache[art] = result
                    self._sv_named_builds.pop(art, None)
                    future.set_result(result)
                return result
            try:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise source_index.IndexCancelled('SV named-unit indexing canceled')
                    try:
                        return future.result(timeout=0.1)
                    except FutureTimeout:
                        if future.done():
                            raise
            except source_index.IndexCancelled:
                if cancel_event is not None and cancel_event.is_set():
                    raise
                # Retry if the owner canceled its scan.

    def _sv_derived_index(self, cache, key, build):
        """Share a derived index build among concurrent requests for this snapshot."""
        with self._sv_unit_lock:
            cached = cache.get(key)
            if cached is not None:
                return cached
            if not hasattr(self, "_sv_derived_builds"):
                self._sv_derived_builds = {}
            flight_key = (id(cache), key)
            future = self._sv_derived_builds.get(flight_key)
            owner = future is None
            if owner:
                future = self._sv_derived_builds[flight_key] = Future()
        if not owner:
            return future.result()
        try:
            value = build()
            with self._sv_unit_lock:
                cache[key] = value
                self._sv_derived_builds.pop(flight_key, None)
                future.set_result(value)
            return value
        except BaseException as error:
            with self._sv_unit_lock:
                self._sv_derived_builds.pop(flight_key, None)
                future.set_exception(error)
            raise

    def sv_navigation_units(self, art):
        """Return ordered byte ranges shared by repeated definition lookups."""
        def build():
            units = self.sv_units(art)
            return tuple(sorted((start, end) for entries in units.values()
                                for start, end, _line, _column in entries))
        return self._sv_derived_index(self.sv_unit_lookup, art, build)

    def sv_outline_page(self, art, start=0, size=50):
        if not 0 <= start <= 10**9 or not 1 <= size <= 100:
            raise ValueError("Invalid SV outline page")
        def build():
            units = self.sv_units(art)
            return tuple(sorted((offset, name, line, column)
                for name, entries in units.items() for offset, _end, line, column in entries))
        outline = self._sv_derived_index(self._sv_outlines, art, build)
        return {"total": len(outline), "start": start, "items": [
            {"name": name, "line": line, "column": column}
            for _offset, name, line, column in outline[start:start + size]]}

    def sv_fold_boundaries(self, art):
        def build():
            units = self.sv_units(art)
            return tuple(sorted((line, column, name, end) for name, entries in units.items()
                                for _start, end, line, column in entries))
        return self._sv_derived_index(self._sv_fold_units, art, build)

    def sv_fold_window(self, art, first, last):
        """Return design-unit boundaries starting in a bounded source window."""
        from bisect import bisect_left, bisect_right
        if not 1 <= first <= last or last - first >= 192:
            raise ValueError("Invalid SV fold window")
        cached = self.sv_fold_boundaries(art)
        lo = bisect_left(cached, first, key=lambda item: item[0])
        hi = bisect_right(cached, last, key=lambda item: item[0])
        source = self.sources[art]
        items = []
        for line, column, name, end in cached[lo:min(hi, lo + 100)]:
            end_key = (art, end)
            with self._sv_unit_lock:
                end_line = self._sv_fold_ends.get(end_key)
                if end_line is not None:
                    self._sv_fold_ends.move_to_end(end_key)
            if end_line is None:
                end_line, _ = source.coordinate_at_byte(end)
                with self._sv_unit_lock:
                    self._sv_fold_ends[end_key] = end_line
                    while len(self._sv_fold_ends) > 4096:
                        self._sv_fold_ends.popitem(last=False)
            if end_line > line:
                items.append(dict(name=name, line=line, column=column, endLine=end_line))
        return dict(items=items, overflow=hi - lo > 100)

    def sv_module_index(self, art, name, cancel_event=None):
        from sv_adapter import parse_module
        key = (art, name)
        return self.sv_module_indexes.get_or_build(key, lambda: parse_module(
            self.sources[art], name, unit_ranges=self.sv_units(art, cancel_event).get(name, []),
            cancel=cancel_event), cancel=cancel_event)

    def sv_fold_detail_window(self, art, module_line, first, last):
        """Index nested foldable statements only for an explicitly selected module."""
        from bisect import bisect_left, bisect_right
        if not 1 <= module_line or not 1 <= first <= last or last - first >= 192:
            raise ValueError("Invalid SV fold detail window")
        key = (art, module_line)
        def build():
            boundaries = self.sv_fold_boundaries(art)
            lo = bisect_left(boundaries, module_line, key=lambda row: row[0])
            hi = bisect_right(boundaries, module_line, key=lambda row: row[0])
            units = [(name, self.sources[art].byte_offset(line, column), end)
                     for line, column, name, end in boundaries[lo:hi]]
            if len(units) != 1:
                raise ValueError("Module boundary is ambiguous or unavailable")
            name, start, end = units[0]
            index = self.sv_module_index(art, name)
            if index.parseLevel != "L1-selective":
                raise ValueError("Module syntax is unavailable for folding")
            kinds = {"AlwaysBlock", "AlwaysFFBlock", "AlwaysCombBlock", "AlwaysLatchBlock",
                     "ConditionalStatement", "CaseStatement"}
            return tuple(sorted((node["span"]["startLine"], node["span"]["startColumn"],
                                    node["span"]["endLine"], node["locator"]["nodeKind"])
                for node in index.nodes if node["locator"]["nodeKind"] in kinds
                and start <= node["startByte"] < node["endByte"] <= end
                and node["span"]["endLine"] > node["span"]["startLine"]))
        entries = self._sv_derived_index(self._sv_fold_details, key, build)
        lo = bisect_left(entries, first, key=lambda row: row[0])
        hi = bisect_right(entries, last, key=lambda row: row[0])
        return dict(items=[dict(name=kind, line=line, column=column, endLine=end)
                           for line, column, end, kind in entries[lo:min(hi, lo + 100)]],
                    overflow=hi - lo > 100)

    def _get_sv_anchor_index(self, key):
        with self._sv_anchor_lock:
            index = self.sv_anchor_indexes.get(key)
            if index is not None:
                self.sv_anchor_indexes.move_to_end(key)
            return index

    def _remember_sv_anchor_index(self, key, index):
        with self._sv_anchor_lock:
            self.sv_anchor_indexes[key] = index
            self.sv_anchor_indexes.move_to_end(key)
            while len(self.sv_anchor_indexes) > 4:
                self.sv_anchor_indexes.popitem(last=False)

    def sv_anchor_index(self, art, anchor, cancel_event=None, candidate_indexes=None, candidate_batches=None):
        from sv_adapter import MAX_BYTES, SELECTIVE_INDEX_BYTES, candidate_named_units, parse_module
        source = self.sources[art]
        if source.stamp[2] > min(MAX_BYTES, SELECTIVE_INDEX_BYTES):
            symbol = anchor["locator"]["symbol"]
            module = symbol.split(".", 1)[0]
            units = self.sv_units(art, cancel_event)
            ranges = units.get(module)
            node_kind = anchor['locator'].get('nodeKind')
            candidate_ranges = False
            cache_name = module
            if '.' not in symbol and node_kind and node_kind != 'ModuleDeclaration':
                ranges = None
                if node_kind not in {'ParameterDeclaration', 'DataDeclaration', 'NetDeclaration',
                                     'PropertyDeclaration'}:
                    return self.sv_index(art, cancel_event)
                cache_name = '@matches:' + symbol
                match_key = (art, cache_name)
                cached = self._get_sv_anchor_index(match_key)
                if cached is not None:
                    return cached
                _, named = self.sv_named_units(art, cancel_event)
                batch = (candidate_batches or {}).get(art, {})
                if symbol in batch:
                    ranges = batch[symbol]
                else:
                    ranges = candidate_named_units(source, named, symbol, cancel_event)
                candidate_ranges = bool(ranges)
            elif ranges is None:
                named, _ = self.sv_named_units(art, cancel_event)
                ranges = named.get(module)
            if ranges:
                if len(ranges) != 1 and not candidate_ranges:
                    raise ValueError("SystemVerilog module is ambiguous: " + module)
                key = (art, cache_name)
                index = self._get_sv_anchor_index(key)
                # Unqualified symbols can select the same compilation units.
                # Their AST contents are identical for identical unit ranges.
                shared_key = (art, tuple(ranges)) if candidate_ranges and candidate_indexes is not None else None
                if index is None and shared_key is not None:
                    index = candidate_indexes.get(shared_key)
                    if index is not None:
                        candidate_indexes.move_to_end(shared_key)
                if index is None:
                    index = parse_module(source, module, unit_ranges=ranges, cancel=cancel_event)
                    if candidate_ranges and (index.parseLevel != 'L1-selective' or index.diagnostics):
                        # A partial candidate set cannot establish uniqueness.
                        full = self.sv_index(art, cancel_event)
                        if full.parseLevel in {'L1', 'L1-selective'} and not full.diagnostics:
                            return full
                        index.parseLevel = 'L0'
                        return index
                if shared_key is not None:
                    candidate_indexes[shared_key] = index
                    candidate_indexes.move_to_end(shared_key)
                    while len(candidate_indexes) > 4:
                        candidate_indexes.popitem(last=False)
                self._remember_sv_anchor_index(key, index)
                return index
        return self.sv_index(art, cancel_event)

    def check_anchor(self, r, cancel_event=None, cached=None, batch_verified=False):
        rid, art = r["id"], r["artifact"]
        if not self.ref(rid, art, "Artifact") or art not in self.sources:
            return
        from resolver import resolve
        span = r["snapshot"]["span"]
        try:
            if ((span["startLine"], span["startColumn"]) >= (span["endLine"], span["endColumn"])
                    or r["locator"]["type"] != r["anchorKind"]):
                raise ValueError("Invalid span or locator")
            if r["anchorKind"] == "sv_ast":
                index = self.sv_anchor_index(art, r)
                result = index.resolve([r])[rid]
                if result["status"] != "resolved":
                    if result["status"] == "ambiguous":
                        self.ambiguous_anchors.add(rid)
                    detail = "; ".join(index.diagnostics)
                    raise ValueError("SystemVerilog AST anchor: " + result["status"] +
                                     (" (" + detail + ")" if detail else ""))
                self.anchor_spans[rid] = result["span"]
                self.resolved.add(rid)
                return
            source = self.sources[art]
            # A small RTL artifact can be searched for an exact, unique hash
            # after a source change. Keep the artifact's stale diagnostic;
            # unresolved or ambiguous anchors never authorize a jump/review.
            relocate = (art in self.stale and self.records[art].get("artifactKind") == "rtl"
                        and source.stamp[2] <= 1024 * 1024
                        and self.range_anchor_counts.get(art, 0) <= 256)
            # An unchanged specification range remains valid at its original
            # coordinates even when another section of the file was edited.
            # If its lines moved, only a unique exact text match is accepted.
            verify_span = art in self.stale and self.records[art].get("artifactKind") == "spec"
            if cached is not None and not batch_verified:
                source.check_cached_path()
            batch_relocation = (batch_verified and cached is not None and art in self.stale
                                and self.records[art].get("artifactKind") in ("spec", "rtl"))
            result = (cached if cached is not None and (relocate or verify_span or batch_relocation) else
                      resolve(source, r, search=relocate, verify_span=verify_span, cancel_event=cancel_event))
            if verify_span and result["status"] != "resolved":
                result = cached if cached is not None else resolve(source, r, search=True, cancel_event=cancel_event)
            if result["status"] != "resolved" or (art in self.stale and not (relocate or verify_span or batch_relocation)):
                if result["status"] == "ambiguous":
                    self.ambiguous_anchors.add(rid)
                status = result["status"]
                raise ValueError("Unresolved anchor: " + status)
            self.anchor_spans[rid] = result["span"]
            self.resolved.add(rid)
        except ValueError as exc:
            self.report("ANC-001", rid, str(exc), partial=True, span=span, artifactId=art)

    def resolve_sv_batches(self, cancel_event=None):
        """Resolve anchors by design unit so the bounded AST cache cannot thrash.

        Leave failures to check_anchor for its normal per-record diagnostics.
        """
        groups = defaultdict(list)
        for r in self.by_kind["Anchor"]:
            art = r["artifact"]
            if (r["id"] in self.resolved or r["anchorKind"] != "sv_ast"
                    or r["locator"]["type"] != "sv_ast" or art not in self.sources
                    or self.records.get(art, {}).get("kind") != "Artifact"):
                continue
            span = r["snapshot"]["span"]
            if ((span["startLine"], span["startColumn"]) >=
                    (span["endLine"], span["endColumn"])):
                continue
            symbol = r["locator"]["symbol"]
            kind = r["locator"].get("nodeKind")
            # An unqualified declaration can occur in several design units.
            # Its candidate index differs from the module of the same name.
            scope = ("symbol", symbol) if "." not in symbol and kind and kind != "ModuleDeclaration" else (
                "module", symbol.split(".", 1)[0])
            groups[art, scope].append(r)
        # Scan each large artifact once for all unqualified declarations.
        # A declined candidate uses the normal full-index fallback.
        from sv_adapter import MAX_BYTES, SELECTIVE_INDEX_BYTES, candidate_named_units_batch
        symbols = defaultdict(set)
        for (art, scope), anchors in groups.items():
            if (scope[0] == 'symbol' and anchors[0]['locator'].get('nodeKind') in
                    {'ParameterDeclaration', 'DataDeclaration', 'NetDeclaration', 'PropertyDeclaration'}
                    and self.sources[art].stamp[2] > min(MAX_BYTES, SELECTIVE_INDEX_BYTES)):
                symbols[art].add(scope[1])
        candidate_batches = {}
        for art, names in symbols.items():
            try:
                _, named = self.sv_named_units(art, cancel_event)
                candidate_batches[art] = candidate_named_units_batch(
                    self.sources[art], named, names, cancel_event)
            except ValueError:
                # The per-group path retains the normal diagnostics.
                continue
        candidate_indexes = OrderedDict()
        for (art, _), anchors in groups.items():
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("project indexing canceled")
            try:
                index = self.sv_anchor_index(art, anchors[0], cancel_event, candidate_indexes, candidate_batches)
            except ValueError:
                continue
            for start in range(0, len(anchors), 256):
                if cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("project indexing canceled")
                results = index.resolve(anchors[start:start + 256])
                for aid, result in results.items():
                    if result["status"] == "resolved":
                        self.resolved.add(aid)
                        self.anchor_spans[aid] = result["span"]
                    else:
                        anchor = self.records[aid]
                        if result["status"] == "ambiguous":
                            self.ambiguous_anchors.add(aid)
                        detail = "; ".join(index.diagnostics)
                        message = "SystemVerilog AST anchor: " + result["status"]
                        if detail:
                            message += " (" + detail + ")"
                        self.report("ANC-001", aid, message, partial=True,
                                    span=anchor["snapshot"]["span"], artifactId=art)
                        self.sv_checked.add(aid)

    def resolve_range_batches(self, cancel_event=None):
        """Validate exact range anchors with one scoped reader per artifact.

        Unresolved or unsupported entries still go through check_anchor for
        the normal diagnostics. No source handle survives this pass.
        """
        from resolver import resolve
        from sael.core.range_search_batch import search_single_line, search_multiline_hashes, search_multiline_text
        self.range_checked = set()
        groups = defaultdict(list)
        for r in self.by_kind["Anchor"]:
            art = r["artifact"]
            if (r["id"] not in self.resolved and r["anchorKind"] == "range"
                    and r["locator"]["type"] == "range" and art in self.sources
                    and self.records[art]["kind"] == "Artifact"
                    and ((art in self.stale and self.records[art].get("artifactKind") == "spec")
                         or (art not in self.stale and r["snapshot"]["contentHash"] in
                             (self.sources[art].hash, self.sources[art].lf_hash)))):
                groups[art].append(r)
        for art, anchors in groups.items():
            # Validation results are keyed by anchor ID. Visit source blocks
            # in file order so the bounded reader cache cannot thrash when
            # records are registered in an unrelated order.
            anchors.sort(key=lambda a: (a["snapshot"]["span"]["startLine"],
                                        a["snapshot"]["span"]["startColumn"]))
            with source_index.ValidationReader(self.sources[art]) as reader:
                for i, anchor in enumerate(anchors):
                    if i % 256 == 0 and cancel_event is not None and cancel_event.is_set():
                        raise source_index.IndexCancelled("project indexing canceled")
                    span = anchor["snapshot"]["span"]
                    if ((span["startLine"], span["startColumn"]) >=
                            (span["endLine"], span["endColumn"])):
                        continue
                    try:
                        result = resolve(reader, anchor, search=False, verify_span=art in self.stale)
                    except ValueError:
                        continue
                    if result["status"] == "resolved":
                        self.resolved.add(anchor["id"])
                        self.anchor_spans[anchor["id"]] = result["span"]

        # Search stale specifications and RTL in bounded batches. Unsupported
        # RTL ranges retain the existing bounded per-anchor fallback.
        searches = defaultdict(list)
        for r in self.by_kind["Anchor"]:
            art = r["artifact"]
            if (r["id"] in self.resolved or r["anchorKind"] != "range" or
                    r["locator"]["type"] != "range" or art not in self.stale or art not in self.sources):
                continue
            kind = self.records.get(art, {}).get("artifactKind")
            if kind in ("spec", "rtl"):
                searches[art].append(r)
        for art, anchors in searches.items():
            for start in range(0, len(anchors), 4096):
                if cancel_event is not None and cancel_event.is_set():
                    raise source_index.IndexCancelled("project indexing canceled")
                batch = anchors[start:start + 4096]
                try:
                    results = search_single_line(self.sources[art], batch, cancel_event)
                except ValueError:
                    # Preserve per-anchor diagnostics for unsupported windows.
                    results = {}
                try:
                    results.update(search_multiline_hashes(self.sources[art], batch, cancel_event))
                except ValueError:
                    # An unsupported multiline window must not discard valid
                    # single-line results from the same batch.
                    pass
                try:
                    results.update(search_multiline_text(self.sources[art], batch, cancel_event))
                except ValueError:
                    pass
                # Consume each batch immediately. Retaining a bounded result
                # cache forced every anchor beyond the cap to rescan the file.
                if results:
                    self.sources[art].check_cached_path()
                for anchor in batch:
                    result = results.get(anchor["id"])
                    if result is not None:
                        self.check_anchor(anchor, cancel_event, cached=result, batch_verified=True)
                        if anchor["id"] not in self.resolved:
                            self.range_checked.add(anchor["id"])
                if results:
                    self.sources[art].check_cached_path()

    def check_trace(self, r):
        rid, rel = r["id"], r["relation"]
        n = len(self.diagnostics)
        endpoints = [self.ref(rid, end["id"], field=end.get("fieldId")) for end in (r["from"], r["to"])]
        if not all(endpoints):
            return
        src, dst = endpoints
        if any(profiles(e) and not set(r["scope"]).issubset(profiles(e)) for e in endpoints):
            self.report("REF-001", rid, "Endpoint profile mismatch")
        left = src.get("artifactKind", src["kind"])
        right = dst.get("artifactKind", dst["kind"])
        slot = fields(src).get(r["from"].get("fieldId"))
        expected = {
            "refines": left == right == "Requirement" and dst["parent"] == src["id"],
            "allocated_to": left == "Requirement" and right == "Component",
            "implemented_by": left == "Requirement" and right == "rtl",
            "verified_by": left == "Requirement" and right in {"VerificationPattern", "sva"},
            "realized_by": left == "VerificationPattern" and slot == "stimulus" and right in {"test", "uvm"},
            "observed_by": left == "VerificationPattern" and slot == "expected"
                           and right in {"sva", "checker", "coverage", "test", "uvm"},
            "evidenced_by": (left == "sva" or slot == "expected") and right == "EvidenceRun",
            "illustrated_by": left == "Requirement" and right in {"diagram", "timing"},
        }
        if rel == "verified_by" and right == "VerificationPattern" and src["id"] not in dst["requirements"]:
            self.report("TRC-002", rid, "Verification pattern does not reference the source requirement")
            return
        if rel in {"depends_on", "affects", "conflicts_with"}:
            ok = not {left, right}.intersection({"EvidenceRun", "Review", "Waiver"})
        else:
            ok = expected.get(rel, False) and not r["to"].get("fieldId")
            if rel in {"refines", "allocated_to", "implemented_by", "illustrated_by"} and slot:
                ok = False
        if not ok or (r["origin"] == "ai" and not r.get("proposalMetadata")):
            self.report("TRC-002", rid, f"Invalid {rel}: {left} -> {right} or missing AI metadata")
        refs = r["anchors"]
        if len({a["order"] for a in refs}) != len(refs):
            self.report("ANC-003", rid, "Duplicate anchor order")
        if len({(a["anchorId"], a["role"]) for a in refs}) != len(refs):
            self.report("ANC-003", rid, "Duplicate trace anchor")
        if not refs and right in {"rtl", "sva", "checker", "test", "coverage", "uvm"}:
            self.report("ANC-001", rid, "No source range", partial=True)
        for ref in refs:
            anchor = self.ref(rid, ref["anchorId"], "Anchor")
            if anchor and anchor["artifact"] != dst["id"]:
                self.report("TRC-002", rid, "Anchor belongs to another artifact")
        if self.profile in r["scope"]:
            if any(a["anchorId"] not in self.resolved for a in refs):
                self.report("ANC-003", rid, "Missing anchor in trace", partial=True)
            if any(aid not in self.resolved for e in endpoints for aid in e.get("sourceAnchors", [])):
                self.report("ANC-003", rid, "Unresolved endpoint source", partial=True)
            if any(e["lifecycle"] == "deprecated" for e in [r, *endpoints]):
                self.report("TRC-002", rid, "Inactive trace or endpoint", warning=True)
            if n == len(self.diagnostics):
                self.valid_traces.add(rid)

    def check_pattern(self, r):
        rid = r["id"]
        field_kinds = fields(r)
        profiles_in_pattern = set(r["profiles"])
        for req in r["requirements"]:
            requirement = self.ref(rid, req, "Requirement")
            if requirement and not profiles_in_pattern.intersection(profiles(requirement)):
                self.report("VP-001", rid, "Requirement profile mismatch: " + req)
        covered = set()
        for cp in r["expected"]:
            if field_kinds.get(cp["stimulusRef"]) != "stimulus" or not cp["obligationRefs"]:
                self.report("VP-001", rid, f"Invalid stimulus or obligation: {cp['id']}")
            for oid in cp["obligationRefs"]:
                ob = self.ref(rid, oid, "VerificationObligation")
                if ob:
                    covered.add(ob["requirementId"])
                    if ob["profileId"] not in profiles_in_pattern:
                        self.report("VP-001", rid, "Obligation profile mismatch: " + oid)
        if covered != set(r["requirements"]):
            self.report("VP-002", rid, "Requirements and referenced obligations differ")

    def check_reviews(self):
        grouped = defaultdict(list)
        for r in self.by_kind["Review"]:
            grouped[r["targetId"]].append(r)
        for target, rows in grouped.items():
            if not self.ref(rows[0]["id"], target):
                continue
            by_prev = {r["previousReviewId"]: r for r in rows}
            prev = None
            visited = set()
            while prev in by_prev and prev not in visited:
                visited.add(prev)
                current = by_prev[prev]
                prev = current["id"]
            if len(visited) != len(rows):
                self.report("REV-002", target, "Review history conflict")
            elif (current["targetDigest"] != self.target_digest(target)
                  or current["profileDigest"] != digest(self.profiles[self.profile])
                  or not self.review_source_basis_current(current)
                  or not self.review_sources_resolved(target)):
                self.report("REV-001", target, "Review target or profile changed")
            else:
                self.reviews[target] = current

    def review_source_basis_current(self, review):
        """A re-resolved anchor does not prove the reviewed source is unchanged."""
        extensions = review.get("extensions", {})
        if "traceReviewBasis" in extensions:
            basis = extensions["traceReviewBasis"]
            sources = basis.get("sources") if isinstance(basis, dict) else None
        elif "reviewSourceBasis" in extensions:
            sources = extensions["reviewSourceBasis"]
        else:
            # Legacy reviews lack review-time fingerprints. The anchor's
            # original snapshot is the only available source version.
            for key in self.review_dependencies(review["targetId"]):
                anchor = self.records.get(key, {})
                if anchor.get("kind") != "Anchor":
                    continue
                source = self.sources.get(anchor.get("artifact"))
                expected = anchor.get("snapshot", {}).get("contentHash")
                demo_lf = self.config["projectId"] == "DEMO-FIFO" and source and source.lf_hash == expected
                if not source or (source.hash != expected and not demo_lf):
                    return False
            return True
        if not isinstance(sources, dict):
            return False
        expected_anchors = {key for key in self.review_dependencies(review["targetId"])
                            if self.records.get(key, {}).get("kind") == "Anchor"}
        if set(sources) != expected_anchors:
            return False
        for anchor_id, prior in sources.items():
            if not isinstance(prior, dict):
                return False
            artifact = prior.get("artifactId")
            if self.records[anchor_id].get("artifact") != artifact:
                return False
            source = self.sources.get(artifact)
            same_section = (prior.get("sectionDigest") is not None and
                            prior["sectionDigest"] == self.spec_basis_digest(anchor_id))
            same_comments = (source and source.hash != prior.get("hash") and
                             self._rtl_comment_insertion_current(anchor_id, source, prior.get("hash")))
            if (not source or (source.hash != prior.get("hash") and not same_section and not same_comments)
                    or (anchor_id in self.resolved) != prior.get("resolved")):
                return False
        return True

    def _rtl_comment_insertion_current(self, anchor_id, source, old_hash):
        """Preserve review only if removing inserted plain comments reproduces the reviewed file."""
        anchor = self.records.get(anchor_id, {})
        artifact = self.records.get(anchor.get("artifact"), {})
        old_line = anchor.get("snapshot", {}).get("span", {}).get("startLine")
        new_line = self.anchor_spans.get(anchor_id, {}).get("startLine")
        if (artifact.get("artifactKind") != "rtl" or not old_hash or not old_line or not new_line
                or not 0 < new_line - old_line <= 1000):
            return False
        cache = self.__dict__.setdefault("_comment_insertion_checks", {})
        delta = new_line - old_line
        for first in dict.fromkeys((1, old_line)):
            key = (source.hash, old_hash, first, delta)
            if key not in cache:
                hashes = [hashlib.sha256() for _ in range(3)]
                valid = True
                try:
                    with source.path.open("rb") as stream:
                        source.check(stream)
                        line = 0
                        while raw := stream.readline(1024 * 1024):
                            line += 1
                            if len(raw) == 1024 * 1024 and not raw.endswith(b"\n"):
                                valid = False
                                break
                            if first <= line < first + delta:
                                comment = raw.rstrip(b"\r\n").strip()
                                if (not re.fullmatch(rb"//[ a-zA-Z0-9_.,-]*", comment) or
                                    re.search(rb"pragma|synopsys|synthesis|translate|verilator|lint|coverage|cadence|vcs",
                                              comment, re.I)):
                                    valid = False
                                    break
                                continue
                            lf = raw.removesuffix(b"\n").removesuffix(b"\r") + (b"\n" if raw.endswith(b"\n") else b"")
                            hashes[0].update(raw)
                            hashes[1].update(lf)
                            hashes[2].update(lf.replace(b"\n", b"\r\n"))
                        source.check(stream)
                except (OSError, source_index.Changed):
                    valid = False
                cache[key] = valid and any(h.hexdigest() == old_hash for h in hashes)
            if cache[key]:
                return True
        return False

    def spec_basis_digest(self, anchor_id):
        """Fingerprint the explicit requirement sections owning this spec anchor."""
        anchor = self.records.get(anchor_id, {})
        artifact = anchor.get("artifact")
        sections = getattr(self, "spec_sections", {}).get(artifact, {})
        if not sections:
            return None
        index = getattr(self, "_spec_basis_index", None)
        if index is None:
            index = defaultdict(set)
            for req in self.by_kind.get("Requirement", []):
                for aid in req.get("sourceAnchors", []):
                    art = self.records.get(aid, {}).get("artifact")
                    parts = getattr(self, "spec_sections", {}).get(art, {})
                    key, seen = req["id"], set()
                    while key and key not in seen:
                        seen.add(key)
                        if parts.get(key) is not None:
                            index[aid].add((key, parts[key]))
                        key = self.records.get(key, {}).get("parent")
            self._spec_basis_index = index
        refs = sorted(index.get(anchor_id, ()))
        return digest(refs) if refs else None

    def review_sources_resolved(self, target):
        """A review cannot remain current when its source evidence is unresolved.

        Anchor records can be unchanged while their underlying source changes.
        Check resolution as well as the record digest used by target_digest.
        """
        return all(key in self.records and
                   (self.records[key]["kind"] != "Anchor" or key in self.resolved)
                   for key in self.review_dependencies(target))

    def review_dependencies(self, target):
        """Stable, cycle-safe source and verification dependencies of a review."""
        seen, result, pending = {target}, [], [target]
        while pending:
            key = pending.pop()
            obj = self.records.get(key, {})
            deps = list(obj.get("sourceAnchors", [])) + list(obj.get("sourceAnchorRefs", []))
            memory_case = obj.get("extensions", {}).get("memoryComparisonCase")
            if isinstance(memory_case, dict):
                def memory_anchors(value):
                    if isinstance(value, dict):
                        for name, item in value.items():
                            if name == "sourceAnchors" and isinstance(item, list):
                                yield from (ref for ref in item if isinstance(ref, str))
                            else:
                                yield from memory_anchors(item)
                    elif isinstance(value, list):
                        for item in value:
                            yield from memory_anchors(item)
                deps.extend(memory_anchors(memory_case))
            if obj.get("kind") in ("DecisionTable", "OperationDefinition", "InteractionCase",
                                   "DomainDefinition", "ResourceDefinition", "GapRecord", "GapAction"):
                def nested_anchors(value):
                    if isinstance(value, dict):
                        for name, item in value.items():
                            if name in ("sourceAnchorRefs", "priorityAnchorRefs"):
                                yield from item
                            else:
                                yield from nested_anchors(item)
                    elif isinstance(value, list):
                        for item in value:
                            yield from nested_anchors(item)
                deps.extend(nested_anchors(obj))
                if obj.get("componentRef"):
                    deps.append(obj["componentRef"])
                if obj["kind"] == "DomainDefinition":
                    deps.append(obj["clock"]["componentRef"])
                if obj["kind"] == "DecisionTable":
                    deps.extend(item["observable"]["componentRef"] for group in ("axes", "outputs")
                                for item in obj[group])
                    deps.extend(item["domainRef"] for group in ("axes", "outputs") for item in obj[group])
                elif obj["kind"] == "OperationDefinition":
                    deps.extend(obj["resourceRefs"])
                    deps.extend(p["domainRef"] for p in obj["phases"])
                elif obj["kind"] == "InteractionCase":
                    deps.append(obj["domainRef"])
                    deps.extend(o["operationId"] for o in obj["occurrences"])
                    deps.extend(b["resourceRef"] for b in obj["resourceBindings"])
                    deps.extend(item["observable"]["componentRef"] for item in
                                obj["initialConditions"] + obj["expectations"])
                    deps.extend(item["observable"]["componentRef"] for step in obj["steps"]
                                for item in step["stimuli"])
                    deps.extend(ref for item in obj["expectations"] for ref in item["obligationRefs"])
                elif obj["kind"] == "GapAction":
                    deps.append(obj["gapRef"])
                    if obj["previousActionId"]:
                        deps.append(obj["previousActionId"])
                elif obj["kind"] == "GapRecord":
                    deps.extend(obj["requirementRefs"])
                    deps.extend(t.get("tableRef") or t.get("caseRef") for t in obj["targets"])
                elif obj["kind"] == "ResourceDefinition":
                    deps.append(obj["domainRef"])
            if obj.get("kind") == "Trace":
                deps.extend(ref["anchorId"] for ref in obj["anchors"])
                deps.extend(obj[side]["id"] for side in ("from", "to"))
            elif obj.get("kind") == "VerificationObligation":
                deps.append(obj["requirementId"])
            elif obj.get("kind") == "VerificationPattern":
                deps.extend(obj["requirements"])
                for checkpoint in obj["expected"]:
                    deps.extend(checkpoint["obligationRefs"])
            for dep in deps:
                if dep not in seen:
                    seen.add(dep)
                    result.append(dep)
                    pending.append(dep)
        return result

    def target_digest(self, target):
        obj = self.records[target]
        if obj["kind"] != "Trace":
            dependencies = self.review_dependencies(target)
            if not dependencies:
                return self._with_spec_sections(digest(obj), [target])
            result = hashlib.sha256(b"sael-review-dependencies-v1\0")
            result.update(canonical_bytes(obj))
            for key in dependencies:
                result.update(b"\0" + key.encode() + b"\0")
                result.update(self._digest_cache.encode(self.records.get(key)))
            return self._with_spec_sections(result.hexdigest(), [target])
        deps = [obj["from"]["id"], obj["to"]["id"]]
        deps += [aid for key in deps for aid in self.records.get(key, {}).get("sourceAnchors", [])]
        deps += [a["anchorId"] for a in obj["anchors"]]
        included = set(deps)
        deps.extend(key for key in self.review_dependencies(target) if key not in included)
        result = hashlib.sha256()
        result.update(b"[" + canonical_bytes(obj) + b",[")
        for i, key in enumerate(deps):
            if i:
                result.update(b",")
            result.update(self._digest_cache.encode(self.records.get(key)))
        result.update(b"]," + canonical_bytes(self.profiles[self.profile]) + b"]")
        return self._with_spec_sections(result.hexdigest(), [obj["from"]["id"], obj["to"]["id"]])

    def _with_spec_sections(self, base, endpoints):
        """Bind review freshness to explicit requirement sections, including parent headings."""
        sections = getattr(self, "spec_sections", {})
        refs, visited = set(), set()
        for endpoint in endpoints:
            key = endpoint
            while key and key not in visited:
                visited.add(key)
                record = self.records.get(key, {})
                if record.get("kind") != "Requirement":
                    break
                artifacts = {self.records.get(a, {}).get("artifact") for a in record.get("sourceAnchors", [])}
                for artifact in artifacts:
                    value = sections.get(artifact, {}).get(key)
                    if value is not None:
                        refs.add((artifact, key, value))
                key = record.get("parent")
        if not refs:
            return base
        return digest(["sael-review-spec-sections-v1", base, sorted(refs)])

    def profile_module_sources(self, profile_id):
        """Build the ordered HDL module catalog once per immutable model/profile."""
        with self._sv_unit_lock:
            cached = self._profile_module_sources.get(profile_id)
            if cached is not None:
                return cached
            builds = self._profile_module_builds
            future = builds.get(profile_id)
            owner = future is None
            if owner:
                future = builds[profile_id] = Future()
        if not owner:
            return future.result()
        try:
            result = self._build_profile_module_sources(profile_id)
        except BaseException as error:
            with self._sv_unit_lock:
                builds.pop(profile_id, None)
                future.set_exception(error)
            raise
        with self._sv_unit_lock:
            self._profile_module_sources[profile_id] = result
            builds.pop(profile_id, None)
            future.set_result(result)
        return result

    def _build_profile_module_sources(self, profile_id):
        with self._sv_unit_lock:
            by_path = getattr(self, "_hdl_paths", None)
        if by_path is None:
            paths = defaultdict(list)
            artifacts = (((item["id"], item) for item in self.by_kind["Artifact"])
                         if hasattr(self, "by_kind") else self.records.items())
            for item_id, item in artifacts:
                if item.get("kind") == "Artifact" and item.get("artifactKind") in {
                        "rtl", "sva", "checker", "test", "uvm"}:
                    paths[item.get("path", "").replace("\\", "/")].append(item_id)
            paths = {path: tuple(ids) for path, ids in paths.items()}
            with self._sv_unit_lock:
                if getattr(self, "_hdl_paths", None) is None:
                    self._hdl_paths = paths
                by_path = self._hdl_paths
        modules, error = defaultdict(list), None
        for source_path in self.profiles[profile_id].get("orderedSources", []):
            normalized = source_path.replace("\\", "/")
            candidates = by_path.get(normalized, [])
            if len(candidates) != 1 or candidates[0] not in self.sources:
                error = "ordered source is missing or ambiguous: " + normalized
                break
            source_id = candidates[0]
            try:
                with self._sv_unit_lock:
                    names = self.sv_module_names.get(source_id)
                if names is None:
                    # Share the single-flight unit scan with outline and definition lookup.
                    units = self.sv_units(source_id)
                    names = tuple(name for name, entries in units.items() for _ in entries)
                    with self._sv_unit_lock:
                        names = self.sv_module_names.setdefault(source_id, names)
                for name in names:
                    modules[name].append(source_id)
            except (OSError, UnicodeError, ValueError) as exc:
                error = "bounded module scan failed for " + normalized + ": " + str(exc)
                break
        return ({name: tuple(ids) for name, ids in modules.items()}, error)

    def checks(self, cancel_event=None):
        # Legacy fixture hashes describe the Git LF checkout. Preserve raw
        # snapshot identity even on a Windows autocrlf working tree.
        demo = self.config["projectId"] == "DEMO-FIFO"
        self.stale = {k for k, s in self.sources.items()
                      if self.records[k]["contentHash"] != s.hash and
                      not (demo and self.records[k]["contentHash"] == s.lf_hash)}
        for aid, source in self.sources.items():
            provenance = self.records[aid].get("documentSource")
            if not provenance:
                continue
            try:
                if self.records[aid]["artifactKind"] != "spec":
                    raise ValueError("Invalid document source path or kind")
                previous = 0
                for location in provenance["locations"]:
                    if not previous < location["firstLine"] <= location["lastLine"] <= source.lines:
                        raise ValueError("Invalid document location")
                    previous = location["lastLine"]
                if self.document_hashes.get(aid) != provenance["hash"]:
                    self.stale.add(aid)
            except (OSError, ValueError):
                self.stale.add(aid)
        for aid in self.stale:
            self.report("ANC-001", aid, "Source hash changed", partial=True)
        # Bound per-anchor relocation scans. Large artifacts use explicit
        # baseline-assisted relocation until a batched search is available.
        self.range_anchor_counts = Counter(r["artifact"] for r in self.by_kind["Anchor"]
                                           if r["anchorKind"] == "range")
        self.resolve_range_batches(cancel_event)
        self.resolve_sv_batches(cancel_event)
        parents, revision_predecessors = {}, {}
        for rid, r in self.records.items():
            if r.get("edaConstraints"):
                ids = set()
                for constraint in r["edaConstraints"]:
                    if (constraint["id"] in ids or not set(constraint["profiles"]).issubset(self.profiles)
                            or not set(constraint["profiles"]).issubset(r["applicability"]["profiles"])):
                        self.report("REF-001", rid, "Invalid or duplicate EDA constraint: " + constraint["id"])
                    ids.add(constraint["id"])
            if r.get("diagramView"):
                import diagram
                import xml.etree.ElementTree as ET
                try:
                    if r["kind"] != "Artifact" or r.get("artifactKind") != "diagram" or rid not in self.sources:
                        raise ValueError("Diagram view requires a registered SVG artifact")
                    _, ids = diagram.read(self.sources[rid])
                    seen = set()
                    for item in r["diagramView"]["elements"]:
                        eid = item["elementId"]
                        if eid in seen:
                            raise ValueError("Duplicate diagram element: " + eid)
                        if eid not in ids:
                            self.report("ANC-001", rid, "Invalid diagram: Missing or duplicate diagram element: " + eid,
                                        partial=True)
                        seen.add(eid)
                        for aid in item["anchorIds"]:
                            self.ref(rid, aid, "Anchor")
                        for req in item["requirementIds"]:
                            self.ref(rid, req, "Requirement")
                except (ValueError, OSError, ET.ParseError) as exc:
                    self.report("ANC-001", rid, "Invalid diagram: " + str(exc), partial=True)
            if cancel_event is not None and cancel_event.is_set():
                raise source_index.IndexCancelled("project indexing canceled")
            if not set(profiles(r)).issubset(self.profiles):
                self.report("REF-001", rid, "Unknown profile")
            if r["kind"] == "Component" and self.profile in profiles(r):
                from semiconductor_model import check_component, compare_rtl_ports, compare_rtl_instance
                compiled, diagnostics = check_component(r, self.profiles[self.profile])
                if compiled is not None:
                    self.typed_components[rid] = compiled
                for rule, message, warning in diagnostics:
                    self.report(rule, rid, message, warning=warning, partial=warning)
                extension = r.get("extensions", {}).get("semiconductor", {})
                artifact_id, module_name = extension.get("rtlArtifactId"), extension.get("rtlModule")
                if compiled is not None and artifact_id and module_name:
                    artifact = self.records.get(artifact_id)
                    rtl_ports, error = None, None
                    if not artifact or artifact.get("kind") != "Artifact" or artifact.get("artifactKind") != "rtl":
                        error = "referenced artifact is not RTL"
                    elif self.profile not in artifact.get("profiles", []):
                        error = "RTL artifact is outside the selected profile"
                    elif artifact_id not in self.sources:
                        error = "RTL source is unavailable"
                    else:
                        index = self.sv_indexes.get(artifact_id)
                        if index is not None and index.parseLevel == "L1" and len(index.modules.get(module_name, [])) == 1:
                            module_index = index
                        else:
                            module_index = self.sv_module_index(artifact_id, module_name)
                        rtl_ports, error = module_index.module_ports(module_name, compiled["parameters"])
                    for rule, message, warning in compare_rtl_ports(r, compiled, rtl_ports, error):
                        self.report(rule, rid, message, artifactId=artifact_id)
                    if extension.get("rtlTopModule") and extension.get("rtlInstancePath"):
                        profile = self.profiles[self.profile]
                        top_module = extension["rtlTopModule"]
                        module_sources, path_error = defaultdict(list), None
                        if top_module not in profile.get("topModules", []):
                            path_error = "selected top module is not declared in the profile"
                        else:
                            module_sources, path_error = self.profile_module_sources(self.profile)
                        instance, instance_error = (None, path_error)
                        if instance_error is None:
                            def load_module(name):
                                candidates = module_sources.get(name, [])
                                if len(candidates) != 1:
                                    return None, ("module is missing or ambiguous: " + name)
                                source_id = candidates[0]
                                full = self.sv_indexes.get(source_id)
                                if full is not None and full.parseLevel == "L1" and len(full.modules.get(name, [])) == 1:
                                    return full, None
                                module_index = self.sv_module_index(source_id, name)
                                if module_index.parseLevel != "L1-selective":
                                    return None, "bounded module parse failed: " + name
                                return module_index, None

                            from sv_adapter import resolve_instance_path
                            instance, instance_error = resolve_instance_path(
                                load_module, top_module, extension["rtlInstancePath"], module_name,
                                compiled["parameters"], profile.get("parameterOverrides", {}))
                        for rule, message in compare_rtl_instance(r, compiled, instance, instance_error):
                            self.report(rule, rid, message, artifactId=artifact_id)
            viewpoints = [r["viewpoint"]] if "viewpoint" in r else r.get("viewpoints", [])
            if not set(viewpoints).issubset(VIEWPOINTS) or r.get("viewpointVersion", 1) != 1:
                self.report("COV-001", rid, "Unknown viewpoint or version", warning=True, partial=True)
            if len(fields(r)) != sum(len(r.get(k, [])) for k in ("acceptance", "stimulus", "preconditions", "expected")):
                self.report("ID-001", rid, "Duplicate field ID")
            if r.get("parent") and self.ref(rid, r["parent"], r["kind"]):
                parents[rid] = r["parent"]
            if r["kind"] == "Requirement":
                draft = r.get("extensions", {}).get("manualDraft", {})
                if isinstance(draft, dict) and "revises" in draft:
                    prior = draft["revises"]
                    if (not isinstance(prior, dict) or not isinstance(prior.get("id"), str)
                            or prior["id"] == rid or type(prior.get("revision")) is not int
                            or prior["revision"] < 1 or not isinstance(prior.get("digest"), str)
                            or not re.fullmatch(r"[0-9a-f]{64}", prior["digest"])):
                        self.report("REF-001", rid, "Invalid requirement revision reference")
                    else:
                        predecessor = self.ref(rid, prior["id"], "Requirement")
                        if predecessor:
                            revision_predecessors[rid] = prior["id"]
                        if predecessor and (predecessor["lifecycle"] == "deprecated"
                                            or not set(profiles(r)).intersection(profiles(predecessor))):
                            self.report("REF-001", rid, "Requirement revision predecessor unavailable in profile")
                        if predecessor and (predecessor["revision"] != prior["revision"]
                                            or digest(predecessor) != prior["digest"]):
                            self.report("REV-001", rid, "Requirement revision predecessor changed", partial=True)
            if (r["kind"] == "Anchor" and rid not in self.resolved
                    and rid not in self.sv_checked and rid not in self.range_checked):
                self.check_anchor(r, cancel_event)
            for aid in r.get("sourceAnchors", []):
                anchor = self.ref(rid, aid, "Anchor")
                if anchor and r["kind"] == "Requirement" and r["authority"] == "source_document":
                    artifact = self.records.get(anchor["artifact"], {})
                    if artifact.get("kind") == "Artifact" and artifact.get("artifactKind") != "spec":
                        self.report("REF-001", rid, "Requirement source is not a specification artifact: " + aid)
            if r["kind"] == "DecisionTable":
                self.check_decision_table(r)
            if r["kind"] in ("DomainDefinition", "ResourceDefinition", "OperationDefinition", "InteractionCase"):
                from combination_record_validation import check_record
                check_record(self, r)
            if r["kind"] in ("GapRecord", "GapAction"):
                from gap_record import check_canonical
                check_canonical(self, r)
            if r.get("authority") == "source_document" and not r["sourceAnchors"]:
                self.report("ANC-001", rid, "Missing source anchor", partial=True)
        done = set()
        for node in sorted(parents):
            path, positions = [], {}
            while node in parents and node not in done:
                if node in positions:
                    # Report only cycle members, including self-loops. A
                    # descendant leading into a cycle is not itself cyclic.
                    for member in path[positions[node]:]:
                        self.report("HIER-001", member, "Parent cycle")
                    break
                positions[node] = len(path)
                path.append(node)
                node = parents[node]
            done.update(path)
        done = set()
        for node in sorted(revision_predecessors):
            path, positions = [], {}
            while node in revision_predecessors and node not in done:
                if node in positions:
                    for member in path[positions[node]:]:
                        self.report("REF-001", member, "Requirement revision predecessor cycle")
                    break
                positions[node] = len(path)
                path.append(node)
                node = revision_predecessors[node]
            done.update(path)
        self.check_reviews()
        for r in self.by_kind["VerificationObligation"]:
            rid = r["id"]
            req = self.ref(rid, r["requirementId"], "Requirement", r["acceptanceId"], "acceptance")
            if req and r["profileId"] not in profiles(req):
                self.report("REF-001", rid, "Incompatible obligation profile")
            if r["reviewId"]:
                self.ref(rid, r["reviewId"], "Review")
            if r["profileId"] != self.profile:
                continue
            if r["applicability"] == "NA" and not approved_na(self, r):
                self.report("COV-001", rid, "Unapproved NA")
            if r["applicability"] == "undecided":
                self.report("COV-001", rid, "Applicability undecided", warning=True, partial=True)
        for r in self.by_kind["VerificationPattern"]:
            self.check_pattern(r)
        links = defaultdict(set)
        approved = defaultdict(set)
        for r in self.by_kind["Trace"]:
            self.check_trace(r)
            if r["id"] not in self.valid_traces:
                continue
            status = self.reviews.get(r["id"], {}).get("decision")
            if status != "rejected":
                links[r["from"]["id"]].add(r["relation"])
            if status == "approved":
                approved[r["from"]["id"]].add(r["relation"])
        for req in self.by_kind["Requirement"]:
            if req["verificationScope"] != "leaf" or self.profile not in profiles(req):
                continue
            rid = req["id"]
            for rel in req["requiredRelations"]:
                if rel not in links[rid]:
                    self.report("TRC-001", rid, "Missing " + rel)
                elif rel not in approved[rid]:
                    self.report("TRC-001", rid, "Only candidates for " + rel, warning=True, partial=True)
        from evidence import evaluate
        evaluate(self)

    def check_decision_table(self, r):
        rid = r["id"]
        if r["profileId"] not in self.profiles:
            self.report("REF-001", rid, "Unknown profile: " + r["profileId"])
        for domain_id in dict.fromkeys(item["domainRef"] for group in ("axes", "outputs") for item in r[group]):
            domain = self.ref(rid, domain_id, "DomainDefinition")
            if domain and (domain.get("lifecycle") == "deprecated" or domain["profileId"] != r["profileId"]):
                self.report("REF-001", rid, "Domain unavailable for table profile: " + domain_id)
        component_refs = [r["componentRef"]] + [item["observable"]["componentRef"]
                                              for group in ("axes", "outputs") for item in r[group]]
        for component_id in dict.fromkeys(component_refs):
            component = self.ref(rid, component_id, "Component")
            if component and (component.get("lifecycle") == "deprecated" or r["profileId"] not in profiles(component)):
                self.report("REF-001", rid, "Component unavailable for table profile: " + component_id)
        anchors = list(r["sourceAnchorRefs"])
        anchors += [a for c in r["domainConstraints"] for a in c["sourceAnchorRefs"]]
        for group in ("axes", "outputs"):
            anchors += [a for item in r[group] for a in item["sourceAnchorRefs"]]
        anchors += [a for axis in r["axes"] for p in axis["partitions"] for a in p["sourceAnchorRefs"]]
        anchors += [a for rule in r["rules"] for key in ("sourceAnchorRefs", "priorityAnchorRefs")
                    for a in rule[key]]
        anchors += [a for rule in r["rules"] for expectation in rule["expectations"].values()
                    for a in expectation["sourceAnchorRefs"]]
        for aid in dict.fromkeys(anchors):
            self.ref(rid, aid, "Anchor")
        for label, items in (("axis", r["axes"]), ("output", r["outputs"]), ("rule", r["rules"]),
                             ("domain constraint", r["domainConstraints"])):
            if len({i["id"] for i in items}) != len(items):
                self.report("ID-001", rid, f"Duplicate {label} ID")
        for axis in r["axes"]:
            if len({p["id"] for p in axis["partitions"]}) != len(axis["partitions"]):
                self.report("ID-001", rid, "Duplicate partition ID in axis " + axis["id"])
        partitions = {a["id"]: {p["id"] for p in a["partitions"]} for a in r["axes"]}
        outputs = {o["id"] for o in r["outputs"]}
        for rule in r["rules"]:
            for axis_id, chosen in rule["selector"].items():
                if axis_id not in partitions or not set(chosen) <= partitions[axis_id]:
                    self.report("REF-001", rid, f"Rule {rule['id']} selects an unknown axis or partition")
            if not set(rule["expectations"]) <= outputs:
                self.report("REF-001", rid, f"Rule {rule['id']} expects an unknown output")

    def waivers(self, baseline):
        from verification_waiver import canonical_diagnostic_waiver_valid
        waivers = self.by_kind["Waiver"][:]
        if baseline:
            entry = read_object(Path(baseline))
            validate(entry)
            if entry["kind"] != "Waiver":
                raise ValueError("expected a Waiver baseline")
            waivers.append(entry)
        now = datetime.now(timezone.utc)
        for w in waivers:
            if w["profileId"] != self.profile:
                continue
            target = w["targetId"]
            if (target not in self.records or not canonical_diagnostic_waiver_valid(
                    w, self.target_digest(target), self.profile, now, self.reviews.get(w["id"]))):
                self.report("REV-001", w["id"], "Unapproved, expired, invalid or stale waiver")
                continue
            for d in self.diagnostics:
                if (d["entityId"] == target and d["ruleId"] == w["ruleId"]
                        and d["ruleId"] not in {"SCH-001", "SEC-001", "ID-001"}):
                    d.update(waiverId=w["id"], blocking=False)


def load(project, profile=None, strict=False, *, full=False, dry_run=False, baseline=None,
         previous=None, cancel_event=None, verify=False, allow_bundles=False, progress=None):
    if type(allow_bundles) is not bool:
        raise ValueError("allow_bundles must be boolean")
    model = Model(project, profile, strict)
    model.allow_bundles = allow_bundles
    if previous is not None and getattr(previous, "allow_bundles", False) != allow_bundles:
        previous = None
    if progress:
        progress("records", 0, None)
    model.collect(None if full else previous, cancel_event=cancel_event, verify=verify, progress=progress)
    if cancel_event is not None and cancel_event.is_set():
        raise source_index.IndexCancelled("project indexing canceled")
    if dry_run:
        return model
    if progress:
        progress("sources", 0, len(model.paths))
    source_errors = {}
    model.sources = source_index.index_files(model.paths, model.root, full=full,
        verify=verify, previous=previous.sources if verify and previous and not full else None,
        cancel_event=cancel_event, progress=progress, source_errors=source_errors)
    model.rejected_source_stamps = {model.paths[artifact]: error["stamp"]
                                    for artifact, error in source_errors.items()}
    for artifact, error in source_errors.items():
        model.report("ANC-001", artifact, error["message"], partial=True)
    if cancel_event is not None and cancel_event.is_set():
        raise source_index.IndexCancelled("project indexing canceled")
    if previous and not full and previous.profile == model.profile:
        for art, index in getattr(previous, "sv_indexes", {}).items():
            if (art in model.sources and art in previous.sources
                    and model.sources[art].hash == previous.sources[art].hash
                    and model.sources[art].stamp == previous.sources[art].stamp):
                model.sv_indexes[art] = index
        # The previous snapshot can still serve requests while the new one
        # builds. Copy mutable unit caches under their owning lock.
        with previous._sv_unit_lock:
            previous_names = list(previous.sv_module_names.items())
            previous_units = list(previous.sv_unit_ranges.items())
            previous_named = list(previous._sv_named_cache.items())
        for art, names in previous_names:
            if (art in model.sources and art in previous.sources
                    and model.sources[art].hash == previous.sources[art].hash
                    and model.sources[art].stamp == previous.sources[art].stamp):
                model.sv_module_names[art] = names
        for (art, name), index in getattr(previous, "sv_module_indexes", {}).items():
            if (art in model.sources and art in previous.sources
                    and model.sources[art].hash == previous.sources[art].hash
                    and model.sources[art].stamp == previous.sources[art].stamp):
                model.sv_module_indexes[(art, name)] = index
        for art, units in previous_units:
            if (art in model.sources and art in previous.sources
                    and model.sources[art].hash == previous.sources[art].hash
                    and model.sources[art].stamp == previous.sources[art].stamp):
                model.sv_unit_ranges[art] = units
        for art, named in previous_named:
            if (art in model.sources and art in previous.sources
                    and model.sources[art].hash == previous.sources[art].hash
                    and model.sources[art].stamp == previous.sources[art].stamp):
                model._sv_named_cache[art] = named
        with previous._sv_anchor_lock:
            previous_anchors = list(previous.sv_anchor_indexes.items())
        for (art, name), index in previous_anchors:
            if (art in model.sources and art in previous.sources
                    and model.sources[art].hash == previous.sources[art].hash
                    and model.sources[art].stamp == previous.sources[art].stamp):
                model._remember_sv_anchor_index((art, name), index)
    manifest = {p.relative_to(model.root).as_posix(): h for p,h in model.manifest.items()}
    # Even rejected sources participate in snapshot identity. Their bytes are
    # unavailable to navigation, but changes must invalidate prior diagnostics.
    for artifact, error in source_errors.items():
        manifest["@source-invalid/" + artifact] = error["hash"]
    from document_source import verified_hashes
    model.document_hashes = {}
    model.document_stamps = {}
    roots = [safe_path(model.root, p) for p in model.config["roots"]["specs"]]
    document_paths = {}
    for aid in model.sources:
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("document indexing canceled")
        provenance = model.records[aid].get("documentSource")
        if not provenance:
            continue
        try:
            path = safe_path(model.root, provenance["path"])
            if not any(path.is_relative_to(root) for root in roots) or model.ignored(path):
                raise ValueError("Invalid document source")
            document_paths[aid] = path
        except (OSError, ValueError):
            document_paths[aid] = None
    observations, pending = {}, []
    prior_stamps = getattr(previous, "document_stamps", {}) if previous and not full and not verify else {}
    for path in dict.fromkeys(p for p in document_paths.values() if p is not None):
        if cancel_event is not None and cancel_event.is_set():
            raise source_index.IndexCancelled("document indexing canceled")
        prior = prior_stamps.get(path)
        try:
            stamp = source_index.version(path.stat())
        except OSError:
            stamp = None
        if prior is not None and prior[0] == stamp:
            observations[path] = prior
        else:
            pending.append(path)
    observations.update(verified_hashes(pending, cancel_event, with_stamps=True))
    model.document_stamps = {path: item for path, item in observations.items() if item is not None}
    for aid, path in document_paths.items():
        observation = observations.get(path)
        observed = observation[1] if observation is not None else None
        model.document_hashes[aid] = observed
        manifest["@document/" + aid] = observed
    # Published records are immutable. Reused inputs retain object identity;
    # freshly read records must always be hashed, even when their IDs match.
    model.record_digests = record_hashes(model.records, previous if not full else None)
    model.snapshot_id = snapshot_id(model.config, model.profile, model.records, model.sources, manifest,
                                    record_digests=model.record_digests)
    if previous and not full and previous.profile == model.profile:
        for aid in previous.resolved:
            anchor = model.records.get(aid)
            if anchor is not previous.records.get(aid):
                continue
            key = anchor["artifact"]
            if model.document_hashes.get(key) != previous.document_hashes.get(key):
                continue
            if (key in model.sources and key in previous.sources
                    and previous.sources[key].hash == model.sources[key].hash
                    and model.records[key] is previous.records[key]):
                span = previous.anchor_spans.get(aid)
                if span is not None:
                    model.anchor_spans[aid] = span
                    model.resolved.add(aid)
    if progress:
        progress("checks", 0, None)
    from sael.source.spec_sections import capture
    model.spec_sections = capture(model, previous if not full else None, cancel_event)
    model.checks(cancel_event=cancel_event)
    model.waivers(baseline)
    model.diagnostics.sort(key=diagnostic_sort_key)
    return model


@lru_cache(maxsize=1)
def ras_validator():
    from jsonschema import Draft202012Validator
    return Draft202012Validator(read_object(RESOURCE_ROOT / "contracts/schemas/ras-contract-candidate.schema.json"))


def check_ras_records(records, snapshot_id, profile_id, anchor_ids=None):
    """docs/46 §9.1 candidate check. Returns findings; never infers missing values.

    Records of another snapshot/profile are reported as stale and are not used to resolve refs.
    sourceAnchorRefs are resolved only when anchor_ids is given.
    """
    findings = []

    def add(code, record, message):
        findings.append({"code": code, "id": record.get("id") if isinstance(record, dict) else None, "message": message})

    valid, seen, stale_ids = [], set(), set()
    for record in records:
        errors = sorted(ras_validator().iter_errors(record), key=lambda e: list(e.path))
        if errors:
            add("RAS-SCHEMA", record, errors[0].message[:200])
            continue
        if record["id"] in seen:
            add("RAS-DUPLICATE-ID", record, "duplicate record id")
            continue
        seen.add(record["id"])
        if record["snapshotId"] != snapshot_id or record["profileId"] != profile_id:
            add("RAS-STALE", record, "snapshot or profile differs from the current one")
            stale_ids.add(record["id"])
            continue
        valid.append(record)
    by_id = {r["id"]: r for r in valid}
    syndrome_classes = {}
    for r in valid:
        if anchor_ids is not None and not set(r["sourceAnchorRefs"]) <= set(anchor_ids):
            add("RAS-ANCHOR-MISSING", r, "sourceAnchorRefs not found among current-snapshot anchors")
        if r["kind"] == "Protection":
            width = r["dataBits"] + r["checkBits"]
            for field in ("guaranteedDetection", "guaranteedCorrection"):
                if r[field] != "unknown" and r[field] > width:
                    add("RAS-GUARANTEE-RANGE", r, field + " exceeds dataBits+checkBits")
            if "unknown" not in (r["guaranteedDetection"], r["guaranteedCorrection"]) \
                    and r["guaranteedCorrection"] > r["guaranteedDetection"]:
                add("RAS-GUARANTEE-ORDER", r, "guaranteedCorrection exceeds guaranteedDetection")
        elif r["kind"] == "FaultInjection":
            target = by_id.get(r["targetRef"])
            if target is None and r["targetRef"] in stale_ids:
                add("RAS-STALE", r, "targetRef belongs to a record of another snapshot or profile")
            elif target is None:
                add("RAS-REF", r, "targetRef not found among current-snapshot records")
            elif target["kind"] != "Protection":
                add("RAS-REF-KIND", r, "targetRef is not a Protection")
            elif target["instancePath"] != r["instancePath"]:
                add("RAS-INSTANCE-MISMATCH", r, "targetRef belongs to another instance")
            elif max(r["bitPositions"]) >= target["dataBits"] + target["checkBits"]:
                add("RAS-BIT-RANGE", r, "bitPositions outside dataBits+checkBits")
        elif r["kind"] == "ErrorClass":
            key = (tuple(r["instancePath"]), r["syndromeClass"])
            prior = syndrome_classes.setdefault(key, r["classification"])
            if prior != r["classification"]:
                add("RAS-SYNDROME-CONFLICT", r, "same instance/syndrome has conflicting classifications")
    return findings


def load_solver_query(task):
    """Validate a solver query candidate (docs/91 8.3) and return it unchanged. Not a record kind."""
    from jsonschema import Draft202012Validator
    schema = json.loads((RESOURCE_ROOT / "contracts/schemas/solver-reachability-candidate.schema.json")
                        .read_text(encoding="utf-8"))
    error = next(Draft202012Validator(schema).iter_errors(task), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message[:240]}")
    expectations = task.get("expectations")
    if expectations is not None and len(expectations) != len(task["queries"]):
        raise ValueError("$.expectations: one expectation per condition required")
    return task


def load_generation_targets(model, cases=None):
    """docs/81 7.1: split targets from loaded leaf Requirement/Obligation records. Candidates only."""
    from ai_verification_generation_model import split_leaf_targets
    def spec_anchor(ref):
        anchor = model.records.get(ref, {})
        return (ref in model.resolved and anchor.get("kind") == "Anchor" and
                model.records.get(anchor.get("artifact"), {}).get("artifactKind") == "spec")
    anchors = {r["id"]: [a for a in r.get("sourceAnchors", []) if spec_anchor(a)]
               for r in model.by_kind["Requirement"]}
    obligations = [dict(o, sourceAnchorRefs=anchors.get(o.get("requirementId"), []))
                   for o in model.by_kind["VerificationObligation"] if o.get("lifecycle") != "deprecated"]
    if cases is None:
        cases = model.by_kind.get("InteractionCase", [])
    return split_leaf_targets(model.by_kind["Requirement"], obligations, list(cases), model.profile)


CHIPLET_SCHEMA = RESOURCE_ROOT / "contracts/schemas/chiplet-contract-candidate.schema.json"


@lru_cache(maxsize=1)
def chiplet_validator():
    from jsonschema import Draft202012Validator
    return Draft202012Validator(json.loads(CHIPLET_SCHEMA.read_text("utf8")))


def load_chiplet_contract(records, *, snapshot, profile):
    """Check candidate Die/Link/Lane/TrainingRule records (docs/53 9.1).

    Returns (accepted, problems). Other snapshot/profile records are rejected as
    stale; unresolved references are reported, never filled in.
    """
    accepted, problems, seen = [], [], {}
    for index, record in enumerate(records):
        where = record.get("id", "#%d" % index) if isinstance(record, dict) else "#%d" % index
        errors = sorted(e.message for e in chiplet_validator().iter_errors(record))
        if errors:
            problems.append({"id": where, "code": "schema", "detail": errors[0]})
        elif record["baseSnapshotId"] != snapshot or record["profileId"] != profile:
            problems.append({"id": where, "code": "stale", "detail": "snapshot/profile mismatch"})
        elif record["id"] in seen:
            problems.append({"id": where, "code": "duplicate", "detail": "duplicate id"})
        else:
            seen[record["id"]] = record
            accepted.append(record)
    for record in accepted:
        refs = []
        if record["kind"] == "Link":
            refs += [("laneRefs", r, "Lane") for r in record["laneRefs"]]
            ref = record["trainingFsmRef"]
            if ref["status"] == "specified":
                refs.append(("trainingFsmRef", ref["value"], "TrainingRule"))
        for field, target, kind in refs:
            if not isinstance(target, str) or seen.get(target, {}).get("kind") != kind:
                problems.append({"id": record["id"], "code": "unresolved",
                                 "detail": "%s -> %r is not a %s" % (field, target, kind)})
    return accepted, problems


def load_power_contract(records, *, snapshot_id, profile_id, anchor_ids=None, instance_ids=None):
    """Check candidate docs/47 9.1 power records; returns power_contract findings, nothing is repaired."""
    return power_contract.check_bundle(records, snapshot_id, profile_id, anchor_ids, instance_ids)


def load_interrupt_candidate(records, *, snapshot_id, profile_id, anchor_ids, retired_ids=frozenset()):
    """Check candidate InterruptSource/Route/ExceptionRule records (docs/45 9.1); returns interrupt_model findings."""
    return interrupt_model.check_set(records, snapshot_id=snapshot_id, profile_id=profile_id,
                                     anchor_ids=anchor_ids, retired_ids=retired_ids)


ELABORATED_SCHEMA = RESOURCE_ROOT / "contracts/schemas/elaborated-design-candidate.schema.json"


@lru_cache(maxsize=1)
def elaborated_validator():
    from jsonschema import Draft202012Validator
    return Draft202012Validator(read_object(ELABORATED_SCHEMA))


def load_elaborated_candidate(record):
    """Check a docs/92 8.1 adapter result. Returns (accepted, problems); L1 never stands in for L3."""
    if not isinstance(record, dict):
        return None, [dict(code="not_object")]
    error = next(iter(sorted(elaborated_validator().iter_errors(record), key=lambda e: e.json_path)), None)
    if error:
        return None, [dict(code="schema", message=error.message[:240])]
    levels = ("L1", "L2", "L3")
    quality, problems = record["quality"], []
    if record["stage"] == "parse" and quality not in ("L1", "unknown"):
        problems.append(dict(code="parse_overclaim"))
    above = list(levels) if quality == "unknown" else list(levels[levels.index(quality) + 1:])
    if not set(above) <= set(record["unsupported"]):
        problems.append(dict(code="unsupported_not_declared"))
    if quality in levels and quality in record["unsupported"]:
        problems.append(dict(code="quality_listed_unsupported"))
    if quality != "unknown" and not record["coveredFiles"]:
        problems.append(dict(code="quality_without_coverage"))
    return (None if problems else record), problems


def load_memory_candidate(records, *, snapshot, profile):
    """Check docs/42 9.1 candidate records. Returns (accepted, problems); nothing is defaulted or repaired."""
    import memory_model
    records = list(records or [])
    problems, fresh = [], []
    for index, record in enumerate(records):
        ok = isinstance(record, dict)
        where = record.get("id") if ok and isinstance(record.get("id"), str) else "#%d" % index
        profiles = record.get("profiles") if ok else None
        if ok and (record.get("snapshotId") != snapshot or (isinstance(profiles, list) and profile not in profiles)):
            problems.append({"id": where, "code": "stale", "detail": "snapshot/profile mismatch"})
        else:
            fresh.append(record)
    for finding in memory_model.check_model(fresh):
        problems.append({"id": finding.get("id"), "code": finding["code"],
                         "detail": finding.get("field") or finding.get("ref") or ""})
    bad = {p["id"] for p in problems}
    accepted = [r for r in fresh if isinstance(r, dict) and r.get("id") not in bad]
    return accepted, problems


SOC_CANDIDATE_SCHEMA = RESOURCE_ROOT / "contracts/schemas/soc-consistency-candidate.schema.json"


@lru_cache(maxsize=1)
def soc_candidate_validator():
    from jsonschema import Draft202012Validator
    return Draft202012Validator(read_object(SOC_CANDIDATE_SCHEMA))


def load_soc_candidates(records):
    """Check docs/54 9.1 candidate records. Returns (accepted, problems); unresolved items stay unknown."""
    validator = soc_candidate_validator()
    accepted, problems, seen, ambiguous = [], [], {}, set()
    for index, record in enumerate(records):
        rid = record.get("id") if isinstance(record, dict) else None
        error = next(validator.iter_errors(record), None) if isinstance(record, dict) else None
        if not isinstance(record, dict):
            problems.append(dict(index=index, id=None, code="not_object"))
        elif error:
            problems.append(dict(index=index, id=rid, code="schema", message=error.message[:240]))
        elif rid in seen:
            problems.append(dict(index=index, id=rid, code="duplicate_id"))
            ambiguous.add(rid)
        else:
            seen[rid] = record
            accepted.append(record)
    # Neither copy can be used as authoritative reference data.
    accepted = [record for record in accepted if record["id"] not in ambiguous]
    for rid in ambiguous:
        seen.pop(rid, None)
    for record in accepted:
        rid, kind = record["id"], record["kind"]

        def bad(code, ref=None):
            problems.append(dict(id=rid, code=code, **({"ref": ref} if ref else {})))
        if kind == "IntegrationContract":
            if record["topRef"] not in record["instanceScope"]:
                bad("top_outside_scope", record["topRef"])
            for ref in record["ipBindings"]:
                target = seen.get(ref)
                if target is None:
                    bad("unresolved_ip_binding", ref)
                elif target["kind"] != "IpBinding":
                    bad("ref_kind_mismatch", ref)
                else:
                    if target["snapshotId"] != record["snapshotId"] or target["profileId"] != record["profileId"]:
                        bad("snapshot_or_profile_mismatch", ref)
                    if target["profileRef"] != record["profileRef"]:
                        bad("contract_profile_mismatch", ref)
                    if target["instanceRef"] not in record["instanceScope"]:
                        bad("binding_outside_scope", ref)
        elif kind == "Finding":
            if not record["sourceAnchors"] and record.get("missingEvidence") is not True:
                bad("missing_anchor_not_declared")
            if record["sourceAnchors"] and record.get("missingEvidence"):
                bad("missing_evidence_contradiction")
            if rid in record["dependencyRefs"]:
                bad("self_dependency", rid)
        elif kind == "IpBinding" and record["instanceRef"] not in record["instanceScope"]:
            bad("instance_outside_scope", record["instanceRef"])
    return accepted, problems


def soc_finding_judgement(record):
    """Return the classification to display for a Finding; 'unknown' when evidence is absent or classification is unknown."""
    if not isinstance(record, dict) or record.get("kind") != "Finding":
        return "unknown"
    classification = record.get("classification")
    if (not isinstance(classification, str) or classification == "unknown"
            or record.get("missingEvidence") is True or not record.get("sourceAnchors")):
        return "unknown"
    return classification


_ADAPTER_CANDIDATE_SCHEMA = RESOURCE_ROOT / "contracts/schemas/ai-provider-adapter-candidate.schema.json"
ADAPTER_CANDIDATE_TYPES = ("capabilities", "modelRequest", "modelResult")


@lru_cache(maxsize=1)
def adapter_candidate_validators():
    from jsonschema import Draft202012Validator
    schema = json.loads(_ADAPTER_CANDIDATE_SCHEMA.read_text("utf8"))
    return {name: Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": schema["$defs"]})
            for name in ADAPTER_CANDIDATE_TYPES}


def check_adapter_candidate(name, value):
    """Return sorted schema error messages for a docs/87 7.1 candidate type."""
    if name not in ADAPTER_CANDIDATE_TYPES:
        raise ValueError("unknown adapter candidate type")
    return sorted(error.message for error in adapter_candidate_validators()[name].iter_errors(value))


@lru_cache(maxsize=None)
def expression_candidate_validators():
    from jsonschema import Draft202012Validator
    schema = read_object(RESOURCE_ROOT / "contracts" / "schemas" / "expression-engine-candidate.schema.json")
    return {name: Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": schema["$defs"]})
            for name in ("exprNode", "evalContext", "evalResult")}


def check_expression_candidate(name, value):
    """Return sorted schema error messages for a docs/90 8.2 candidate type; empty means well-formed only."""
    return sorted(e.message for e in expression_candidate_validators()[name].iter_errors(value))


@lru_cache(maxsize=1)
def ai_quality_validator():
    from jsonschema import Draft202012Validator
    path = RESOURCE_ROOT / "contracts" / "schemas" / "ai-quality-regression-candidate.schema.json"
    return Draft202012Validator(read_object(path))


def validate_ai_quality(obj):
    """Candidate GoldSet/Experiment check (docs/88 7.1). Raises ValueError on violation."""
    kind = obj.get("kind") if isinstance(obj, dict) else None
    if kind not in ("GoldSet", "Experiment"):
        raise ValueError("unknown AI quality kind")
    error = next(ai_quality_validator().iter_errors(obj), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message[:240]}")
    if kind == "Experiment" and experiment_determinism(obj) == "nondeterministic" and obj["repeatCount"] < 2:
        raise ValueError("nondeterministic experiment needs repeatCount > 1")
    if kind == "GoldSet":
        ids = [case["id"] for case in obj["cases"]]
        keys = [case["targetKey"] for case in obj["cases"]]
        if len(set(ids)) != len(ids) or len(set(keys)) != len(keys):
            raise ValueError("duplicate GoldSet case id or targetKey")
        for case in obj["cases"]:
            if case["authorRef"] in obj["reviewerRefs"]:
                raise ValueError(f"case {case['id']}: author must be independent of reviewers")
            if case["label"] == "defined" and not case["requiredAnchors"] and not case["normalControl"]:
                raise ValueError(f"case {case['id']}: defined case needs requiredAnchors or normalControl")
            required = {a["anchorRef"] for a in case["requiredAnchors"]}
            if required & set(case["forbiddenCandidates"]):
                raise ValueError(f"case {case['id']}: anchor both required and forbidden")


DEFAULT_REPEAT_COUNT = 3
BASELINE_DEFINITIONS = {
    "A": "ID/タグ検索",
    "B": "symbol+AST検索",
    "C": "B+LLM候補",
    "D": "C+独立反証レビュー",
}


def experiment_determinism(experiment):
    """'nondeterministic' if temperature > 0, 'deterministic' if temperature == 0 with a seed, else 'unknown'."""
    temperature = experiment.get("temperature")
    if temperature is None:
        return "unknown"
    if temperature > 0:
        return "nondeterministic"
    return "deterministic" if experiment.get("seed") is not None else "unknown"


def _gold_secrets(gold):
    secrets = {gold["id"], gold["digest"]}
    for case in gold["cases"]:
        secrets.add(case["id"])
        secrets.add(case["targetKey"])
        secrets.update(case["forbiddenCandidates"])
        for anchor in case["requiredAnchors"]:
            secrets.add(anchor["anchorRef"])
            secrets.add(anchor["expectation"])
        for group in case["alternatives"]:
            secrets.update(group)
    return secrets


def gold_context_leaks(gold, context_items):
    """Return context items that equal or contain gold content; gold must not enter generation/refutation context."""
    secrets = tuple(s for s in _gold_secrets(gold) if isinstance(s, str) and s)

    def leaks(value):
        if isinstance(value, str):
            return any(secret in value for secret in secrets)
        if isinstance(value, dict):
            return any(leaks(key) or leaks(item) for key, item in value.items())
        if isinstance(value, (list, tuple)):
            return any(leaks(item) for item in value)
        return False

    return [item for item in context_items if leaks(item)]


def build_model_context(gold, context_items):
    """Assemble a generation/refutation context, rejecting any item that leaks gold content."""
    context_items = list(context_items)
    leaks = gold_context_leaks(gold, context_items)
    if leaks:
        raise ValueError(f"gold content in model context: {leaks[0]!r}")
    return list(context_items)


def check_experiment_gold(experiment, gold):
    """Experiment must target this exact GoldSet; snapshotId/profileId, when the experiment states them, must match."""
    if experiment["goldDigest"] != gold["digest"]:
        raise ValueError("experiment goldDigest does not match GoldSet digest")
    for field in ("snapshotId", "profileId"):
        if field in experiment and experiment[field] != gold[field]:
            raise ValueError(f"experiment {field} does not match GoldSet {field}")


def check_gold_split(development, evaluation):
    """Development and evaluation GoldSets must be separate and share no target key."""
    if development.get("split") != "development" or evaluation.get("split") != "evaluation":
        raise ValueError("split labels must be development/evaluation")
    if development["id"] == evaluation["id"] or development["digest"] == evaluation["digest"]:
        raise ValueError("development and evaluation GoldSets must be distinct")
    shared = {c["targetKey"] for c in development["cases"]} & {c["targetKey"] for c in evaluation["cases"]}
    if shared:
        raise ValueError(f"targetKey shared across split: {sorted(shared)[0]}")


def compare_experiments(experiments):
    """A/B/C/D comparison requires identical inputs and distinct baselines; otherwise unknown."""
    if len(experiments) < 2:
        return "unknown"
    if any(e["baselineKind"] not in BASELINE_DEFINITIONS for e in experiments):
        return "unknown"
    same = ("goldDigest", "modelVersion", "templateDigest", "retrievalDigest", "policyDigest",
            "snapshotId", "profileId", "repeatCount", "seed", "temperature")
    for field in same:
        if len({json.dumps(e.get(field)) for e in experiments}) != 1:
            return "unknown"
    if len({e["baselineKind"] for e in experiments}) != len(experiments):
        return "unknown"
    limits = {json.dumps(e["limits"], sort_keys=True) for e in experiments}
    return "comparable" if len(limits) == 1 else "unknown"


def trial_distribution(trials, repeat_count):
    """Outcome counts over all planned trials; missing/failed trials stay in the denominator."""
    if type(repeat_count) is not int or repeat_count < 1:
        raise ValueError("repeatCount must be a positive integer")
    trials = list(trials)
    outcomes = ("completed", "failed", "no_response", "budget_stopped")
    counts = {name: 0 for name in outcomes}
    for trial in trials:
        if trial not in outcomes:
            raise ValueError(f"unknown trial outcome: {trial}")
        counts[trial] += 1
    if len(trials) > repeat_count:
        raise ValueError("more trials than repeatCount")
    counts["not_run"] = repeat_count - len(trials)
    counts["denominator"] = repeat_count
    return counts


def trial_report(experiment, trials):
    """Per-trial outcomes plus distribution; determinism is 'unknown' when temperature/seed do not settle it."""
    trials = list(trials)
    repeat_count = experiment["repeatCount"]
    determinism = experiment_determinism(experiment)
    if determinism == "nondeterministic" and repeat_count < 2:
        raise ValueError("nondeterministic experiment needs repeatCount > 1")
    distribution = trial_distribution(trials, repeat_count)
    per_trial = [dict(trial=i + 1, outcome=trials[i] if i < len(trials) else "not_run")
                 for i in range(repeat_count)]
    return dict(determinism=determinism, perTrial=per_trial, distribution=distribution,
                status="unknown" if determinism == "unknown" else "recorded")


P0_TARGETS = {
    'initial_interactive_p95_ms': 1500,
    'cached_select_to_counterpart_p95_ms': 150,
    'uncached_10k_line_open_p95_ms': 500,
}
BASELINE_FIXTURE = {'requirements': 10_000, 'links': 50_000, 'rtlLines': 1_000_000}
STANDARD_ENVIRONMENT = {'cpuCores': 8, 'ramBytes': 32 * 1024 ** 3}


@lru_cache(maxsize=1)
def performance_scale_validator():
    from jsonschema import Draft202012Validator
    schema = read_object(RESOURCE_ROOT / 'contracts' / 'schemas' / 'performance-scale-candidate.schema.json')
    return Draft202012Validator(schema)


def load_performance_scale_candidate(obj):
    """Validate a candidate document; absent memory fields are normalized to None (not measured)."""
    error = next(performance_scale_validator().iter_errors(obj), None)
    if error:
        raise ValueError(f"{error.json_path}: {error.message[:240]}")
    ids = [p['id'] for p in obj.get('profiles', [])]
    if len(ids) != len(set(ids)):
        raise ValueError('$.profiles: duplicate profile id')
    result = json.loads(json.dumps(obj))
    for m in result.get('measurements', []):
        for key in ('peakCoreRssBytes', 'peakBrowserMemoryBytes', 'transferredBytes'):
            m.setdefault(key, None)
    for b in result.get('budgets', []):
        b.setdefault('limit', None)
    return result


def standard_environment_check(profile):
    """Per-item 'met'/'unmet'/'unknown' against the docs/05 standard environment; no guessing."""
    hw = profile.get('hardware') or {}
    cores, ram = hw.get('cpuCores'), hw.get('ramBytes')
    os_name = str(profile.get('os') or '').lower()
    storage = str(hw.get('storage') or '').lower()
    browser = str(profile.get('browser') or '').lower()
    return {
        'cpuCores': 'unknown' if cores is None else 'met' if cores >= STANDARD_ENVIRONMENT['cpuCores'] else 'unmet',
        'ramBytes': 'unknown' if ram is None else 'met' if ram >= STANDARD_ENVIRONMENT['ramBytes'] else 'unmet',
        'os': 'unknown' if not os_name else 'met' if re.search(r'windows (10|11)|linux', os_name) else 'unmet',
        'storage': 'unknown' if not storage else 'met' if 'ssd' in storage else 'unmet',
        'browser': 'unknown' if not browser else 'met' if 'chrom' in browser else 'unmet',
    }


def environment_differences(profile, reference):
    """Fields in which two saved profiles differ, as {field: (profile, reference)}."""
    diffs = {}
    for key in ('fixtureDigest', 'os', 'browser', 'buildDigest', 'cacheMode', 'repeatCount', 'seed'):
        if profile.get(key) != reference.get(key):
            diffs[key] = (profile.get(key), reference.get(key))
    a, b = profile.get('hardware') or {}, reference.get('hardware') or {}
    for key in sorted(set(a) | set(b)):
        if a.get(key) != b.get(key):
            diffs['hardware.' + key] = (a.get(key), b.get(key))
    return diffs


def save_benchmark_profile(path, profile):
    """Validate and persist one BenchmarkProfile as JSON."""
    doc = load_performance_scale_candidate({'version': '0.24-candidate', 'profiles': [profile]})
    Path(path).write_text(json.dumps(doc['profiles'][0], ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')


def load_benchmark_profile(path):
    """Read back a saved BenchmarkProfile, re-validating it."""
    profile = read_object(Path(path))
    return load_performance_scale_candidate({'version': '0.24-candidate', 'profiles': [profile]})['profiles'][0]


def compare_environment(profile, reference):
    """Result record that states environment differences and per-item standard-environment status."""
    diffs = environment_differences(profile, reference)
    return {'profileId': profile.get('id'), 'referenceId': reference.get('id'),
            'comparable': not diffs, 'differences': {k: list(v) for k, v in diffs.items()},
            'standardEnvironment': standard_environment_check(profile)}


INITIAL_INDEX_OPERATION = 'initial_indexing'


def operation_goal_state(operation_id):
    """P0 p95 goal for an operation; initial indexing is measured separately with no fixed goal (unknown)."""
    if operation_id == INITIAL_INDEX_OPERATION:
        return {'operationId': operation_id, 'goalMs': None, 'state': 'unknown'}
    goals = {'initial_display': P0_TARGETS['initial_interactive_p95_ms'],
             'select_counterpart': P0_TARGETS['cached_select_to_counterpart_p95_ms'],
             'open_10k_file': P0_TARGETS['uncached_10k_line_open_p95_ms']}
    if operation_id not in goals:
        return {'operationId': operation_id, 'goalMs': None, 'state': 'unknown'}
    return {'operationId': operation_id, 'goalMs': goals[operation_id], 'state': 'defined'}


SOC_FIXTURE_STAGES = {"sync_fifo": "MVP", "async_fifo": "M3", "axi_write_arbiter": "M3",
                      "l2_mshr": "M5", "noc_credit": "M5"}
SOC_INSTANCE_FIXTURES = {"u_host": None, "u_dma": None, "u_arb": "axi_write_arbiter", "u_noc": "noc_credit",
                         "u_l2": "l2_mshr", "u_cdc_req": "async_fifo", "u_cdc_resp": "async_fifo"}
SOC_SHAPES = {"u_arb": {"requesters": 2}, "u_noc": {"inputs": 2, "vcs": 2}, "u_l2": {"mshr": 4, "banks": 2}}


def check_soc_evaluation_fixture(obj, root=None):
    """Return diagnostics for a docs/99 8.1 candidate; an empty list means no violation was found."""
    from jsonschema import Draft202012Validator
    schema = read_object(RESOURCE_ROOT / "contracts" / "schemas" / "soc-evaluation-fixture-candidate.schema.json")
    errors = [f"{'/'.join(map(str, e.absolute_path))}: {e.message}" for e in Draft202012Validator(schema).iter_errors(obj)]
    if errors:
        return errors
    fixtures = {}
    for f in obj["fixtures"]:
        if f["id"] in fixtures:
            errors.append(f"duplicate fixture {f['id']}")
        fixtures[f["id"]] = f
        if f["stage"] != SOC_FIXTURE_STAGES[f["id"]]:
            errors.append(f"fixture {f['id']} stage must be {SOC_FIXTURE_STAGES[f['id']]}")
        if f["path"] != "examples/" + f["id"]:
            errors.append(f"fixture {f['id']} path mismatch")
        elif root is not None and not (Path(root) / f["path"]).is_dir():
            errors.append(f"fixture {f['id']} path not found")
    for missing in sorted(set(SOC_FIXTURE_STAGES) - set(fixtures)):
        errors.append(f"missing fixture {missing}")
    names = set()
    for inst in obj["instances"]:
        name = inst["name"]
        if name in names:
            errors.append(f"duplicate instance {name}")
        names.add(name)
        if inst["fixtureRef"] != SOC_INSTANCE_FIXTURES[name]:
            errors.append(f"instance {name} fixtureRef must be {SOC_INSTANCE_FIXTURES[name]}")
        elif inst["fixtureRef"] and inst["fixtureRef"] not in fixtures:
            errors.append(f"instance {name} references undeclared fixture {inst['fixtureRef']}")
        for key, want in SOC_SHAPES.get(name, {}).items():
            got = inst.get("shape", {}).get(key)
            if got is None:
                errors.append(f"instance {name} shape {key} is not stated (must be {want})")
            elif got != want:
                errors.append(f"instance {name} shape {key} must be {want}")
    for missing in sorted(set(SOC_INSTANCE_FIXTURES) - names):
        errors.append(f"missing instance {missing}")
    bridges = {b["id"]: b for b in obj["bridges"]}
    from sael.verification.soc_evaluation_fixture import BRIDGE_BOUNDARIES
    for bid, ends in BRIDGE_BOUNDARIES.items():
        bridge = bridges.get(bid)
        if bridge is None or (bridge["from"], bridge["to"]) != ends:
            errors.append(f"required bridge {bid} must describe {ends[0]}->{ends[1]}")
    if len(bridges) != len(obj["bridges"]):
        errors.append("duplicate bridge id")
    for b in obj["bridges"]:
        if b["from"] not in names or b["to"] not in names:
            errors.append(f"bridge {b['id']} endpoint is not an instance")
    connections = set()
    for c in obj["connections"]:
        ends = (c["from"], c["to"])
        via = c.get("viaBridge")
        if ends[0] == ends[1]:
            errors.append(f"connection {ends} cannot connect an instance to itself")
        if ends in connections:
            errors.append(f"duplicate connection {ends}")
        connections.add(ends)
        if any(e not in names for e in ends):
            errors.append(f"connection {ends} endpoint is not an instance")
        elif "u_arb" in ends and any(e in ("u_noc", "u_l2") for e in ends) and not via:
            errors.append(f"direct connection {ends[0]}->{ends[1]} requires an explicit bridge")
        if via is not None and (via not in bridges or (bridges[via]["from"], bridges[via]["to"]) != ends):
            errors.append(f"connection {ends} bridge {via} does not match endpoints")
    for bridge in obj["bridges"]:
        if bridge["from"] == bridge["to"]:
            errors.append(f"bridge {bridge['id']} cannot connect an instance to itself")
        if not any(c.get("viaBridge") == bridge["id"] for c in obj["connections"]):
            errors.append(f"bridge {bridge['id']} has no connection")
    for key, conv in obj["conventions"].items():
        ref = conv.get("sourceFixtureRef")
        if ref is not None and (ref not in fixtures or fixtures[ref]["acceptance"] != "accepted"):
            errors.append(f"convention {key} source {ref} is not an accepted fixture")
    return errors


STAGE_NAMES = {
    "M0": "操作プロトタイプ", "M1": "実データCore", "M2": "ブラウザMVP",
    "M3": "複雑IP/解析/実証跡", "M4": "AI/外部連携", "M5": "大規模SoC/追加EDA",
}
# docs/11: 33/35 (combination, exploration) -> DEV-019, 34/36 (operation, gap review) -> DEV-020.
M2_SPEC_TO_DEV_TASK = {"33": "DEV-019", "34": "DEV-020", "35": "DEV-019", "36": "DEV-020"}


def check_release_scope(scope):
    """Return (status, diagnostics) for a ReleaseScope candidate.

    status is "invalid", "unknown" (stage policy not reviewed) or "defined".
    "defined" only means the shape is valid; it never means release-ready.
    """
    from jsonschema import Draft202012Validator
    schema = read_object(RESOURCE_ROOT / "contracts/schemas/product-integration-candidate.schema.json")
    diagnostics = [{"code": "SCHEMA", "path": "/".join(map(str, e.absolute_path)), "message": e.message}
                   for e in Draft202012Validator(schema).iter_errors(scope)]
    if diagnostics:
        return "invalid", diagnostics
    for key in ("requirementIds", "acceptanceIds", "devTaskIds"):
        for item in sorted(set(scope[key]) & set(scope["excludedIds"])):
            diagnostics.append({"code": "INCLUDED_AND_EXCLUDED", "path": key, "message": item})
    if scope["stage"] == "M2" and not {"DEV-019", "DEV-020"} <= set(scope["devTaskIds"]):
        diagnostics.append({"code": "M2_DEV_TASK_MISSING", "path": "devTaskIds", "message": "DEV-019/DEV-020"})
    if diagnostics:
        return "invalid", diagnostics
    if scope["stage"] != "M2":
        return "unknown", [{"code": "STAGE_POLICY_NOT_REVIEWED", "path": "stage", "message": scope["stage"]}]
    return "defined", []


def is_mvp_must(item):
    """P0 detail priority is not MVP MUST; only an explicit reviewed flag counts."""
    return isinstance(item, dict) and item.get("mvpMust") is True
