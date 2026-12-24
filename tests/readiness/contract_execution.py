"""Candidate execution evidence helpers (docs/contract-test-execution-evidence.md).
Reference/candidate only: nothing here grants product acceptance."""
import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "contracts" / "schemas" / "contract-execution-manifest-candidate.schema.json"
SAFE_ENV_KEYS = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "LANG")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def run_attempt(argv, checkout, timeout_ms, max_output_bytes, work_root=None):
    """Run argv (no shell) in checkout with a private temp dir, timeout and output cap.
    Output goes to files owned by this attempt, so late output cannot reach another attempt."""
    import os
    env = {k: os.environ[k] for k in SAFE_ENV_KEYS if k in os.environ}
    with tempfile.TemporaryDirectory(dir=work_root) as scratch:
        scratch = Path(scratch)
        env["TMPDIR"] = env["TEMP"] = env["TMP"] = str(scratch)
        out_p, err_p = scratch / "stdout.bin", scratch / "stderr.bin"
        started = time.monotonic()
        reason = None
        with open(out_p, "wb") as out, open(err_p, "wb") as err:
            try:
                proc = subprocess.Popen(argv, cwd=str(checkout), env=env, stdout=out, stderr=err, shell=False)
            except OSError:
                return {"terminationReason": "blocked", "executionStatus": "blocked", "exitCode": None,
                        "truncated": False, "stdout": b"", "stderr": b"", "durationMs": 0}
            while proc.poll() is None:
                if (time.monotonic() - started) * 1000 > timeout_ms:
                    reason = "timeout"
                elif out_p.stat().st_size + err_p.stat().st_size > max_output_bytes:
                    reason = "output_limit"
                if reason:
                    proc.kill()
                    proc.wait()
                    break
                time.sleep(0.01)
        stdout, stderr = out_p.read_bytes(), err_p.read_bytes()
        truncated = len(stdout) + len(stderr) > max_output_bytes
        if truncated:
            stdout = stdout[:max_output_bytes]
            stderr = stderr[:max(0, max_output_bytes - len(stdout))]
        code = proc.returncode
        if reason is None:
            reason = "normal_exit" if code == 0 else "nonzero_exit"
        status = {"timeout": "timeout"}.get(reason, "infra_error" if reason == "output_limit" else "completed")
        return {"terminationReason": reason, "executionStatus": status, "exitCode": None if reason == "timeout" else code,
                "truncated": truncated, "stdout": stdout, "stderr": stderr,
                "durationMs": int((time.monotonic() - started) * 1000)}


def evaluate_cases(planned, expected, observed):
    """planned: ordered caseIds; expected: {caseId: value} fixed before the run;
    observed: list of {caseId, actual} or None when the runner has no case-level output.
    Returns (runVerdict, {caseId: verdict}). TE-02/03/04."""
    if observed is None:
        return "unknown", {}
    ids = [o["caseId"] for o in observed]
    if len(set(ids)) != len(ids):
        return "error", {}
    verdicts = {}
    for o in observed:
        if o["caseId"] in expected:
            verdicts[o["caseId"]] = "pass" if o["actual"] == expected[o["caseId"]] else "fail"
    if "fail" in verdicts.values():
        return "fail", verdicts
    if set(ids) != set(planned) or set(expected) != set(planned):
        return "unknown", verdicts
    return "pass", verdicts


def _digest(manifest):
    body = {k: v for k, v in manifest.items() if k != "manifestDigest"}
    return sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())


def build_manifest(fields, artifact_bytes):
    """artifact_bytes: {artifactId: (role, bytes, complete, visibility)}."""
    manifest = dict(fields)
    manifest["artifacts"] = [
        {"artifactId": aid, "role": role, "sha256": sha256(data), "byteLength": len(data),
         "complete": complete, "visibility": vis}
        for aid, (role, data, complete, vis) in sorted(artifact_bytes.items())]
    manifest["manifestDigest"] = _digest(manifest)
    return manifest


def verify_manifest(manifest, artifact_bytes):
    """Returns error codes; non-empty means the evidence is ineligible (TE-08)."""
    import jsonschema
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = ["schema:" + e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(manifest)]
    if errors:
        return errors
    if manifest["manifestDigest"] != _digest(manifest):
        errors.append("manifest_digest_mismatch")
    for art in manifest["artifacts"]:
        data = artifact_bytes.get(art["artifactId"])
        if data is None:
            errors.append("artifact_missing:" + art["artifactId"])
        elif sha256(data) != art["sha256"] or len(data) != art["byteLength"]:
            errors.append("artifact_hash_mismatch:" + art["artifactId"])
    return errors


