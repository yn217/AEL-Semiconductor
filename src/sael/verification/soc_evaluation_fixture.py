"""SoC evaluation fixture contract (docs/99 §8.2, §8.6 SOCFX-D01). CANDIDATE: no schema/OpenAPI type is added.

Nothing is inferred: unlisted statuses/kinds come back as `unknown`, an oracle without source anchors is never
`ready`, and nothing here reads RTL, so expectations cannot be derived from implementation values.
"""

from sael.project.resources import RESOURCE_ROOT
from pathlib import Path
import copy
import hashlib

LAYOUT = ("specs", "rtl", "verif/sva", "verif/uvm", "verif/patterns", ".sael", "oracles", "mutations", "evidence", "diagram")
MANIFEST_FIELDS = ("fixtureId", "version", "stage", "profileRefs", "artifactDigests", "oracleRefs", "mutationRefs", "executionStatus")
ORACLE_FIELDS = ("id", "targetRefs", "initialState", "stimuli", "expectedObservations", "allowedOutcomes", "sourceAnchors", "reviewRefs")
EXECUTION_STATUS = ("not_implemented", "not_run", "DEMO")
ORACLE_KINDS = ("functional", "trace_span")

# Logical boundaries from docs/99 and the bridge-contract draft. These are not
# RTL wires or approved protocol conversions.
BRIDGE_BOUNDARIES = {
    'br_arb_noc': ('u_arb', 'u_noc'),
    'br_noc_cdc_req': ('u_noc', 'u_cdc_req'),
    'br_noc_l2': ('u_noc', 'u_l2'),
    'br_l2_cdc_resp': ('u_l2', 'u_cdc_resp'),
}


def propose_topology(stage="M5", accepted_fixtures=()):
    """Build the docs/99 topology proposal without asserting implementation or acceptance."""
    from model_loader import SOC_FIXTURE_STAGES, SOC_INSTANCE_FIXTURES, SOC_SHAPES
    if stage in ("MVP", "M3"):
        return dict(status="not_required", candidate=None)
    if stage != "M5":
        return dict(status="unknown", candidate=None)
    accepted = set(accepted_fixtures)
    unknown = accepted - set(SOC_FIXTURE_STAGES)
    if unknown:
        raise ValueError("unknown fixtures: " + ",".join(sorted(unknown)))
    roles = {"u_host": "host traffic", "u_dma": "traffic source", "u_arb": "AW/W/B arbiter",
             "u_noc": "NoC", "u_l2": "L2 MSHR", "u_cdc_req": "request CDC",
             "u_cdc_resp": "response CDC"}
    candidate = dict(schemaVersion="0.1-candidate", kind="SocEvaluationFixtureCandidate",
                     top="sael_eval_soc",
                     fixtures=[dict(id=k, stage=v, path="examples/" + k,
                                    acceptance="accepted" if k in accepted else "not_reviewed")
                               for k, v in SOC_FIXTURE_STAGES.items()],
                     instances=[dict(name=k, role=roles[k], fixtureRef=v,
                                     **({"shape": dict(SOC_SHAPES[k])} if k in SOC_SHAPES else {}))
                                for k, v in SOC_INSTANCE_FIXTURES.items()],
                     connections=[{"from": src, "to": dst, "viaBridge": bid}
                                  for bid, (src, dst) in BRIDGE_BOUNDARIES.items()],
                     bridges=[{"id": bid, "from": src, "to": dst, "status": "unresolved"}
                              for bid, (src, dst) in BRIDGE_BOUNDARIES.items()],
                     conventions={k: {"value": "unknown"} for k in
                                  ("signalWidth", "idTranslation", "clockReset", "creditUnit", "addressRange")},
                     executionStatus="not_implemented")
    return dict(status="proposal", candidate=candidate,
                pendingAcceptance=sorted(set(SOC_FIXTURE_STAGES) - accepted))


def _f(code, **extra):
    return dict(code=code, **extra)


def _nonempty_list(value):
    return isinstance(value, list) and len(value) > 0


def inventory(root):
    """SOCFX-D01: which of the proposed directories exist. Missing ones are reported, never created."""
    root = Path(root)
    missing = [d for d in LAYOUT if not (root / d).is_dir()]
    return dict(missing=missing, status="complete" if not missing else "incomplete")


def execution_status(value):
    """Only the three statuses docs/99 names are known; anything else (incl. a pass) is `unknown`."""
    return value if value in EXECUTION_STATUS else "unknown"


