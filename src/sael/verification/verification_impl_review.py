"""GUI-014 (#656) decision core: verification implementation review model.

Pure logic only (no UI/persistence). Axes are kept independent so that
LINKED != MATCH != PASS and nothing is derived from code existence alone.
"""
from dataclasses import dataclass, field
from collections import Counter
import json
from typing import Optional

ROLES = ("TEST", "SEQUENCE", "CONSTRAINT", "DRIVER", "MONITOR", "PREDICTOR",
         "SCOREBOARD", "ASSERTION", "COVERAGE", "RESET_CONTROL", "TIMEOUT",
         "TERMINATION")

# Required roles per pattern kind (applicability is per kind, never all roles).
ROLE_APPLICABILITY = {
    "handshake": ("SEQUENCE", "DRIVER", "MONITOR", "SCOREBOARD"),
    "temporal": ("ASSERTION",),
    "coverage_only": ("COVERAGE",),
    "reset": ("RESET_CONTROL", "MONITOR", "ASSERTION"),
}

# Conservative review policy for the implemented semantic aspects. A project
# may require additional checks; these lists do not establish runtime PASS.
ROLE_ASPECTS = {
    "TEST": ("precondition", "ordering", "configuration", "timeout", "termination"),
    "SEQUENCE": ("precondition", "stimulus", "ordering", "constraint", "configuration"),
    "CONSTRAINT": ("precondition", "stimulus", "constraint", "unknown_values"),
    "DRIVER": ("stimulus", "handshake", "sample_phase", "reset", "configuration"),
    "MONITOR": ("observation", "sample_phase", "handshake", "transaction_id", "reset", "configuration"),
    "PREDICTOR": ("precondition", "oracle", "ordering", "latency", "configuration"),
    "SCOREBOARD": ("observation", "oracle", "latency", "transaction_id", "comparison_mask",
                   "unknown_values", "timeout", "termination", "configuration"),
    "ASSERTION": ("precondition", "observation", "sample_phase", "latency", "reset", "vacuity", "configuration"),
    "COVERAGE": ("observation", "sample_phase", "configuration"),
    "RESET_CONTROL": ("stimulus", "ordering", "reset", "configuration"),
    "TIMEOUT": ("timeout", "reset", "configuration"),
    "TERMINATION": ("termination", "timeout", "configuration"),
}

AXES = ("linked", "stimulus", "observation", "judgement", "semantic_match",
        "config_resolved", "executed", "result", "approved")
AXIS_VALUES = ("NONE", "CANDIDATE", "YES", "NO", "UNKNOWN")


def new_axes():
    return {a: "NONE" for a in AXES}


@dataclass(frozen=True)
class Implementation:
    stable_id: str
    obligation_ids: frozenset
    artifact_kind: str
    file_digest: str
    anchor: str
    role: str
    revision: str
    unresolved: tuple = ()          # factory override, config_db, bind, macro...
    review: str = "UNREVIEWED"


def make_impl(stable_id, obligation_ids, role, revision, **kw):
    if role not in ROLES:
        raise ValueError("unknown role: %s" % role)
    if not obligation_ids:
        raise ValueError("obligation_ids required")
    return Implementation(stable_id, frozenset(obligation_ids),
                          kw.get("artifact_kind", "systemverilog"),
                          kw.get("file_digest", ""), kw.get("anchor", ""),
                          role, revision, tuple(kw.get("unresolved", ())),
                          kw.get("review", "UNREVIEWED"))


def config_state(impl):
    """Unresolved dynamic construct => UNKNOWN, never silently resolved."""
    return "UNKNOWN" if impl.unresolved else "YES"


def connection_kind(static_candidate, runtime_confirmed):
    if runtime_confirmed:
        return "RUNTIME_CONFIRMED"
    return "STATIC_CANDIDATE" if static_candidate else "NONE"


def stimulus_state(item_generated, driven_evidence):
    """A generated sequence item is not evidence that it was driven."""
    if driven_evidence:
        return "DRIVEN"
    return "GENERATABLE" if item_generated else "NONE"


def handshake_state(req_seen, accept_seen):
    """REQ occurrence is never ACCEPT."""
    if accept_seen:
        return "ACCEPTED"
    return "REQUESTED" if req_seen else "NONE"


