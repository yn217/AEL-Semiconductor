"""Input and Adapter boundary for RTL elaboration (docs/92 8.1). Types and data only."""
import hashlib
import json
import re

LEVELS = ("L1", "L2", "L3")
STAGES = ("parse", "elaborate")
# docs/13 and docs/92 do not enumerate languageMode/toolMode values. These are the values used by the
# project's existing CompileProfiles (examples/*/sael.project.yaml). The runner applies none of them.
LANGUAGE_MODES = ("systemverilog", "systemverilog-2017", "systemverilog-2012", "verilog-2005")
TOOL_MODES = ("generic", "pyslang")
NOT_INTERPRETED_BY_PYSLANG_RUNNER = ("topModules", "parameterOverrides", "libraryMappings", "languageMode",
                                     "toolMode", "libraryAllowlist")
RESULT_FIELDS = ("stage", "quality", "coveredFiles", "coveredScopes", "diagnostics", "inputDigest", "toolVersion")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
_SHELL = re.compile(r"[$`;&|<>*?\n\r\0]|\$\(|~")


class ProfileError(ValueError):
    pass


def _sha(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _path(value):
    if not isinstance(value, str) or not value:
        raise ProfileError("path must be a non-empty string")
    norm = value.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm) or ".." in norm.split("/") or "\0" in norm:
        raise ProfileError("path must be project-relative: " + value)
    if _SHELL.search(norm):
        raise ProfileError("shell expansion is not allowed in path: " + value)
    return norm


def _list(profile, key, item):
    value = profile.get(key)
    if not isinstance(value, list):
        raise ProfileError(key + " must be a list")
    return [item(v) for v in value]


def _pairs(profile, key, name):
    """Ordered [name, value] pairs. A dict keeps its insertion order; duplicates are rejected."""
    value = profile.get(key, [])
    rows = list(value.items()) if isinstance(value, dict) else value
    if not isinstance(rows, list):
        raise ProfileError(key + " must be an ordered list or object")
    out, seen = [], set()
    for row in rows:
        if not (isinstance(row, (list, tuple)) and len(row) == 2 and isinstance(row[0], str)
                and re.fullmatch(name, row[0]) and isinstance(row[1], (str, int))):
            raise ProfileError("invalid entry in " + key)
        if row[0] in seen:
            raise ProfileError("duplicate " + key + " entry: " + row[0])
        if isinstance(row[1], str) and _SHELL.search(row[1]):
            raise ProfileError("shell expansion is not allowed in " + key + ": " + row[0])
        seen.add(row[0])
        out.append([row[0], row[1]])
    return out


