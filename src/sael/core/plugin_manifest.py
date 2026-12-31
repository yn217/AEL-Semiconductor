"""Plugin SDK minimal manifest check and capability registry (EXT-150, docs/plugin-sdk-contract.md).

CANDIDATE contract: adds no schema/OpenAPI/DB type. Library only: it never starts a process, loads code or writes
sources. A declared permission is only a request; nothing is granted here (default deny). Unknown capability or
permission names are reported as unsupported, never accepted silently.
"""
import copy
import hashlib
import json
import re

READY, INCOMPATIBLE, INVALID = "Ready", "Incompatible", "Invalid"
SUPPORTED_MANIFEST_VERSION = 1
SUPPORTED_SDK_VERSIONS = ("1.0",)
SUPPORTED_PROTOCOLS = ("json-rpc-2.0",)
KNOWN_CAPABILITIES = frozenset(["rtl.analyze", "cdc.detect", "diagnostic.publish"])
KNOWN_PERMISSIONS = frozenset(["rtl.read", "specification.read", "graph.read", "verification.read", "artifact.write"])
DENIED_BY_DEFAULT = frozenset(["project.write", "network", "environment.read", "file.read.outside_project", "ai.external_send"])

_ID = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$")
_RANGE = re.compile(r"^>=(\d+)\.(\d+)\.(\d+)$")
_EXEC_KEYS = ("incremental", "parallel", "deterministic", "cancellable")
_FIELDS = frozenset(("manifestVersion", "id", "name", "version", "sdkVersion", "aelCompatibility",
                     "runtime", "capabilities", "permissions", "execution"))


def _semver(text):
    match = _SEMVER.fullmatch(text) if isinstance(text, str) else None
    if not match:
        return False
    for suffix, prerelease in ((match.group(4), True), (match.group(5), False)):
        if suffix:
            parts = suffix[1:].split(".")
            if any(not part or (prerelease and part.isdigit() and len(part) > 1 and part[0] == "0")
                   for part in parts):
                return False
    return True


def _manifest_digest(manifest):
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def _vtuple(text):
    return tuple(int(x) for x in re.split(r"[-+]", text)[0].split("."))


def _str_list(value, name, errors):
    if not isinstance(value, list) or not value or not all(isinstance(x, str) for x in value):
        errors.append(dict(code="FIELD_INVALID", field=name))
        return []
    if len(set(value)) != len(value):
        errors.append(dict(code="DUPLICATE_ENTRY", field=name))
    return value


