"""SEC-013 candidate: adapter boundary, versioned persistence, SEC-011 commit re-check and hand-off packages.

Nothing here calls an AI or the network. Hand-off packages are neutral dicts; binding them to the
SEC-011/012/018/027 modules is left to those modules' owners."""

from sael.project.resources import RESOURCE_ROOT
import hashlib
import json
import os
import platform
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import ai_structured_output as so

ADAPTER_VERSION = "adapter/1"
VALIDATOR_VERSION = "ai_structured_output/1"
SCHEMA_PATH = RESOURCE_ROOT / "contracts" / "schemas" / "ai-structured-output-candidate.schema.json"


def sha256(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return "sha256-" + hashlib.sha256(data).hexdigest()


def schema_digest(path=SCHEMA_PATH):
    return sha256(Path(path).read_bytes())


# ---- adapter boundary -------------------------------------------------------

@dataclass(frozen=True)
class CapabilityProfile:
    name: str
    api_structured_output: bool = False
    manual_file_output: bool = False
    finish_reason_available: bool = False
    provider_fields: tuple = ()
    strip_code_fence: bool = False
    accept_json_array: bool = False


def normalize_output(profile, text, manifest, finish_reason=None):
    """Convert provider output to JSONL under explicit policy. Returns (bytes|None, log, diagnostics).

    Never adds records, evidence, ids or completion markers. Provider-specific top-level fields named in the
    profile are moved into `metadata.provider`; every other unknown field is left for the validator to reject."""
    log, diags = [], []
    if profile.strip_code_fence:
        text, entry = so.strip_code_fence(text)
        if entry:
            log.append(entry)
    if not profile.finish_reason_available:
        diags.append({"code": "FINISH_REASON_UNAVAILABLE", "profile": profile.name})
    elif finish_reason not in (None, "stop", "end_turn"):
        diags.append({"code": "FINISH_REASON_ABNORMAL", "value": finish_reason})
    stripped = text.lstrip()
    if stripped.startswith("["):
        if not profile.accept_json_array:
            return None, log + [{"code": "ARRAY_NOT_ALLOWED_BY_PROFILE"}], diags
        data, entry = so.convert_json_array(text, manifest)
        log.append(entry)
        if data is None:
            return None, log, diags
        text = data.decode("utf-8")
    if not profile.provider_fields:
        return text.encode("utf-8"), log, diags
    out = []
    moved = 0
    for line in text.split("\n"):
        try:
            obj = so.parse_strict(line) if line.strip() else None
        except so.Reject:
            obj = None
        if obj is not None and obj.get("type") == "obligation":
            extra = {k: obj.pop(k) for k in profile.provider_fields if k in obj}
            if extra:
                md = dict(obj.get("metadata") or {})
                md["provider"] = {**md.get("provider", {}), **extra}
                obj["metadata"] = md
                moved += len(extra)
                line = json.dumps(obj, ensure_ascii=False)
        out.append(line)
    if moved:
        log.append({"code": "PROVIDER_FIELDS_ISOLATED", "count": moved})
    return "\n".join(out).encode("utf-8"), log, diags


def plan_restructure(original_text, manifest, new_attempt_id):
    """Free text is re-structured only in a separate attempt; the original output is kept by digest."""
    if new_attempt_id == manifest["attemptId"]:
        raise ValueError("restructure must use a new attemptId")
    return {"manifest": {**manifest, "attemptId": new_attempt_id},
            "parentAttemptId": manifest["attemptId"],
            "sourceOutputDigest": sha256(original_text),
            "kind": "RESTRUCTURE_ATTEMPT", "autoSend": False}


# ---- versioned persistence --------------------------------------------------

class UnknownVersion(Exception):
    pass


class ArtifactStore:
    def __init__(self, root, schema_path=SCHEMA_PATH):
        self.root = Path(root)
        self.schema_path = schema_path
        for d in ("raw", "results"):
            (self.root / d).mkdir(parents=True, exist_ok=True)

    def stage(self, raw):
        digest = sha256(raw)
        path = self.root / "raw" / (digest + ".jsonl")
        try:
            with open(path, "xb") as f:
                f.write(raw)
        except FileExistsError:
            if path.read_bytes() != raw:
                raise RuntimeError("staging collision for " + digest)
        return digest

    def read_raw(self, digest):
        return (self.root / "raw" / (digest + ".jsonl")).read_bytes()

    def _history(self, event):
        with open(self.root / "history.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.time(), **event}, ensure_ascii=False) + "\n")

    def ingest_and_save(self, raw, manifest, adapter_log=(), policy=so.Policy(), adapter_version=ADAPTER_VERSION):
        digest = self.stage(raw)
        result = so.ingest(raw, manifest, policy)
        reason = ("structural acceptance only; semantic review pending"
                  if result["accepted"] else "no record accepted")
        meta = {"contractVersion": result["contractVersion"], "schemaDigest": schema_digest(self.schema_path),
                "validatorVersion": result["validatorVersion"], "adapterVersion": adapter_version,
                "inputDigest": manifest["inputDigest"], "outputDigest": digest,
                "taskId": manifest["taskId"], "attemptId": manifest["attemptId"],
                "adapterLog": list(adapter_log), "acceptanceReason": reason,
                "leaseGeneration": manifest.get("leaseGeneration"), "status": "CURRENT",
                "supersedes": None}
        rid = self._save({"meta": meta, "result": result})
        return rid, result

    def _save(self, doc):
        base = doc["meta"]["outputDigest"].replace("sha256-", "")[:16]
        n = 1
        while True:
            rid = f"{base}.{n}"
            try:
                with open(self.root / "results" / (rid + ".json"), "x", encoding="utf-8") as f:
                    json.dump(doc, f, ensure_ascii=False, sort_keys=True)
                break
            except FileExistsError:
                n += 1
        self._history({"event": "saved", "resultId": rid, "status": doc["meta"]["status"],
                       "contractVersion": doc["meta"]["contractVersion"]})
        return rid

    def load(self, rid, check_version=True):
        doc = json.loads((self.root / "results" / (rid + ".json")).read_text(encoding="utf-8"))
        if check_version and doc["meta"]["contractVersion"] not in so.SUPPORTED_CONTRACT_VERSIONS:
            raise UnknownVersion(doc["meta"]["contractVersion"])
        return doc

    def result_ids(self):
        return sorted(p.stem for p in (self.root / "results").glob("*.json"))

    def stale_candidates(self, validator_version=VALIDATOR_VERSION, adapter_version=ADAPTER_VERSION):
        """Results whose schema/validator/adapter differ from the current ones. Nothing is modified."""
        cur = schema_digest(self.schema_path)
        out = []
        for rid in self.result_ids():
            m = self.load(rid, check_version=False)["meta"]
            why = [n for n, a, b in (("schemaDigest", m["schemaDigest"], cur),
                                     ("validatorVersion", m["validatorVersion"], validator_version),
                                     ("adapterVersion", m["adapterVersion"], adapter_version)) if a != b]
            if why:
                out.append({"resultId": rid, "reasons": why, "status": "STALE_CANDIDATE"})
        return out

    def migrate(self, rid, to_version, convert):
        """Write a new result produced by `convert(old_doc)`; the original file is left untouched."""
        if to_version not in so.SUPPORTED_CONTRACT_VERSIONS:
            raise UnknownVersion(to_version)
        old = self.load(rid, check_version=False)
        new = convert(json.loads(json.dumps(old)))
        new["meta"] = {**new["meta"], "contractVersion": to_version, "supersedes": rid, "status": "MIGRATED"}
        return self._save(new)


# ---- SEC-011 commit re-check and hand-off ----------------------------------

def commit_transaction(result, manifest, current):
    """Re-check lease/scope at commit time. `current` = {"leaseGeneration", "scopeDigest", "inputDigest"}.

    Any mismatch aborts the whole commit; accepted records stay structural candidates."""
    problems = []
    if manifest.get("leaseGeneration") != current.get("leaseGeneration"):
        problems.append({"code": "LEASE_GENERATION_STALE", "ingest": manifest.get("leaseGeneration"),
                         "current": current.get("leaseGeneration")})
    for k in ("scopeDigest", "inputDigest"):
        if manifest[k] != current.get(k):
            problems.append({"code": k.upper() + "_CHANGED"})
    if problems:
        return {"committed": False, "problems": problems, "obligationIds": []}
    return {"committed": True, "problems": [],
            "obligationIds": [a["obligationId"] for a in result["accepted"]]}


def handoff(result, manifest, commit):
    """Neutral packages for SEC-012 (diagnostics), SEC-027 (residual) and SEC-018 (review candidates)."""
    quarantined = sorted({q["obligationId"] for q in result["quarantined"] if q["obligationId"]})
    committed = set(commit["obligationIds"])
    uncommitted = {a["obligationId"] for a in result["accepted"]} - committed
    residual = sorted(set(result["missing"]) | set(quarantined) | uncommitted)
    return {
        "sec012Diagnostics": [{"source": "validator", "code": q["code"], "layer": q["layer"],
                               "line": q["line"], "pointer": q["pointer"], "obligationId": q["obligationId"]}
                              for q in result["quarantined"]] + list(result["diagnostics"]),
        "sec027Residual": [{"obligationId": o,
                            "reason": "QUARANTINED" if o in quarantined
                            else "COMMIT_ABORTED" if o in uncommitted else "NOT_RETURNED"}
                           for o in residual],
        "sec018ReviewCandidates": [{"obligationId": a["obligationId"], "line": a["line"],
                                    "reviewState": "PENDING"} for a in result["accepted"]
                                   if a["obligationId"] in committed],
        "committed": commit["committed"],
    }


# ---- measurement ------------------------------------------------------------

def peak_rss_bytes():
    """Peak resident/working set of this process, or None when the OS gives no way to read it."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return None
        return int(pmc.PeakWorkingSetSize)
    try:
        import resource
        v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(v if sys.platform == "darwin" else v * 1024)
    except ImportError:
        return None


def environment():
    return {"python": platform.python_version(), "platform": platform.platform(),
            "machine": platform.machine(), "cpus": os.cpu_count()}


def measure_ingest(raw, manifest, policy=so.Policy()):
    t = time.perf_counter()
    result = so.ingest(raw, manifest, policy)
    dt = time.perf_counter() - t
    quarantined = {q["obligationId"] for q in result["quarantined"] if q["obligationId"]}
    return {"seconds": round(dt, 3), "bytes": len(raw), "peakRssBytes": peak_rss_bytes(),
            "quarantinedLines": len(result["quarantined"]),
            "requeueObligations": len(set(result["missing"]) | quarantined),
            "counts": result["counts"], "environment": environment()}