class AttemptStore:
    """Append-only: an attempt is never overwritten; a retry needs a new attemptId (TE-09)."""
    def __init__(self, root):
        self.root = Path(root)

    def _path(self, manifest):
        return self.root / manifest["runId"] / (manifest["attemptId"] + ".json")

    def record(self, manifest):
        p = self._path(manifest)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "x", encoding="utf-8") as f:
            json.dump(manifest, f, sort_keys=True, indent=2)

    def attempts(self, run_id):
        d = self.root / run_id
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))] if d.is_dir() else []


def validate_ledger(ledger):
    """Cross-reference ledger: requirement <-> acceptance <-> case <-> attempt <-> artifact.
    Every link must be declared from both ends."""
    errors = []
    def index(key, idkey):
        out = {}
        for row in ledger.get(key, []):
            if row[idkey] in out:
                errors.append("duplicate:%s:%s" % (key, row[idkey]))
            out[row[idkey]] = row
        return out
    reqs = index("requirements", "requirementId")
    accs = index("acceptances", "acceptanceId")
    cases = index("cases", "caseId")
    atts = index("attempts", "attemptId")
    arts = index("artifacts", "artifactId")

    def link(src_kind, src_id, refs, dst, dst_kind, back_key):
        for ref in refs:
            if ref not in dst:
                errors.append("dangling:%s:%s->%s:%s" % (src_kind, src_id, dst_kind, ref))
            elif src_id not in dst[ref].get(back_key, []):
                errors.append("one_way:%s:%s->%s:%s" % (src_kind, src_id, dst_kind, ref))

    for r in reqs.values():
        link("requirement", r["requirementId"], r.get("acceptanceRefs", []), accs, "acceptance", "requirementRefs")
    for a in accs.values():
        link("acceptance", a["acceptanceId"], a.get("requirementRefs", []), reqs, "requirement", "acceptanceRefs")
        link("acceptance", a["acceptanceId"], a.get("requiredCases", []), cases, "case", "acceptanceRefs")
    for c in cases.values():
        link("case", c["caseId"], c.get("acceptanceRefs", []), accs, "acceptance", "requiredCases")
        link("case", c["caseId"], c.get("attemptRefs", []), atts, "attempt", "caseIds")
    for t in atts.values():
        link("attempt", t["attemptId"], t.get("caseIds", []), cases, "case", "attemptRefs")
        link("attempt", t["attemptId"], t.get("artifactIds", []), arts, "artifact", "attemptRefs")
        for cid in t.get("caseIds", []):
            if cid not in t.get("caseVerdicts", {}):
                errors.append("missing_case_verdict:%s:%s" % (t["attemptId"], cid))
    for x in arts.values():
        link("artifact", x["artifactId"], x.get("attemptRefs", []), atts, "attempt", "artifactIds")
    return errors


def acceptance_status(ledger, acceptance_id):
    """Per-acceptance status. Reference/candidate cases never yield product acceptance
    (TE-10); all required cases must pass (TE-14); unapproved oracle holds it (TE-15)."""
    acc = next(a for a in ledger["acceptances"] if a["acceptanceId"] == acceptance_id)
    cases = {c["caseId"]: c for c in ledger["cases"]}
    attempts = {t["attemptId"]: t for t in ledger["attempts"]}
    required = acc.get("requiredCases", [])
    if not required:
        return "unmapped"

    def latest(cid):
        rows = [attempts[a] for a in cases[cid].get("attemptRefs", []) if a in attempts]
        rows.sort(key=lambda t: t["endedAt"])
        return rows[-1]["caseVerdicts"].get(cid) if rows else "not_run"

    verdicts = [latest(c) for c in required]
    if "fail" in verdicts:
        return "fail"
    if any(v != "pass" for v in verdicts):
        return "incomplete"
    if any(cases[c]["kind"] != "product_test" for c in required) or acc.get("productImplementation") != "present":
        return "product_unmet"
    if acc.get("independentAcceptance") != "approved":
        return "held"
    return "pass"
