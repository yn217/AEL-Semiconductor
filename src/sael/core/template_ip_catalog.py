"""EXT-151 template IP catalog checks (docs/template-ip-catalog-contract.md 3, 4, 9).

Pure functions over plain dicts. Nothing is installed or replaced; results are
compatible / incompatible / unknown / conditional and never mean verification PASS.
"""
from copy import deepcopy

COMPATIBLE, INCOMPATIBLE, UNKNOWN, CONDITIONAL = "compatible", "incompatible", "unknown", "conditional"


def _diag(code, message, **extra):
    d = {"code": code, "message": message}
    d.update(extra)
    return d


def _ref(rel):
    return (rel.get("templateId"), rel.get("version"))


class Catalog:
    """Immutable-release registry: a (templateId, version) pair can be added once."""

    def __init__(self, releases=()):
        self._r = {}
        for r in releases:
            self.add(r)

    def add(self, release):
        if (not isinstance(release, dict) or any(not isinstance(release.get(k), str) or not release[k].strip()
                for k in ("templateId", "version", "kind")) or
                release.get("status") not in ("draft", "reviewed", "approved", "deprecated", "revoked")):
            raise ValueError("valid template identity, kind and status required")
        key = _ref(release)
        if key in self._r:
            raise ValueError("release already registered: %s@%s" % key)
        self._r[key] = deepcopy(release)

    def get(self, template_id, version):
        return deepcopy(self._r.get((template_id, version)))

    def versions(self, template_id):
        return sorted(v for t, v in self._r if t == template_id)


def check_dependencies(catalog, release):
    """CAT-001 for a missing dependency, CAT-003 with the cycle path for a loop."""
    diags = []
    seen = set()

    def walk(rel, path):
        key = _ref(rel)
        if key in path:
            diags.append(_diag("CAT-003", "dependency cycle",
                               path=["%s@%s" % p for p in path[path.index(key):] + [key]]))
            return
        if key in seen:
            return
        seen.add(key)
        for dep in rel.get("dependencies") or []:
            found = catalog.get(dep.get("templateId"), dep.get("version"))
            if found is None:
                diags.append(_diag("CAT-001", "missing dependency",
                                   target="%s@%s" % (dep.get("templateId"), dep.get("version")),
                                   requiredBy="%s@%s" % key, retry=False))
            else:
                if found.get("status") == "revoked":
                    diags.append(_diag("CAT-012", "dependency revoked", target="%s@%s" % _ref(found)))
                elif found.get("status") != "approved":
                    diags.append(_diag("dependency_unconfirmed", "dependency not approved", target="%s@%s" % _ref(found)))
                walk(found, path + [key])

    walk(release, [])
    return diags


def check_parameters(release, values):
    """CAT-004 for unknown, ill-typed or out-of-domain values. Missing values never become 0."""
    diags, missing = [], []
    defs = {p["id"]: p for p in release.get("parameters") or []}
    for name in values:
        if name not in defs:
            diags.append(_diag("CAT-004", "unknown parameter", target=name))
    for pid, p in defs.items():
        if pid in values:
            v = values[pid]
        elif "default" in p:
            v = p["default"]
        else:
            missing.append(pid)
            continue
        t, dom = p.get("type"), p.get("domain")
        if t in ("integer", "bitvector"):
            ok = isinstance(v, int) and not isinstance(v, bool)
            valid_domain = (isinstance(dom, (list, tuple)) and len(dom) == 2 and
                            all(type(x) is int for x in dom) and dom[0] <= dom[1])
            if not valid_domain:
                missing.append(pid + ":domain")
                continue
            if ok:
                ok = dom[0] <= v <= dom[1]
        elif t == "boolean":
            ok = isinstance(v, bool)
        elif t == "enum":
            ok = isinstance(dom, (list, tuple)) and v in dom
        else:
            ok = False
        if not ok:
            diags.append(_diag("CAT-004", "value outside type/domain", target=pid, value=v))
    return diags, missing


def check_ports(release, instance_ports):
    """CAT-005 for a missing port or a direction/width mismatch; unknown width stays unknown."""
    diags, unknown = [], []
    for want in release.get("ports") or []:
        have = instance_ports.get(want["name"])
        if have is None:
            diags.append(_diag("CAT-005", "port missing", target=want["name"]))
            continue
        if have.get("direction") != want.get("direction"):
            diags.append(_diag("CAT-005", "direction mismatch", target=want["name"]))
        w = have.get("width")
        if type(want.get("width")) is not int or want["width"] <= 0 or type(w) is not int or w <= 0:
            unknown.append(want["name"])
        elif w != want.get("width"):
            diags.append(_diag("CAT-005", "width mismatch", target=want["name"],
                               expected=want.get("width"), actual=w))
    return diags, unknown


def evaluate(catalog, release, instance):
    """Judge one release against an instance {kind, values, ports, facts}. Read-only."""
    registered = catalog.get(*_ref(release))
    if registered is None:
        return {"release": "%s@%s" % _ref(release), "status": UNKNOWN,
                "diagnostics": [_diag("CAT-001", "release not in catalog")]}
    # A caller cannot substitute a modified manifest under an immutable
    # release identity, including its status, constraints or dependencies.
    if release != registered:
        return {"release": "%s@%s" % _ref(release), "status": UNKNOWN,
                "diagnostics": [_diag("CAT-002", "release differs from registered manifest")]}
    release = registered
    diags = []
    state = COMPATIBLE
    if release.get("status") == "revoked":
        diags.append(_diag("CAT-012", "revoked release cannot be newly applied"))
        state = INCOMPATIBLE
    elif release.get("status") == "deprecated":
        diags.append(_diag("note", "deprecated release"))
        state = CONDITIONAL
    elif release.get("status") != "approved":
        diags.append(_diag("release_unconfirmed", "release is not approved"))
        state = UNKNOWN
    if instance.get("kind") != release.get("kind"):
        diags.append(_diag("not_applicable", "kind differs", expected=release.get("kind"),
                           actual=instance.get("kind")))
        state = INCOMPATIBLE
    else:
        pd, missing = check_parameters(release, instance.get("values") or {})
        dd = check_dependencies(catalog, release)
        ptd, unk = check_ports(release, instance.get("ports") or {})
        diags += pd + dd + ptd
        if pd or ptd or any(d["code"] in ("CAT-003", "CAT-012") for d in dd):
            state = INCOMPATIBLE
        if any(d["code"] in ("CAT-001", "dependency_unconfirmed") for d in dd) and state != INCOMPATIBLE:
            state = UNKNOWN
        facts = instance.get("facts") or {}
        for a in release.get("assumptions") or []:
            if facts.get(a) is False:
                diags.append(_diag("CAT-006", "assumption false", target=a))
                state = INCOMPATIBLE
            elif facts.get(a) is not True:
                diags.append(_diag("CAT-006", "assumption unknown", target=a))
                if state in (COMPATIBLE, CONDITIONAL):
                    state = UNKNOWN
        for name, items in (("parameter", missing), ("port width", unk)):
            for it in items:
                diags.append(_diag("unknown_value", name + " not elaborated", target=it))
                if state in (COMPATIBLE, CONDITIONAL):
                    state = UNKNOWN
    return {"release": "%s@%s" % _ref(release), "status": state, "diagnostics": diags}


def compare_versions(catalog, template_id, instance):
    """Evaluate every version of a template; reports only, never selects or replaces."""
    return [evaluate(catalog, catalog.get(template_id, v), instance)
            for v in catalog.versions(template_id)]