def check_manifest(manifest, host_version):
    """Status is Ready (valid, compatible), Incompatible (valid but not for this host/SDK/protocol) or Invalid."""
    errors, unsupported, incompatible = [], [], []
    if not isinstance(manifest, dict):
        return _result(INVALID, {}, [dict(code="MANIFEST_NOT_OBJECT")], [], [], [])
    for field in sorted(set(manifest) - _FIELDS, key=str):
        errors.append(dict(code="FIELD_UNSUPPORTED", field=str(field)))
    mv = manifest.get("manifestVersion")
    if type(mv) is not int:
        errors.append(dict(code="FIELD_INVALID", field="manifestVersion"))
    elif mv != SUPPORTED_MANIFEST_VERSION:
        incompatible.append(dict(code="MANIFEST_VERSION_UNSUPPORTED", value=mv))
    pid, ver = manifest.get("id"), manifest.get("version")
    if not (isinstance(pid, str) and _ID.fullmatch(pid)):
        errors.append(dict(code="ID_INVALID", value=pid))
    if not _semver(ver):
        errors.append(dict(code="VERSION_NOT_SEMVER", value=ver))
    if not (isinstance(manifest.get("name"), str) and manifest["name"].strip()):
        errors.append(dict(code="FIELD_INVALID", field="name"))
    sdk = manifest.get("sdkVersion")
    if not isinstance(sdk, str):
        errors.append(dict(code="FIELD_INVALID", field="sdkVersion"))
    elif sdk not in SUPPORTED_SDK_VERSIONS:
        incompatible.append(dict(code="SDK_VERSION_UNSUPPORTED", value=sdk))
    rng = manifest.get("aelCompatibility")
    m = _RANGE.fullmatch(rng) if isinstance(rng, str) else None
    if not m:
        errors.append(dict(code="COMPATIBILITY_RANGE_INVALID", value=rng))
    elif not _semver(host_version):
        incompatible.append(dict(code="HOST_VERSION_INVALID"))
    else:
        minimum = tuple(int(x) for x in m.groups())
        host = _vtuple(host_version)
        prerelease = "-" in host_version.split("+", 1)[0]
        if host < minimum or (host == minimum and prerelease):
            incompatible.append(dict(code="HOST_TOO_OLD", required=rng, host=host_version))
    rt = manifest.get("runtime")
    if isinstance(rt, dict):
        for field in sorted(set(rt) - {"type", "protocol", "entry"}, key=str):
            errors.append(dict(code="FIELD_UNSUPPORTED", field="runtime." + str(field)))
    if not isinstance(rt, dict) or not isinstance(rt.get("entry"), str) or not rt["entry"].strip() \
            or rt.get("type") != "process":
        errors.append(dict(code="RUNTIME_INVALID"))
    elif rt.get("protocol") not in SUPPORTED_PROTOCOLS:
        incompatible.append(dict(code="PROTOCOL_UNSUPPORTED", value=rt.get("protocol")))
    caps = _str_list(manifest.get("capabilities"), "capabilities", errors)
    for c in caps:
        if not _ID.fullmatch(c):
            errors.append(dict(code="CAPABILITY_NAME_INVALID", value=c))
        elif c not in KNOWN_CAPABILITIES:
            unsupported.append(dict(code="CAPABILITY_UNKNOWN", value=c))
    perms = _str_list(manifest.get("permissions"), "permissions", errors)
    for p in perms:
        if p in DENIED_BY_DEFAULT:
            errors.append(dict(code="PERMISSION_DENIED_BY_DEFAULT", value=p))
        elif p not in KNOWN_PERMISSIONS:
            unsupported.append(dict(code="PERMISSION_UNKNOWN", value=p))
    ex = manifest.get("execution")
    if isinstance(ex, dict):
        for field in sorted(set(ex) - set(_EXEC_KEYS) - {"timeoutMs"}, key=str):
            errors.append(dict(code="FIELD_UNSUPPORTED", field="execution." + str(field)))
    if not isinstance(ex, dict) or any(type(ex.get(k)) is not bool for k in _EXEC_KEYS):
        errors.append(dict(code="EXECUTION_INVALID"))
    elif not (type(ex.get("timeoutMs")) is int and ex["timeoutMs"] > 0):
        errors.append(dict(code="TIMEOUT_INVALID", value=ex.get("timeoutMs")))
    if errors or unsupported:
        status = INVALID
    elif incompatible:
        status = INCOMPATIBLE
    else:
        status = READY
    result = _result(status, manifest, errors + incompatible, unsupported, perms, caps)
    if status == READY:
        result["manifestDigest"] = _manifest_digest(manifest)
        result["executionAuthorized"] = False
    return result


def _result(status, manifest, errors, unsupported, perms, caps):
    return dict(status=status, id=manifest.get("id"), version=manifest.get("version"), errors=errors,
                unsupported=unsupported, capabilities=list(caps), requestedPermissions=list(perms),
                grantedPermissions=[])


class Registry:
    """Capability registry for manifests that checked Ready. Registration grants no permission."""

    def __init__(self, host_version):
        self.host_version = host_version
        self._plugins = {}
        self.rejected = []

    def register(self, manifest):
        res = check_manifest(manifest, self.host_version)
        if res["status"] == READY:
            key = (res["id"], res["version"])
            if key not in self._plugins:
                self._plugins[key] = copy.deepcopy(res)
                return res
            res = dict(res, status=INVALID, errors=[dict(code="DUPLICATE_ID_VERSION", id=res["id"], version=res["version"])])
        self.rejected.append(copy.deepcopy(res))
        return res

    def providers(self, capability):
        return sorted(f"{i}@{v}" for (i, v), r in self._plugins.items() if capability in r["capabilities"])

    def plugins(self):
        return [copy.deepcopy(self._plugins[k]) for k in sorted(self._plugins)]