def check_manifest(manifest, oracles=None):
    """`oracles` = {"functional": [...], "trace_span": [...]}; oracleRefs must resolve and kinds must not overlap."""
    findings = []
    if not isinstance(manifest, dict):
        return [_f("BAD_MANIFEST")]
    for key in MANIFEST_FIELDS:
        if key not in manifest:
            findings.append(_f("MISSING_FIELD", field=key))
    for key in ("fixtureId", "version", "stage"):
        if key in manifest and not (isinstance(manifest[key], str) and manifest[key]):
            findings.append(_f("BAD_FIELD", field=key))
    for key in ("profileRefs", "oracleRefs", "mutationRefs"):
        if key in manifest and not isinstance(manifest[key], list):
            findings.append(_f("BAD_FIELD", field=key))
    if manifest.get("profileRefs") == []:
        findings.append(_f("EMPTY_PROFILE_REFS"))
    if "artifactDigests" in manifest and not isinstance(manifest["artifactDigests"], dict):
        findings.append(_f("BAD_FIELD", field="artifactDigests"))
    if "executionStatus" in manifest and execution_status(manifest["executionStatus"]) == "unknown":
        findings.append(_f("UNKNOWN_EXECUTION_STATUS", value=manifest["executionStatus"]))
    if oracles is not None:
        ids = {}
        objects = {}
        for kind, items in oracles.items():
            if kind not in ORACLE_KINDS:
                findings.append(_f("UNKNOWN_ORACLE_KIND", kind=kind))
                continue
            for o in items:
                ids.setdefault(o.get("id"), []).append(kind)
                objects[o.get("id")] = o
        for oid, kinds in ids.items():
            if len(kinds) > 1:
                findings.append(_f("ORACLE_KIND_MIXED", oracleId=oid))
            if len(set(kinds)) < len(kinds):
                findings.append(_f("DUPLICATE_ORACLE_ID", oracleId=oid))
        refs = manifest.get("oracleRefs")
        seen_refs = set()
        for entry in refs if isinstance(refs, list) else []:
            ref = entry.get("id") if isinstance(entry, dict) else entry
            if not isinstance(ref, str):
                findings.append(_f("BAD_ORACLE_REF"))
                continue
            if ref in seen_refs:
                findings.append(_f("DUPLICATE_ORACLE_REF", oracleId=ref))
            seen_refs.add(ref)
            if ref not in ids:
                findings.append(_f("UNRESOLVED_ORACLE_REF", ref=ref))
            elif isinstance(entry, dict):
                if "kind" in entry and entry["kind"] not in ids[ref]:
                    findings.append(_f("ORACLE_REF_KIND_MISMATCH", oracleId=ref))
                if "targetRefs" in entry and entry["targetRefs"] != objects[ref].get("targetRefs"):
                    findings.append(_f("ORACLE_REF_TARGET_MISMATCH", oracleId=ref))
    return findings


def check_oracle(oracle):
    """Structural findings plus a readiness: `ready` needs anchors and a review; else `unreviewed`/`unknown`."""
    if not isinstance(oracle, dict):
        return dict(findings=[_f("BAD_ORACLE")], readiness="unknown")
    findings = [_f("MISSING_FIELD", field=k) for k in ORACLE_FIELDS if k not in oracle]
    if "id" in oracle and not (isinstance(oracle["id"], str) and oracle["id"]):
        findings.append(_f("BAD_FIELD", field="id"))
    for k in ("targetRefs", "stimuli", "expectedObservations", "allowedOutcomes", "sourceAnchors"):
        if k in oracle and not _nonempty_list(oracle[k]):
            findings.append(_f("EMPTY_FIELD", field=k))
    if "initialState" in oracle and not isinstance(oracle["initialState"], dict):
        findings.append(_f("BAD_FIELD", field="initialState"))
    for k in ("targetRefs", "expectedObservations", "allowedOutcomes"):
        if isinstance(oracle.get(k), list) and any(not isinstance(v, str) or not v for v in oracle[k]):
            findings.append(_f("BAD_FIELD", field=k))
    if isinstance(oracle.get("stimuli"), list):
        for stimulus in oracle["stimuli"]:
            if (not isinstance(stimulus, dict) or not isinstance(stimulus.get("op"), str)
                    or type(stimulus.get("repeat", 1)) is not int or stimulus.get("repeat", 1) < 1):
                findings.append(_f("BAD_STIMULUS"))
    if "reviewRefs" in oracle and not isinstance(oracle["reviewRefs"], list):
        findings.append(_f("BAD_FIELD", field="reviewRefs"))
    if isinstance(oracle.get("sourceAnchors"), list):
        for anchor in oracle["sourceAnchors"]:
            if not isinstance(anchor, dict) or not all(isinstance(anchor.get(k), str) and anchor[k].strip() for k in ("file", "anchor")):
                findings.append(_f("BAD_SOURCE_ANCHOR"))
    if isinstance(oracle.get("reviewRefs"), list) and any(not isinstance(ref, str) or not ref.strip() for ref in oracle["reviewRefs"]):
        findings.append(_f("BAD_FIELD", field="reviewRefs"))
    if findings:
        return dict(findings=findings, readiness="unknown")
    return dict(findings=[], readiness="ready" if oracle["reviewRefs"] else "unreviewed")