def sva_property_check(prop, spec):
    issues = []
    for key in ("operator", "clock", "sample_phase"):
        if not _defined_aspect(prop.get(key)) or not _defined_aspect(spec.get(key)):
            issues.append(key.upper() + "_UNKNOWN")
    # A missing value cannot establish a matching clock or operator.
    if issues:
        return issues
    if prop.get("operator") != spec.get("operator"):
        issues.append("OPERATOR_MISMATCH")
    if prop.get("clock") != spec.get("clock"):
        issues.append("CLOCK_EVENT_MISMATCH")
    if prop.get("disable_iff") != spec.get("disable_iff"):
        issues.append("DISABLE_IFF_MISMATCH")
    if prop.get("sample_phase") != spec.get("sample_phase"):
        issues.append("SAMPLE_PHASE_MISMATCH")
    for key in ("antecedent", "consequent", "delay", "delay_range", "unknown_values"):
        if key in spec or key in prop:
            if key not in spec or key not in prop or spec[key] is None or prop[key] is None:
                issues.append(key.upper() + "_UNKNOWN")
            elif json.dumps(prop[key], sort_keys=True) != json.dumps(spec[key], sort_keys=True):
                issues.append(key.upper() + "_MISMATCH")
    return issues


def _defined_aspect(value):
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip().casefold() not in ("", "tbd", "tbc", "todo", "未定", "未確定", "unknown")
    if isinstance(value, (list, tuple)):
        return bool(value) and all(_defined_aspect(v) for v in value)
    if isinstance(value, dict):
        return bool(value) and all(_defined_aspect(v) for v in value.values())
    return True


def compare_role_aspects(role, observed, expected):
    """Compare explicit structured values as review leads without approving a trace."""
    if role not in ROLE_ASPECTS:
        raise ValueError("unknown implementation role")
    observed = observed if isinstance(observed, dict) else {}
    expected = expected if isinstance(expected, dict) else {}
    rows = []
    for aspect in ROLE_ASPECTS[role]:
        a, b = observed.get(aspect), expected.get(aspect)
        state = ("UNKNOWN" if not _defined_aspect(a) or not _defined_aspect(b) else
                 "MATCH_CANDIDATE" if json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True) else
                 "MISMATCH_CANDIDATE")
        rows.append(dict(aspect=aspect, observed=a, expected=b, state=state))
    return dict(role=role, aspects=rows, humanReview="UNREVIEWED", execution="NOT_INFERRED")


def sva_vacuity(attempts, antecedent_hits, failures):
    if any(type(n) is not int or n < 0 for n in (attempts, antecedent_hits, failures)) or \
            antecedent_hits > attempts or failures > attempts:
        return "UNKNOWN"
    if attempts == 0:
        return "NOT_ATTEMPTED"
    if failures > 0:
        return "FAILED"
    if antecedent_hits == 0:
        return "VACUOUS"
    return "NON_VACUOUS_PASS"


def sva_counts_toward_obligation(attempts, antecedent_hits, failures):
    return sva_vacuity(attempts, antecedent_hits, failures) == "NON_VACUOUS_PASS"


def coverage_bin_verdict(hit_count):
    """Coverage hit observes the condition only; it never yields PASS."""
    return "OBSERVED" if hit_count > 0 else "NOT_OBSERVED"


def circular_oracle(expected_sources, dut_actual_signals):
    return bool(set(expected_sources) & set(dut_actual_signals))


def scoreboard_flags(expected_ids, actual_ids, compared_ids,
                     ordered_expected=None, ordered_actual=None):
    expected_ids, actual_ids, compared_ids = map(list, (expected_ids, actual_ids, compared_ids))
    flags = []
    for label, values in (("EXPECTED", expected_ids), ("ACTUAL", actual_ids), ("COMPARED", compared_ids)):
        if any(count > 1 for count in Counter(values).values()):
            flags.append("DUPLICATE_" + label + "_TRANSACTION")
    uncompared = set(expected_ids) - set(compared_ids)
    if uncompared:
        flags.append("UNCOMPARED")
    if set(expected_ids) - set(actual_ids):
        flags.append("MISSING_ACTUAL")
    if set(actual_ids) - set(expected_ids):
        flags.append("UNEXPECTED_ACTUAL")
    if ordered_expected is not None and ordered_actual is not None:
        common = set(ordered_expected) & set(ordered_actual)
        if ([i for i in ordered_expected if i in common]
                != [i for i in ordered_actual if i in common]):
            flags.append("ORDER_MISMATCH")
    return flags, len(uncompared)


def termination_flags(pending_uncompared, drained, unconditional_pass):
    flags = []
    if pending_uncompared > 0 and not drained:
        flags.append("EARLY_TERMINATION")
    if unconditional_pass:
        flags.append("UNCONDITIONAL_PASS_CANDIDATE")
    return flags


def required_roles(kind):
    return ROLE_APPLICABILITY[kind]


