"""v0.99i runner plan validation (docs/contract-runner-plan-validation-contract.md).

Static checks only. A passing result never grants formal execution permission
and never records product acceptance.
"""

from sael.project.resources import RESOURCE_ROOT
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import jsonschema

ROOT = RESOURCE_ROOT
SCHEMA_PATH = ROOT / "contracts" / "schemas" / "contract-runner-plan-candidate.schema.json"
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
RUNTIME_ARGV0 = {"Node.js": "node", "Python 3": "python3"}


def _no_dup_pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate key: {k}")
        out[k] = v
    return out


def _bad_constant(name):
    raise ValueError(f"invalid number: {name}")


def load_plan_strict(text):
    return json.loads(text, object_pairs_hook=_no_dup_pairs, parse_constant=_bad_constant)


def git_blob_sha1(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def git_file_blob_sha1(path):
    """Hash a checkout file with Git's blob header using bounded memory."""
    with Path(path).open('rb') as stream:
        before = os.fstat(stream.fileno())
        digest = hashlib.sha1(b'blob %d\0' % before.st_size)
        size = 0
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            size += len(chunk)
            digest.update(chunk)
        after = os.fstat(stream.fileno())
        if size != before.st_size or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError('checkout changed while hashing')
        return digest.hexdigest()


def git_tree_blobs(commit, repo=ROOT):
    """Regular-file blobs of the baseline tree: {path: sha1}. Symlinks/submodules excluded."""
    out = subprocess.run(["git", "ls-tree", "-r", "-z", commit], cwd=repo, capture_output=True, check=True).stdout
    blobs = {}
    for ent in out.split(b"\0"):
        if not ent:
            continue
        meta, path = ent.split(b"\t", 1)
        mode, kind, sha = meta.decode().split()
        if kind == "blob" and mode in ("100644", "100755"):
            blobs[path.decode("utf-8")] = sha
    return blobs


def path_problem(p):
    if not isinstance(p, str) or not p:
        return "empty"
    if "\\" in p or p.startswith("/") or re.match(r"^[A-Za-z]:", p):
        return "absolute_or_backslash"
    for part in p.split("/"):
        if part == "":
            return "empty_component"
        if part in (".", ".."):
            return "dot_component"
        if part.endswith("."):
            return "trailing_dot"
        if part.split(".")[0].lower() in RESERVED:
            return "windows_reserved"
    return None


def _cycle(graph):
    state = {}
    for start in sorted(graph):
        if state.get(start):
            continue
        stack = [(start, iter(sorted(graph[start])))]
        state[start] = 1
        while stack:
            node, it = stack[-1]
            for nxt in it:
                if state.get(nxt) == 1:
                    return True
                if not state.get(nxt):
                    state[nxt] = 1
                    stack.append((nxt, iter(sorted(graph[nxt]))))
                    break
            else:
                state[node] = 2
                stack.pop()
    return False


def topological_order(graph):
    """Kahn with lexicographic tie-break; dependencies come first. Assumes acyclic, known refs."""
    pending = {n: set(d) for n, d in graph.items()}
    order = []
    while pending:
        ready = sorted(n for n, d in pending.items() if not d)
        if not ready:
            raise ValueError("cycle")
        n = ready[0]
        order.append(n)
        del pending[n]
        for d in pending.values():
            d.discard(n)
    return order


def validate_plan(plan, *, baseline_commit, baseline_blobs, expected_runners, checkout_root=ROOT):
    """Return dict of independent flags plus `errors` (list of PLN-style codes)."""
    errors = []
    res = {"formatValid": False, "baselineMatch": False, "runnerSetMatch": False,
           "directInputsMatch": False, "graphValid": False, "closureStatus": "direct_only",
           "environmentPinned": False, "isolationQualified": False,
           "formalExecutionPermitted": False, "productAcceptance": False, "errors": errors}

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    schema_errs = list(jsonschema.Draft202012Validator(schema).iter_errors(plan))
    if schema_errs:
        errors.append("schema:" + schema_errs[0].message[:120])
        return res
    res["formatValid"] = True
    runners = plan["runners"]

    if plan["baseline"] != baseline_commit:
        errors.append("PLN-06:baseline_mismatch")
    else:
        res["baselineMatch"] = True

    paths = [r["path"] for r in runners]
    if len(set(paths)) != len(paths):
        errors.append("PLN-05:duplicate_runner_path")
    if set(paths) != set(expected_runners) or len(paths) != len(expected_runners):
        errors.append("PLN-04:runner_set_mismatch")
    else:
        res["runnerSetMatch"] = not any(e.startswith("PLN-05") for e in errors)

    declared = {}
    inputs_ok = True
    seen_fold = {}
    for r in runners:
        refs = [(r["path"], r["blob"])] + [(i["path"], i["blob"]) for i in r["inputs"]]
        if r["argv"][1] != r["path"]:
            errors.append(f"PLN-11:argv_path_mismatch:{r['path']}")
        if RUNTIME_ARGV0[r["runtime"]] != r["argv"][0]:
            errors.append(f"PLN-12:runtime_mismatch:{r['path']}")
        for p, blob in refs:
            prob = path_problem(p)
            if prob:
                errors.append(f"{'PLN-07' if prob in ('dot_component', 'absolute_or_backslash') else 'PLN-08' if prob == 'windows_reserved' else 'PLN-07'}:{prob}:{p}")
                inputs_ok = False
                continue
            fold = seen_fold.setdefault(p.lower(), p)
            if fold != p:
                errors.append(f"PLN-09:case_collision:{p}")
                inputs_ok = False
            if p in declared and declared[p] != blob:
                errors.append(f"PLN-13:conflicting_blob:{p}")
                inputs_ok = False
            declared[p] = blob
    for p, blob in sorted(declared.items()):
        if path_problem(p):
            continue
        if p not in baseline_blobs:
            errors.append(f"PLN-10:not_regular_baseline_blob:{p}")
            inputs_ok = False
            continue
        if baseline_blobs[p] != blob:
            errors.append(f"PLN-13:baseline_blob_mismatch:{p}")
            inputs_ok = False
        f = Path(checkout_root) / p
        if f.is_symlink() or not f.is_file():
            errors.append(f"PLN-10:checkout_not_regular_file:{p}")
            inputs_ok = False
        else:
            try:
                matches = git_file_blob_sha1(f) == blob
            except (OSError, ValueError):
                matches = False
            if not matches:
                errors.append(f"PLN-13:checkout_blob_mismatch:{p}")
                inputs_ok = False
    res["directInputsMatch"] = inputs_ok

    graph = {r["path"]: set(r["dependsOnRunners"]) for r in runners}
    graph_ok = True
    for n, deps in sorted(graph.items()):
        for d in sorted(deps):
            if d == n or d not in graph:
                errors.append(f"PLN-14:unknown_or_self_dependency:{n}->{d}")
                graph_ok = False
    if graph_ok and _cycle(graph):
        errors.append("PLN-15:runner_dependency_cycle")
        graph_ok = False
    res["graphValid"] = graph_ok
    if graph_ok:
        res["executionOrder"] = topological_order(graph)

    # PLN-17..20: the v0.99f plan only claims direct_static_only; never verified here.
    res["formalBlockers"] = ["PLN-17:closure_direct_only", "PLN-20:isolation_unqualified"]
    if any(r["externalDependencies"] for r in runners):
        res["formalBlockers"].append("PLN-19:external_packages_unpinned")
    return res