def normalize_profile(profile):
    """Fixed, order-preserving form of a CompileProfile. Unknown or missing fields are errors, never defaults."""
    if not isinstance(profile, dict):
        raise ProfileError("profile must be an object")
    required = ("id", "topModules", "compilationUnits", "orderedSources", "includeDirs", "defines",
                "parameterOverrides", "libraryMappings", "languageMode", "toolMode", "allowedEnvironment")
    extra = set(profile) - set(required) - {"toolExecutable", "toolVersion", "args", "libraryAllowlist"}
    missing = [k for k in required if k not in profile]
    if missing or extra:
        raise ProfileError("profile fields missing=%s unknown=%s" % (missing, sorted(extra)))
    if not (isinstance(profile["id"], str) and _ID.match(profile["id"])):
        raise ProfileError("invalid profile id")
    if profile["languageMode"] not in LANGUAGE_MODES:
        raise ProfileError("unsupported languageMode: %r" % (profile["languageMode"],))
    if profile["toolMode"] not in TOOL_MODES:
        raise ProfileError("unsupported toolMode: %r" % (profile["toolMode"],))
    ident = lambda v: v if isinstance(v, str) and _ID.match(v) else (_ for _ in ()).throw(ProfileError("invalid name"))
    ordered = _list(profile, "orderedSources", _path)
    if len(set(ordered)) != len(ordered):
        raise ProfileError("orderedSources has duplicates")
    units = []
    if not isinstance(profile["compilationUnits"], list):
        raise ProfileError("compilationUnits must be a list")
    for unit in profile["compilationUnits"]:
        if not (isinstance(unit, dict) and {"id", "sources"} <= set(unit) <= {"id", "sources", "defines", "includeDirs"}):
            raise ProfileError("compilationUnit needs id and sources, and may add defines and includeDirs")
        files = _list(unit, "sources", _path)
        if not set(files) <= set(ordered):
            raise ProfileError("compilationUnit references a source outside orderedSources")
        units.append(dict(id=ident(unit["id"]), sources=files, defines=_pairs(unit, "defines", r"[A-Za-z_]\w*"),
                          includeDirs=_list(unit, "includeDirs", _path) if "includeDirs" in unit else []))
    if not units:
        raise ProfileError("at least one compilationUnit is required")
    if len({u["id"] for u in units}) != len(units):
        raise ProfileError("compilationUnit ids must be unique")
    if set(ordered) != {s for u in units for s in u["sources"]}:
        raise ProfileError("compilationUnits must cover all orderedSources")
    if [s for u in units for s in u['sources']] != ordered:
        raise ProfileError('compilationUnits must preserve orderedSources exactly once')
    env = profile["allowedEnvironment"]
    if not (isinstance(env, list) and all(isinstance(v, str) and re.fullmatch(r"[A-Z_][A-Z0-9_]*", v) for v in env)):
        raise ProfileError("allowedEnvironment must list variable names")
    args = profile.get("args", [])
    if not (isinstance(args, list) and all(isinstance(a, str) and not _SHELL.search(a) for a in args)):
        raise ProfileError("args must be a literal string array without shell expansion")
    for key in ("toolExecutable", "toolVersion"):
        if key in profile and profile[key] is not None and not (
                isinstance(profile[key], str) and profile[key].strip() and not _SHELL.search(profile[key])):
            raise ProfileError(key + " must be a literal non-empty string")
    tops = _list(profile, "topModules", ident)
    if not tops:
        raise ProfileError("at least one topModule is required")
    return dict(
        id=profile["id"], topModules=tops, compilationUnits=units, orderedSources=ordered,
        includeDirs=_list(profile, "includeDirs", _path), defines=_pairs(profile, "defines", r"[A-Za-z_]\w*"),
        parameterOverrides=_pairs(profile, "parameterOverrides", r"[A-Za-z_]\w*"),
        libraryMappings=_list(profile, "libraryMappings", lambda m: dict(
            library=ident(m["library"]), path=_path(m["path"])) if isinstance(m, dict) and set(m) == {"library", "path"}
            else (_ for _ in ()).throw(ProfileError("libraryMapping needs library and path"))),
        languageMode=profile["languageMode"], toolMode=profile["toolMode"],
        allowedEnvironment=sorted(set(env)), args=list(args),
        toolExecutable=profile.get("toolExecutable"), toolVersion=profile.get("toolVersion"),
        libraryAllowlist=sorted(_list(profile, "libraryAllowlist", _path)) if "libraryAllowlist" in profile else [])


def referenced_files(profile):
    """Every file the profile can read; the digest must cover all of them."""
    names = list(profile["orderedSources"]) + [m["path"] for m in profile["libraryMappings"]] + list(profile["libraryAllowlist"])
    return sorted(set(names))


def input_digest(profile, snapshot):
    """snapshot: {path: bytes}. A referenced file missing from the snapshot is an error, not an empty file."""
    files = {}
    required = referenced_files(profile)
    # The runner stages the entire supplied snapshot. Include files can live outside
    # orderedSources, so every staged byte must participate in the digest.
    for name in sorted(set(required) | set(snapshot)):
        if _path(name) != name:
            raise ProfileError("snapshot paths must be canonical: " + name)
        data = snapshot.get(name)
        if not isinstance(data, (bytes, bytearray)):
            raise ProfileError("snapshot lacks referenced file: " + name)
        files[name] = hashlib.sha256(bytes(data)).hexdigest()
    if not profile["toolExecutable"] or not profile["toolVersion"]:
        raise ProfileError("parser executable and version are required for the input digest")
    return _sha(dict(profile=profile, files=files))


def make_result(stage, quality, covered_files, covered_scopes, diagnostics, digest, tool_version, unsupported=()):
    """quality 'unknown' is the only value allowed without evidence; L3 is never implied by a parse stage."""
    if stage not in STAGES:
        raise ValueError("unknown stage: %r" % (stage,))
    if quality not in LEVELS + ("unknown",):
        raise ValueError("unknown quality: %r" % (quality,))
    if stage == "parse" and quality not in ("L1", "unknown"):
        raise ValueError("a parse result cannot claim " + quality)
    return dict(kind="ElaborationAdapterResult", schemaVersion=1, stage=stage, quality=quality, coveredFiles=sorted(covered_files), coveredScopes=list(covered_scopes),
                diagnostics=list(diagnostics), inputDigest=digest, toolVersion=tool_version, unsupported=sorted(unsupported))