def coverage_metrics(expected, valid_impl, approved_impl, excluded):
    """E, I, A, X obligation-id sets. Original denominator is kept."""
    E, I, A, X = (set(s) for s in (expected, valid_impl, approved_impl, excluded))
    n = len(E)

    def ratio(k):
        return None if n == 0 else k / n

    return {
        "denominator": n,
        "implemented_rate": ratio(len(E & I)),
        "approved_rate": ratio(len(E & A)),
        "not_implemented": sorted(E - I),
        "remaining": sorted(E - (A | X)),
        "remaining_count": len(E - (A | X)),
    }


def obligation_role_matrix(obligation_kinds, impls):
    by = {}
    for im in impls:
        for o in im.obligation_ids:
            by.setdefault(o, set()).add(im.role)
    out = {}
    for o, kind in obligation_kinds.items():
        need = set(required_roles(kind))
        out[o] = {r: ("N/A" if r not in need else
                      ("PRESENT" if r in by.get(o, ()) else "MISSING"))
                  for r in ROLES}
    return out


def search_gaps(obligation_kinds, impls, searched_obligations):
    """Distinguish unsearched from searched-and-missing."""
    res = {}
    for o, row in obligation_role_matrix(obligation_kinds, impls).items():
        if o not in searched_obligations:
            res[o] = "UNSEARCHED"
        elif "MISSING" in row.values():
            res[o] = "GAP"
        else:
            res[o] = "COMPLETE"
    return res


def ai_send_allowed(external_enabled, scope_previewed, permission_granted):
    """External send is off by default; needs scope preview and explicit grant."""
    return bool(external_enabled and scope_previewed and permission_granted)


@dataclass
class Review:
    obligation_id: str
    impl_revision: str
    axes: dict = field(default_factory=new_axes)
    version: int = 0
    draft: Optional[dict] = None
    patch: Optional[dict] = None


class ReviewStore:
    def __init__(self):
        self.reviews = {}
        self._seen = {}
        self.committed_sources = []   # patches never write here directly

    def open(self, obligation_id, impl_revision):
        if obligation_id in self.reviews:
            r = self.reviews[obligation_id]
            if r.impl_revision != impl_revision:
                raise ValueError("revision change must be explicitly invalidated")
            return r
        r = Review(obligation_id, impl_revision)
        self.reviews[obligation_id] = r
        return r

    def save(self, obligation_id, expected_version, key, axes_update):
        """CAS + idempotency; a conflict keeps the draft."""
        r = self.reviews[obligation_id]
        if key in self._seen:
            prior_id, prior_update, result = self._seen[key]
            if prior_id != obligation_id or prior_update != axes_update:
                raise ValueError("idempotency key conflict")
            return result
        for a, v in axes_update.items():
            if a not in AXES or v not in AXIS_VALUES or a == "approved":
                raise ValueError("bad axis/value: %s=%s" % (a, v))
        if expected_version != r.version:
            r.draft = dict(axes_update)
            res = {"ok": False, "error": "VERSION_CONFLICT",
                   "version": r.version, "draft_kept": True}
        else:
            r.axes.update(axes_update)
            r.axes["approved"] = "NONE"
            r.version += 1
            r.draft = None
            res = {"ok": True, "version": r.version}
        self._seen[key] = (obligation_id, dict(axes_update), res)
        return res

    def approve(self, obligation_id):
        r = self.reviews[obligation_id]
        a = r.axes
        if a["result"] != "NONE" and a["executed"] != "YES":
            raise ValueError("result without execution")
        for need in ("linked", "semantic_match", "config_resolved"):
            if a[need] != "YES":
                raise ValueError("cannot approve: %s=%s" % (need, a[need]))
        a["approved"] = "YES"
        r.version += 1

    def on_revision_change(self, obligation_id, new_revision):
        """Old approval and old results are never inherited."""
        r = self.reviews[obligation_id]
        if r.impl_revision == new_revision:
            return "CURRENT"
        r.impl_revision = new_revision
        for k in ("approved", "result", "executed", "semantic_match"):
            r.axes[k] = "NONE"
        r.version += 1
        return "STALE"

    def propose_patch(self, obligation_id, diff):
        r = self.reviews[obligation_id]
        r.patch = {"diff": diff, "status": "DRAFT"}
        return r.patch

    def cancel_patch(self, obligation_id):
        self.reviews[obligation_id].patch = None

    def adopt_patch(self, obligation_id):
        """Adoption stays a draft; direct commit to the source is forbidden."""
        p = self.reviews[obligation_id].patch
        if p is None:
            raise ValueError("no patch")
        p["status"] = "ADOPTED_DRAFT"
        return p