def check_compatible(a, b):
    """SYS-99-02: manifests with different profileRefs are rejected, not merged."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return dict(status="unknown", code="NO_CONTEXT")
    pa, pb = a.get("profileRefs"), b.get("profileRefs")
    if any(not isinstance(p, list) or not p or any(not isinstance(v, str) or not v.strip() for v in p)
           or "unspecified" in p for p in (pa, pb)):
        return dict(status="unknown", code="NO_PROFILE")
    if set(pa) != set(pb):
        return dict(status="rejected", code="PROFILE_MISMATCH")
    if any(not isinstance(x.get("snapshotId"), str) or not x["snapshotId"].strip()
           or x["snapshotId"] == "unspecified" for x in (a, b)):
        return dict(status="unknown", code="NO_SNAPSHOT")
    if a["snapshotId"] != b["snapshotId"]:
        return dict(status="rejected", code="SNAPSHOT_MISMATCH")
    return dict(status="compatible")


def audit_fixture(root, repository_root):
    """Verify pinned artifacts and references without modifying the fixture."""
    root, repo = Path(root).resolve(), Path(repository_root).resolve()
    manifest = _read_json(root, "manifest.json")
    if not isinstance(manifest, dict):
        return {"status": "unknown", "findings": [_f("MANIFEST_UNREADABLE")]}
    findings = []
    pinned = manifest.get("artifactDigests")
    if not isinstance(pinned, dict):
        return {"status": "invalid", "findings": [_f("BAD_ARTIFACT_DIGESTS")]}
    layout = inventory(root)
    findings.extend(_f("LAYOUT_MISSING", directory=d) for d in layout["missing"])
    prefix = "examples/soc_eval/"
    # A copied fixture must be checked against its own files, not the repository's
    # original fixture at the same logical path.
    for path in sorted(root.rglob("*")):
        if path.is_file() and path != root / "manifest.json":
            ref = prefix + path.relative_to(root).as_posix()
            if ref not in pinned:
                findings.append(_f("ARTIFACT_UNLISTED", ref=ref))
    for ref, expected in pinned.items():
        if not isinstance(ref, str) or not ref or Path(ref).is_absolute() or "\\" in ref or ".." in Path(ref).parts:
            findings.append(_f("ARTIFACT_OUTSIDE_REPOSITORY", ref=ref))
            continue
        base = root if ref.startswith(prefix) else repo
        relative = ref[len(prefix):] if ref.startswith(prefix) else ref
        path = (base / relative).resolve()
        if base not in path.parents:
            findings.append(_f("ARTIFACT_OUTSIDE_REPOSITORY", ref=ref))
            continue
        try:
            # Fixture digests use LF-normalised UTF-8 text, including on Windows.
            actual = digest(path.read_bytes().replace(b"\r\n", b"\n"))
        except OSError:
            findings.append(_f("ARTIFACT_MISSING", ref=ref))
            continue
        if actual != expected:
            findings.append(_f("ARTIFACT_DIGEST_MISMATCH", ref=ref, expected=expected, actual=actual))
    try:
        oracles = load_oracles(root / "oracles")
        findings.extend(check_manifest(manifest, oracles))
        for ref in manifest.get("oracleRefs", []):
            if not isinstance(ref, dict):
                continue
            for artifact, expected in ref.get("specDigests", {}).items():
                if manifest.get("artifactDigests", {}).get(artifact) != expected:
                    findings.append(_f("ORACLE_SOURCE_DIGEST_MISMATCH", oracleId=ref.get("id"), ref=artifact))
        for kind, items in oracles.items():
            for oracle in items:
                findings.extend(dict(f, oracleId=oracle.get("id")) for f in check_oracle(oracle)["findings"])
                for anchor in oracle.get("sourceAnchors", []):
                    if not isinstance(anchor, dict) or not isinstance(anchor.get("file"), str):
                        continue
                    source = anchor["file"]
                    if not source.endswith(".md") or source not in manifest.get("artifactDigests", {}):
                        findings.append(_f("ORACLE_SOURCE_NOT_PINNED_SPEC", oracleId=oracle.get("id"), ref=source))
        mutations, patches = load_mutations(root)
        artifacts = load_artifacts(root)
        baseline = freeze_baseline(artifacts)
        for mutation in mutations:
            try:
                apply_mutation(artifacts, baseline, mutation, patches)
            except (ValueError, KeyError) as exc:
                findings.append(_f("INVALID_MUTATION", mutationId=mutation.get("id"), reason=str(exc)))
        missing = category_coverage(mutations)["missing"]
        if missing:
            findings.append(_f("MISSING_MUTATION_CATEGORIES", categories=missing))
        declared = {m["id"] for m in manifest.get("mutationRefs", [])}
        actual = {m["id"] for m in mutations}
        if declared != actual:
            findings.append(_f("MUTATION_REF_MISMATCH", missing=sorted(declared - actual),
                               undeclared=sorted(actual - declared)))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        findings.append(_f("FIXTURE_UNREADABLE", reason=type(exc).__name__))
    return {"status": "invalid" if findings else "verified_inventory", "findings": findings,
            "layout": layout, "executionStatus": manifest.get("executionStatus"),
            "profileStatus": "unknown" if "unspecified" in manifest.get("profileRefs", []) else "declared"}


class AbstractQueue:
    """FIFO reference with explicit capacity; overflow/underflow are reported, never silently dropped."""

    def __init__(self, depth):
        if type(depth) is not int or depth < 1:
            raise ValueError("depth must be a positive int")
        self.depth, self.items = depth, []

    def push(self, item):
        if len(self.items) >= self.depth:
            return "overflow"
        self.items.append(item)
        return "ok"

    def pop(self):
        return ("ok", self.items.pop(0)) if self.items else ("underflow", None)


class TransactionTable:
    """Per-ID in-order tracking: a response with no outstanding request, or out of order for its ID, is flagged."""

    def __init__(self):
        self.pending = {}

    def request(self, tid, tag):
        self.pending.setdefault(tid, []).append(tag)

    def respond(self, tid, tag):
        q = self.pending.get(tid)
        if not q:
            return "unexpected_response"
        if q[0] != tag:
            return "order_violation"
        q.pop(0)
        return "ok"

    def outstanding(self):
        return sum(len(q) for q in self.pending.values())


class CreditLedger:
    def __init__(self, total):
        if type(total) is not int or total < 0:
            raise ValueError("total must be a non-negative int")
        self.total, self.used = total, 0

    def consume(self, n=1):
        if type(n) is not int or n < 1:
            raise ValueError("credit count must be a positive int")
        if self.used + n > self.total:
            return "no_credit"
        self.used += n
        return "ok"

    def release(self, n=1):
        if type(n) is not int or n < 1:
            raise ValueError("credit count must be a positive int")
        if n > self.used:
            return "over_release"
        self.used -= n
        return "ok"

    def leaked(self):
        return self.used


class MshrWaiterTable:
    """Miss-status table: waiters merge on a line already tracked; a full table refuses a new line."""

    def __init__(self, entries, max_waiters=None):
        if type(entries) is not int or entries < 1:
            raise ValueError("entries must be a positive int")
        if max_waiters is not None and (type(max_waiters) is not int or max_waiters < 1):
            raise ValueError("max_waiters must be a positive int or None")
        self.entries, self.max_waiters, self.table = entries, max_waiters, {}

    def miss(self, line, waiter):
        if line in self.table:
            if self.max_waiters is not None and len(self.table[line]) >= self.max_waiters:
                return "stall"
            self.table[line].append(waiter)
            return "merged"
        if len(self.table) >= self.entries:
            return "full"
        self.table[line] = [waiter]
        return "allocated"

    def fill(self, line):
        return self.table.pop(line, None)


# Fault injection contract (docs/99 section 8.3): pure in-memory; artifacts are {artifactRef: text},
# patches {"find","replace"} must match exactly once; insufficient evidence yields "unknown".
MUTATION_FIELDS = ("id", "baseDigest", "targetArtifactRef", "patchRef",
                   "expectedFindingRefs", "negativeControlRef")
CATEGORIES = ("width_mismatch", "reset_order", "credit_leak",
              "same_id_ordering", "spec_expectation_missing", "stale_evidence")
STATIC = "static_spec"
RUNTIME = "runtime_fail"
FINDING_KINDS = (STATIC, RUNTIME)


def digest(text):
    data = text.encode("utf8") if isinstance(text, str) else bytes(text)
    return "sha256:" + hashlib.sha256(data).hexdigest()


def freeze_baseline(artifacts):
    per = {ref: digest(text) for ref, text in sorted(artifacts.items())}
    combined = digest("\n".join(f"{r}={d}" for r, d in per.items()))
    return {"artifactDigests": per, "baselineDigest": combined}


def validate_mutation(mutation, baseline):
    """Return a list of error codes; empty means valid."""
    if not isinstance(mutation, dict):
        return ["not_object"]
    errors = [f"missing:{f}" for f in MUTATION_FIELDS if mutation.get(f) in (None, "", [])]
    if errors:
        return errors
    for f in ("id", "baseDigest", "targetArtifactRef", "patchRef", "negativeControlRef"):
        if not isinstance(mutation[f], str):
            errors.append(f"not_single_value:{f}")
    refs = mutation["expectedFindingRefs"]
    if not isinstance(refs, list) or not all(isinstance(r, str) and r for r in refs):
        errors.append("bad:expectedFindingRefs")
    if "category" in mutation and mutation["category"] not in CATEGORIES:
        errors.append("unknown_category")
    if errors:
        return errors
    known = baseline["artifactDigests"].get(mutation["targetArtifactRef"])
    if known is None:
        errors.append("target_not_in_baseline")
    elif mutation["baseDigest"] != known:
        errors.append("base_digest_mismatch")
    return errors


def apply_mutation(artifacts, baseline, mutation, patches):
    """Apply exactly one mutation to a copy; the input artifacts are untouched."""
    if isinstance(mutation, (list, tuple)):
        raise ValueError("multiple_mutations_not_allowed")
    errors = validate_mutation(mutation, baseline)
    if errors:
        raise ValueError(",".join(errors))
    target = mutation["targetArtifactRef"]
    if digest(artifacts.get(target, "")) != mutation["baseDigest"]:
        raise ValueError("artifact_differs_from_baseline")
    if freeze_baseline(artifacts) != baseline:
        raise ValueError("baseline_artifacts_changed")
    patch = patches.get(mutation["patchRef"])
    if (not isinstance(patch, dict) or not isinstance(patch.get("find"), str)
            or not patch["find"] or not isinstance(patch.get("replace"), str)):
        raise ValueError("patch_missing")
    if patch["find"] == patch["replace"]:
        raise ValueError("patch_has_no_effect")
    text = artifacts[target]
    if text.count(patch["find"]) != 1:
        raise ValueError("patch_not_unique_match")
    mutated = copy.copy(artifacts)
    mutated[target] = text.replace(patch["find"], patch.get("replace", ""), 1)
    return mutated


def _refs(findings, kind=None):
    return {f["ref"] for f in findings if kind is None or f.get("kind") == kind}


def _brief(f):
    return {"ref": f["ref"], "kind": f["kind"], "location": f.get("location")}


def evaluate_detection(mutation, mutated_findings, control_findings):
    """Compare findings of the mutated run with the negative control run.

    None means the run was not executed: "unknown", never detected or clean.
    Static specification findings and runtime FAILs are kept separate.
    """
    mid = mutation["id"]
    if mutated_findings is None or control_findings is None:
        return {"mutationId": mid, "status": "unknown", "reason": "not_run",
                "missingExpected": list(mutation["expectedFindingRefs"])}
    for f in list(mutated_findings) + list(control_findings):
        if (not isinstance(f, dict) or f.get("kind") not in FINDING_KINDS
                or not isinstance(f.get("ref"), str) or not f["ref"]):
            return {"mutationId": mid, "status": "unknown", "reason": "finding_kind_undefined",
                    "missingExpected": list(mutation["expectedFindingRefs"])}
    expected = mutation["expectedFindingRefs"]
    found = _refs(mutated_findings)
    missing = [r for r in expected if r not in found]
    return {
        "mutationId": mid,
        "status": "missed" if missing else "detected",
        "detections": [_brief(f) for f in mutated_findings if f["ref"] in expected],
        "staticFindings": sorted(_refs(mutated_findings, STATIC)),
        "runtimeFailures": sorted(_refs(mutated_findings, RUNTIME)),
        "missingExpected": missing,
        "falsePositives": [_brief(f) for f in control_findings],
        "negativeControlClean": not control_findings,
        "qualified": not missing and not control_findings,
    }


def category_coverage(mutations):
    present = {m.get("category") for m in mutations}
    return {"covered": [c for c in CATEGORIES if c in present],
            "missing": [c for c in CATEGORIES if c not in present]}


# --- oracle execution (functional oracles) and trace-span classification (docs/99 8.2) ---
import json  # noqa: E402
import re  # noqa: E402


def _expand(stimuli):
    for s in stimuli:
        for _ in range(int(s.get("repeat", 1))):
            yield s


def _build_model(state):
    m = state.get("model")
    fields = {"queue": {"model", "depth"}, "transaction_table": {"model"},
              "credit_ledger": {"model", "vcs"}, "mshr": {"model", "entries", "maxWaiters"}}
    if isinstance(m, str) and m in fields and set(state) - fields[m]:
        raise ValueError("unsupported initial state fields")
    if m == "queue":
        return AbstractQueue(state["depth"])
    if m == "transaction_table":
        return TransactionTable()
    if m == "credit_ledger":
        return {vc: CreditLedger(n) for vc, n in state["vcs"].items()}
    if m == "mshr":
        return MshrWaiterTable(state["entries"], state.get("maxWaiters"))
    return None


def _step(kind, model, s):
    op = s.get("op")
    if kind == "queue" and op == "push":
        return model.push(s["item"])
    if kind == "queue" and op == "pop":
        st, item = model.pop()
        return "ok:%s" % item if st == "ok" else st
    if kind == "transaction_table" and op == "request":
        model.request(s["id"], s["tag"])
        return "ok"
    if kind == "transaction_table" and op == "respond":
        return model.respond(s["id"], s["tag"])
    if kind == "credit_ledger" and op in ("consume", "release") and s.get("vc") in model:
        return getattr(model[s["vc"]], op)(s.get("n", 1))
    if kind == "mshr" and op == "miss":
        return model.miss(s["line"], s["waiter"])
    if kind == "mshr" and op == "fill":
        w = model.fill(s["line"])
        return "unknown_line" if w is None else "filled:" + ",".join(w)
    return None


def run_oracle(oracle, kind="functional"):
    """Replay `stimuli` on the oracle's model and compare with `expectedObservations`.

    Statuses: match / mismatch / unknown (not executable, malformed, or an outcome outside `allowedOutcomes`).
    A trace_span oracle is never run here; it is classified against the bridge text instead.
    """
    oid = oracle.get("id") if isinstance(oracle, dict) else None
    base = dict(oracleId=oid, observations=[], reproduce=None)
    if kind != "functional" or check_oracle(oracle)["findings"]:
        return dict(base, status="unknown", reason="not_functional_or_malformed")
    state = oracle["initialState"]
    try:
        model = _build_model(state)
    except (KeyError, TypeError, ValueError, AttributeError):
        return dict(base, status="unknown", reason="invalid_initial_state")
    if model is None:
        return dict(base, status="unknown", reason="unknown_model")
    obs = []
    for s in _expand(oracle["stimuli"]):
        try:
            r = _step(state["model"], model, s)
        except (KeyError, TypeError, ValueError):
            r = None
        if r is None:
            return dict(base, observations=obs, status="unknown", reason="unknown_stimulus")
        obs.append(r)
    expected = list(oracle["expectedObservations"])
    allowed = set(oracle["allowedOutcomes"])
    repro = dict(initialState=copy.deepcopy(state), stimuli=copy.deepcopy(oracle["stimuli"]))
    if any(o not in allowed and not o.split(":")[0] in allowed for o in obs + expected):
        return dict(base, observations=obs, reproduce=repro, status="unknown", reason="outcome_not_allowed")
    return dict(base, observations=obs, reproduce=repro,
                status="match" if obs == expected else "mismatch")


def load_oracles(oracle_dir):
    """{kind: [oracle,...]} from oracles/*.json; each file holds {"kind": ..., "oracle": {...}}."""
    out = {}
    for p in sorted(Path(oracle_dir).glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out.setdefault(d["kind"], []).append(d["oracle"])
    return out


def bridge_statuses(text):
    """{BR-ID: status cell} from the bridge-contract table; nothing is guessed for rows that do not parse."""
    out = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and re.fullmatch(r"BR-[A-Z0-9-]+", cells[0]):
            out[cells[0]] = 'DUPLICATE' if cells[0] in out else cells[2]
    return out


def judge_span(span_id, statuses):
    """ASSUME stays `assumed` (not confirmed); OPEN/contradiction/absent are `unknown`, never pass or fail."""
    s = statuses.get(span_id)
    if s == "ASSUME":
        return dict(span=span_id, status="assumed")
    if s == "OPEN":
        return dict(span=span_id, status="unknown", reason="open_item")
    if s == 'DUPLICATE':
        return dict(span=span_id, status="unknown", reason="duplicate_id")
    if s and s.startswith("矛盾"):
        return dict(span=span_id, status="unknown", reason="spec_contradiction")
    return dict(span=span_id, status="unknown", reason="not_in_spec")


def run_span_oracle(oracle, bridge_text):
    """Trace-span oracle: expectedObservations[i] is the expected spec status of targetRefs[i]."""
    if check_oracle(oracle)["findings"]:
        return dict(oracleId=oracle.get("id"), status="unknown", reason="malformed")
    st = bridge_statuses(bridge_text)
    got = [st.get(t, "absent") for t in oracle["targetRefs"]]
    return dict(oracleId=oracle["id"], observations=got,
                judgements=[judge_span(t, st) for t in oracle["targetRefs"]],
                status="match" if got == list(oracle["expectedObservations"]) else "mismatch")


def width_judgement(statuses, from_width, to_width):
    """BR-WIDTH open => width equality is never a pass (SOCFX-D03)."""
    if statuses.get("BR-WIDTH") != "FIXED":
        return dict(status="unknown", reason="BR-WIDTH_not_fixed")
    return dict(status="pass" if from_width == to_width else "fail")


def classify_outcome(spec_gaps, run_failures):
    """SOCFX-D06: a spec gap is not a run FAIL; a run FAIL wins only when something actually failed."""
    if run_failures:
        return dict(verdict="FAIL", specGaps=list(spec_gaps), runFailures=list(run_failures))
    return dict(verdict="unknown" if spec_gaps else "no_findings", specGaps=list(spec_gaps), runFailures=[])


def open_items_as_unknown(manifest):
    return [dict(item=i, status="unknown") for i in manifest.get("openItems", [])]


def achievement_summary(items):
    """SOCFX-D07: only an item with a pass status AND an executionRef counts; not_run/not_implemented/DEMO never do."""
    out = dict(achieved=[], excluded=[], unknown=[])
    for it in items:
        s = it.get("status")
        if s in ("pass", "passed") and it.get("executionRef"):
            out["achieved"].append(it["id"])
        elif s in EXECUTION_STATUS:
            out["excluded"].append(dict(id=it.get("id"), status=s))
        else:
            out["unknown"].append(it.get("id"))
    return out


def credit_findings(ledgers, events):
    """Credit-leak / double-return findings, kept apart from ordering findings."""
    found = []
    for e in events:
        if not isinstance(e, dict) or e.get("op") not in ("consume", "release") or e.get("vc") not in ledgers:
            raise ValueError("invalid_credit_event")
        led = ledgers[e["vc"]]
        r = led.consume() if e["op"] == "consume" else led.release()
        if r == "over_release":
            found.append(dict(code="credit_double_return", vc=e["vc"]))
        elif r == "no_credit":
            found.append(dict(code="credit_exhausted_send", vc=e["vc"]))
    found += [dict(code="credit_leak", vc=vc, leaked=l.leaked()) for vc, l in sorted(ledgers.items()) if l.leaked()]
    return found


def ordering_findings(events):
    t, found = TransactionTable(), []
    for e in events:
        if (not isinstance(e, dict) or e.get("op") not in ("request", "respond")
                or not isinstance(e.get("id"), str) or not e["id"]
                or not isinstance(e.get("tag"), str) or not e["tag"]):
            raise ValueError("invalid_order_event")
        if e["op"] == "request":
            t.request(e["id"], e["tag"])
            continue
        r = t.respond(e["id"], e["tag"])
        if r != "ok":
            found.append(dict(code="ordering_violation" if r == "order_violation" else r, id=e["id"]))
    return found


def missing_reset_order(required, domain_refs):
    """required = {resetRef: [resetRef that must precede]}; returns the (reset, predecessor) pairs not declared."""
    have = {d.get("resetRef"): set(d.get("after") or []) for d in domain_refs}
    return [(r, a) for r, afters in sorted(required.items()) for a in afters if a not in have.get(r, set())]


BASELINE_DIR = "mutations/baseline"
BRIDGE_SPEC = "specs/bridge-contract.md"
ORACLE_BRIDGE = "oracles/ORC-BRIDGE-ASSUMPTIONS.json"


def load_artifacts(root):
    """{ref: text} for every artifact a fixture mutation may target; line endings normalised to LF."""
    root = Path(root)
    refs = [BRIDGE_SPEC, ORACLE_BRIDGE] + sorted(
        p.relative_to(root).as_posix() for p in (root / BASELINE_DIR).glob("*.json"))
    return {r: (root / r).read_bytes().decode("utf-8").replace("\r\n", "\n") for r in refs}


def load_mutations(root):
    """(mutations, patches) from mutations/mutations.json; digests are checked by validate_mutation."""
    d = json.loads((Path(root) / "mutations" / "mutations.json").read_text(encoding="utf-8"))
    return d["mutations"], d["patches"]


def _finding(ref, kind, location):
    return dict(ref=ref, kind=kind, location=location)


OPEN_IN_FIXTURE = ("conn.direction_unknown", "conn.reset_domain_unknown",
                   "data.addressSpaceRefs_absent", "data.interruptRoutes_absent",
                   "data.performanceBudgets_absent", "data.transactionRefs_absent",
                   "data.powerRefs_absent")


def baseline_unresolved(artifacts):
    """Report pinned fixture gaps without treating them as injected faults."""
    import soc_consistency as sc
    try:
        contract = json.loads(artifacts[BASELINE_DIR + "/contract.json"])
        evidence = json.loads(artifacts[BASELINE_DIR + "/evidence.json"])
        findings = sc.analyze(contract, dict(snapshotId=evidence.get("snapshotId"),
                                             evidence=evidence.get("evidence")))["findings"]
    except (KeyError, ValueError, TypeError):
        return None
    return [_finding(f["ruleId"], STATIC, ",".join(f["affectedRefs"])) for f in findings
            if f["ruleId"] in OPEN_IN_FIXTURE]


def detect_findings(artifacts):
    """Malformed or absent detector inputs are unassessed, never a clean control."""
    try:
        return _detect_findings(artifacts)
    except (KeyError, ValueError, TypeError, AttributeError, IndexError):
        return None


def _detect_findings(artifacts):
    """Run every detector over one artifact set; each finding is tagged static_spec or runtime_fail.

    Missing/unparsable artifacts yield None (not run), never an empty (clean) result.
    """
    import soc_consistency as sc
    try:
        contract = json.loads(artifacts[BASELINE_DIR + "/contract.json"])
        evidence = json.loads(artifacts[BASELINE_DIR + "/evidence.json"])
        required = json.loads(artifacts[BASELINE_DIR + "/required-reset-order.json"])["required"]
        credit = json.loads(artifacts[BASELINE_DIR + "/credit-events.json"])
        order = json.loads(artifacts[BASELINE_DIR + "/order-events.json"])["events"]
        oracle = json.loads(artifacts[ORACLE_BRIDGE])["oracle"]
        bridge = artifacts[BRIDGE_SPEC]
    except (KeyError, ValueError, TypeError):
        return None
    out = []
    ctx = dict(snapshotId=evidence.get("snapshotId"), evidence=evidence.get("evidence"))
    for f in sc.analyze(contract, ctx)["findings"]:
        if f["ruleId"] in OPEN_IN_FIXTURE:
            continue  # baseline unknowns are reported separately, never promoted to passes
        out.append(_finding(f["ruleId"], STATIC, ",".join(f["affectedRefs"])))
    for r, a in missing_reset_order(required, contract.get("domainRefs", [])):
        out.append(_finding("dom.reset_order_missing", STATIC, "%s after %s" % (r, a)))
    ledgers = {vc: CreditLedger(n) for vc, n in credit["totals"].items()}
    for f in credit_findings(ledgers, credit["events"]):
        out.append(_finding("credit." + f["code"], RUNTIME, "vc%s" % f["vc"]))
    for f in ordering_findings(order):
        out.append(_finding("order." + f["code"], RUNTIME, "id%s" % f["id"]))
    span = run_span_oracle(oracle, bridge)
    if span["status"] == "mismatch":
        for t, got, want in zip(oracle["targetRefs"], span["observations"], oracle["expectedObservations"]):
            if got != want:
                out.append(_finding("spec.expectation_missing", STATIC, "%s: %s != %s" % (t, got, want)))
    elif span["status"] != "match":
        return None
    return out


def run_fixture_mutation(artifacts, baseline, mutation, patches):
    """Apply one mutation alone; compare detection with the unmutated artifacts as negative control."""
    if mutation.get("negativeControlRef") != "baseline":
        raise ValueError("negative_control_unresolved")
    control = detect_findings(artifacts)
    mutated = detect_findings(apply_mutation(artifacts, baseline, mutation, patches))
    return evaluate_detection(mutation, mutated, control)


def run_mutation_suite(root, repository_root):
    """Run isolated fixture checks against one frozen baseline; this does not run RTL."""
    audit = audit_fixture(root, repository_root)
    if audit["status"] != "verified_inventory":
        return {"status": "unknown", "audit": audit, "results": [], "executionKind": "fixture_checks"}
    artifacts = load_artifacts(root)
    baseline = freeze_baseline(artifacts)
    mutations, patches = load_mutations(root)
    ids = [m.get("id") for m in mutations]
    if any(not isinstance(mid, str) or not mid for mid in ids) or len(ids) != len(set(ids)):
        return {"status": "unknown", "reason": "invalid_or_duplicate_mutation_id", "results": [],
                "executionKind": "fixture_checks", "rtlExecution": "not_run"}
    control = detect_findings(artifacts)
    results = []
    for mutation in mutations:
        try:
            if mutation.get("negativeControlRef") != "baseline":
                raise ValueError("negative_control_unresolved")
            changed = apply_mutation(artifacts, baseline, mutation, patches)
            findings = detect_findings(changed)
            result = evaluate_detection(mutation, findings, control)
        except (ValueError, KeyError, TypeError) as exc:
            result = {"mutationId": mutation["id"], "status": "unknown", "reason": type(exc).__name__,
                      "qualified": False}
        results.append(result)
    clean = control is not None and not control
    return {"status": "checked" if clean and all(r.get("qualified") for r in results) else "incomplete",
            "executionKind": "fixture_checks", "rtlExecution": "not_run", "baselineDigest": baseline["baselineDigest"],
            "baselineUnresolved": baseline_unresolved(artifacts),
            "controlFindings": control, "results": results, "sourcesUnchanged": freeze_baseline(artifacts) == baseline}


def store_evidence(evidence_dir, record):
    """Write one run record (oracle id, repro steps, observations, status); a not_run record stays not_run."""
    d = Path(evidence_dir)
    d.mkdir(parents=True, exist_ok=True)
    oid = record.get("oracleId")
    if not isinstance(oid, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", oid):
        raise ValueError("invalid oracle id")
    p = d / ("%s.json" % oid)
    with p.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(record, indent=2, ensure_ascii=False, sort_keys=True) + "\n")
    return p


def run_protected(artifacts, baseline, mutation, patches, runner):
    """Run `runner(mutated)` on a copy; any failure/abort leaves `artifacts` byte-identical to the baseline."""
    before = freeze_baseline(artifacts)
    try:
        mutated = apply_mutation(artifacts, baseline, mutation, patches)
        result = runner(mutated)
        status = "ran"
    except Exception as e:  # noqa: BLE001 - abort must be reported, not raised past the source guard
        result, status = repr(e), "aborted"
    return dict(status=status, result=result, sourcesUnchanged=freeze_baseline(artifacts) == before)


SCENARIO_KINDS = ("requirement-chain", "combination-gap", "same-name-instance", "profile-change",
                  "stale-evidence", "diagram-overlay", "multi-ip-impact", "scale-measurement")
FIXED_96_FIXTURE_ID = "96-fixed"


def _read_json(root, rel):
    try:
        return json.loads((Path(root) / rel).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def scale_record(manifest, contract):
    """SoC scale of this fixture; never merged into the fixed 96-item data (docs/99 8.4)."""
    fixture_id = manifest.get("fixtureId")
    if not fixture_id or fixture_id == FIXED_96_FIXTURE_ID:
        raise ValueError("scale measurement must name a fixture other than the fixed 96-item data")
    bindings = contract.get("ipBindings", [])
    return dict(fixtureId=fixture_id, instanceCount=len(bindings),
                definitionCount=len({b["definitionRef"] for b in bindings if b.get("definitionRef")}),
                performanceStatus="not_run",
                records=len(manifest.get("artifactDigests", {})) + len(manifest.get("oracleRefs", []))
                + len(manifest.get("mutationRefs", [])) + len(bindings))


def scenario_for(root, kind, target_profile=None, version=None):
    """Build the evaluator input for one 8.4 scenario from the recorded fixture files only.

    Returns None when the manifest/contract is unreadable. Stages with no recorded artifact
    (pattern, waveform, cells, diagram) yield no record, so the evaluator answers unknown.
    """
    if kind not in SCENARIO_KINDS:
        raise ValueError("unknown scenario kind")
    manifest = _read_json(root, "manifest.json")
    contract = _read_json(root, BASELINE_DIR + "/contract.json")
    if not isinstance(manifest, dict) or not isinstance(contract, dict):
        return None
    bindings = contract.get("ipBindings", [])
    out = dict(kind=kind, fixtureId=manifest.get("fixtureId"), records=[])
    records = out["records"]
    if kind == "requirement-chain":
        for path, content_hash in sorted(manifest.get("artifactDigests", {}).items()):
            stage = ("specification" if "/specs/" in path and path.endswith(".md") and not path.endswith("README.md")
                     else "rtl" if "/rtl/" in path and path.endswith(".sv") else None)
            if stage:
                records.append(dict(id=path, stage=stage, contentHash=content_hash))
        for o in manifest.get("oracleRefs", []):
            records.append(dict(id=o["id"], stage="oracle", executionStatus=o.get("status"), targetRefs=o.get("targetRefs", [])))
    elif kind == "same-name-instance":
        names = [b["definitionRef"] for b in bindings]
        records.extend(dict(id=b["instanceRef"], stage="rtl", instancePath=b["instanceRef"], ip=b["definitionRef"])
                       for b in bindings if names.count(b["definitionRef"]) > 1)
    elif kind == "profile-change":
        records.extend(dict(id=b["instanceRef"], stage="rtl", profile=b.get("profileRef")) for b in bindings)
        if target_profile:
            out["profile"] = target_profile
    elif kind == "stale-evidence":
        evidence = _read_json(root, BASELINE_DIR + "/evidence.json") or {}
        records.extend(dict(id=e["ref"], stage="waveform", version=e.get("snapshotId"), executionStatus="demo")
                       for e in evidence.get("evidence", []))
        if version:
            out["currentVersion"] = version
    elif kind == "multi-ip-impact":
        records.extend(dict(id=b["instanceRef"], stage="rtl", instancePath=b["instanceRef"], ip=b["definitionRef"]) for b in bindings)
        records.extend(dict(id=c["id"], stage="connection", **{"from": c["from"]["instanceRef"], "to": c["to"]["instanceRef"]})
                       for c in contract.get("connectionRefs", []) if isinstance(c.get("from"), dict)
                       and isinstance(c.get("to"), dict) and c["from"].get("instanceRef") and c["to"].get("instanceRef"))
    elif kind == "scale-measurement":
        measurement = scale_record(manifest, contract)
        out["measurement"] = dict(records=measurement["records"], kind="inventory",
                                  instanceCount=measurement["instanceCount"],
                                  definitionCount=measurement["definitionCount"],
                                  performanceStatus=measurement["performanceStatus"])
        out["fixtureId"] = measurement["fixtureId"]
        records.append(dict(id=measurement["fixtureId"], stage="rtl"))
    return out