def pyslang_runner(stage, profile, snapshot):
    """Real L1 runner: syntax-parses every unit with pyslang. It never claims L2/L3.

    A unit's own defines/includeDirs (macro scope) have no specified relation to the profile-level ones,
    so a profile that uses them gets quality unknown instead of a guessed merge.
    """
    import tempfile
    from pathlib import Path
    import pyslang as slang
    if str(slang.__version__) != profile["toolVersion"]:
        return dict(quality="unknown", diagnostics=[dict(severity="error", code="parser-version-mismatch",
                    message="declared parser version %s, installed pyslang %s" % (profile["toolVersion"], slang.__version__))])
    if any(u["defines"] or u["includeDirs"] for u in profile["compilationUnits"]):
        return dict(quality="unknown", diagnostics=[dict(severity="error",
                    message="unit-level macro scope is not interpreted by this runner")])
    from elaboration import validate_staged_includes
    try:
        validate_staged_includes(snapshot, profile["includeDirs"])
    except (ValueError, UnicodeError) as exc:
        return dict(quality="unknown", diagnostics=[dict(severity="error", message=str(exc))])
    with tempfile.TemporaryDirectory(prefix="sael-l1-") as tmp:
        root = Path(tmp)
        for name, data in snapshot.items():
            target = root / _path(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bytes(data))
        manager = slang.SourceManager()
        pre = slang.parsing.PreprocessorOptions()
        pre.predefines = ["%s=%s" % (k, v) for k, v in profile["defines"]]
        pre.additionalIncludePaths = [str(root / d) for d in profile["includeDirs"]]
        bag = slang.Bag()
        bag.preprocessorOptions = pre
        diagnostics, covered, scopes, failed_units = [], [], [], False
        for unit in profile["compilationUnits"]:
            tree = slang.syntax.SyntaxTree.fromFiles([str(root / s) for s in unit["sources"]], manager, bag)
            errors = [d for d in tree.diagnostics if d.isError()]
            for line in slang.DiagnosticEngine.reportAll(manager, errors).splitlines() if errors else []:
                diagnostics.append(dict(severity="error", unit=unit["id"], message=line))
            if errors:
                failed_units = True
            else:
                covered += unit["sources"]
                scopes.append(unit["id"])
    for item in NOT_INTERPRETED_BY_PYSLANG_RUNNER:
        if profile[item]:
            diagnostics.append(dict(severity="info", code="profile-item-not-interpreted", item=item,
                                    message="%s is recorded but not applied by the L1 syntax runner" % item))
    return dict(quality="unknown" if failed_units else "L1", coveredFiles=covered, coveredScopes=scopes,
                diagnostics=diagnostics)


class Adapter:
    """probe()->capabilities, parse(profile,snapshot)->ParseResult, elaborate(profile,snapshot)->ElaborationResult."""

    def __init__(self, executable, version, levels=("L1",), runner=None):
        self.executable, self.version, self.levels, self.runner = executable, version, tuple(levels), runner

    def probe(self):
        return dict(toolExecutable=self.executable, toolVersion=self.version, levels=list(self.levels),
                    stages=list(STAGES) if self.runner else [], unsupported=[l for l in LEVELS if l not in self.levels])

    def _run(self, stage, profile, snapshot):
        profile = normalize_profile(dict(profile))
        profile = dict(profile, toolExecutable=self.executable, toolVersion=self.version)
        digest = input_digest(profile, snapshot)
        if self.runner is None:
            result = make_result(stage, "unknown", [], [], [dict(severity="error", message="no runner; nothing was analysed")],
                                 digest, self.version, unsupported=LEVELS)
            return dict(result, profileId=profile["id"])
        out = self.runner(stage, profile, snapshot)
        quality = out.get("quality", "unknown")
        if quality not in self.levels or (stage == "parse" and quality != "L1"):
            quality = "unknown"
        unsupported = list(LEVELS) if quality == "unknown" else [l for l in LEVELS if LEVELS.index(l) > LEVELS.index(quality)]
        result = make_result(stage, quality, out.get("coveredFiles", []), out.get("coveredScopes", []),
                             out.get("diagnostics", []), digest, self.version, unsupported)
        return dict(result, profileId=profile["id"])

    def parse(self, profile, snapshot):
        return self._run("parse", profile, snapshot)

    def elaborate(self, profile, snapshot):
        return self._run("elaborate", profile, snapshot)
