"""Combination exploration candidates for docs/51 section 9.3 (Transaction / Ordering).

Pure functions. Nothing is executed and no behavior is inferred from RTL or prose.
 - Seven fixed categories are registered as exploration candidates (docs/33-35).
 - Applicability comes only from an explicit declaration. No declaration is `unknown`;
   a `not_applicable` declaration without source anchors is rejected (no exclusion without basis).
 - Exploration progress (`unexplored` / `explored`) is kept apart from applicability, so an
   unexplored candidate is never confused with an out-of-scope one.
 - Candidates are mapped to docs/09 obligations only through an explicit `orderingCategories`
   field on the obligation; unmapped candidates are reported, never matched by name.
"""
import re

CATEGORIES = (
    "same_id_vs_distinct_id",
    "multiple_in_flight",
    "accept_x_complete",
    "retry_x_response",
    "reset_x_stall",
    "timeout",
    "order_inversion",
)
APPLICABILITY = ("applicable", "not_applicable", "unknown")
_ID = re.compile(r"[A-Za-z0-9_.-]{1,128}")


def _ident(value, name):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Invalid " + name)
    return value


def _anchors(decl):
    refs = decl.get("sourceAnchors")
    if refs is None:
        return []
    if not isinstance(refs, list) or not all(isinstance(r, str) and r for r in refs):
        raise ValueError("sourceAnchors must be a list of non-empty strings")
    return refs


def register_candidates(contract_id, profile_id, snapshot, declarations=None, explored=()):
    """Return one candidate per category.

    declarations: {category: {"applicability": "applicable"|"not_applicable", "sourceAnchors": [...]}}
    explored: category ids whose exploration has been performed (applicable ones only).
    """
    _ident(contract_id, "contract id")
    _ident(profile_id, "profile id")
    if not isinstance(snapshot, str) or not snapshot:
        raise ValueError("Invalid snapshot")
    declarations = declarations or {}
    for key in list(declarations) + list(explored):
        if key not in CATEGORIES:
            raise ValueError("Unknown ordering category: " + repr(key))
    rows = []
    for category in CATEGORIES:
        decl = declarations.get(category)
        anchors = []
        if decl is None:
            applicability = "unknown"
        else:
            applicability = decl.get("applicability")
            if applicability not in ("applicable", "not_applicable"):
                raise ValueError("Declaration must be applicable or not_applicable")
            anchors = _anchors(decl)
            if applicability == "not_applicable" and not anchors:
                raise ValueError("Exclusion of " + category + " requires source anchors")
        if category in explored and applicability != "applicable":
            raise ValueError("Only an applicable category can be explored: " + category)
        if applicability == "applicable":
            progress = "explored" if category in explored else "unexplored"
        else:
            progress = "not_started" if applicability == "unknown" else "excluded"
        rows.append(dict(id=contract_id + ":" + category, contractId=contract_id, category=category,
                         profileId=profile_id, snapshot=snapshot, applicability=applicability,
                         progress=progress, sourceAnchors=anchors))
    return rows


def map_obligations(candidates, obligations):
    """Attach obligation ids by explicit `orderingCategories` only; a profile mismatch never maps."""
    by_category = {}
    for ob in obligations:
        _ident(ob["id"], "obligation id")
        cats = ob.get("orderingCategories", [])
        if not isinstance(cats, list) or any(c not in CATEGORIES for c in cats):
            raise ValueError("Unknown ordering category on obligation " + ob["id"])
        for cat in cats:
            by_category.setdefault(cat, []).append(ob)
    result = []
    for row in candidates:
        ids = sorted(ob["id"] for ob in by_category.get(row["category"], [])
                     if ob.get("profileId") == row["profileId"])
        mapping = "mapped" if ids else ("not_required" if row["applicability"] == "not_applicable" else "unmapped")
        result.append(dict(row, obligationIds=ids, obligationMapping=mapping))
    return result


def summarize(candidates):
    """Separate counts; unexplored, unknown and excluded are never merged."""
    count = lambda pred: sum(1 for r in candidates if pred(r))
    return dict(total=len(candidates),
                unexplored=count(lambda r: r["progress"] == "unexplored"),
                explored=count(lambda r: r["progress"] == "explored"),
                notApplicable=count(lambda r: r["applicability"] == "not_applicable"),
                unknown=count(lambda r: r["applicability"] == "unknown"),
                unmappedObligations=count(lambda r: r.get("obligationMapping") == "unmapped"),
                complete=bool(candidates) and all(
                    r["progress"] in ("explored", "excluded") and r.get("obligationMapping") != "unmapped"
                    for r in candidates))


def stale_candidates(candidates, profile_id, snapshot):
    """Candidates registered under another profile or snapshot no longer count as current."""
    return sorted(r["id"] for r in candidates if r["profileId"] != profile_id or r["snapshot"] != snapshot)
