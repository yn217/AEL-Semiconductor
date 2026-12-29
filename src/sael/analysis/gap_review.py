"""Candidate GapAction reducer. Review and evaluation authority come from Core.

This module never writes records or approves actions. The caller must provide a
review verifier that checks the action's exact revision, digest and authority.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
import json


class GapConflict(ValueError):
    """The action refers to a different gap revision, profile or head."""


def candidate_id(case_id, code, expectation_ids, anchor_ids):
    """Preserve the candidate identity used by existing local review journals."""
    seed = json.dumps([case_id, code, sorted(expectation_ids), sorted(anchor_ids)],
                      ensure_ascii=False, separators=(',', ':'))
    return 'GAP-' + sha256(seed.encode()).hexdigest()[:16].upper()


def next_state(pair, op):
    """Validate a transition independently of authority and evidence."""
    review, disposition = pair
    candidate = ('candidate', 'open')
    confirmed = ('confirmed', 'open')
    active = {('confirmed', d) for d in ('open', 'needs_input', 'draft_ready', 'awaiting_change', 'recheck')}
    transitions = {
        'confirm': ({candidate, ('candidate', 'needs_input')}, confirmed),
        'reject': ({candidate, ('candidate', 'needs_input')}, ('rejected', 'open')),
        'request_input': ({candidate, confirmed}, (review, 'needs_input')),
        'draft_ready': ({confirmed, ('confirmed', 'needs_input')}, ('confirmed', 'draft_ready')),
        'awaiting_change': ({confirmed, ('confirmed', 'draft_ready')}, ('confirmed', 'awaiting_change')),
        'recheck': (active, ('confirmed', 'recheck')),
        'resolve': ({('confirmed', 'recheck')}, ('confirmed', 'resolved')),
        'accept_risk': (active, ('confirmed', 'accepted_risk')),
        'reopen': ({('confirmed', 'resolved'), ('confirmed', 'accepted_risk'), ('rejected', 'open')},
                   candidate if review == 'rejected' else confirmed),
    }
    if op not in transitions or pair not in transitions[op][0]:
        raise ValueError('Invalid gap transition')
    return transitions[op][1]


@dataclass(frozen=True)
class GapState:
    gap_id: str
    revision: int
    digest: str
    profile: str
    target_refs: tuple = ()
    inspected_units: tuple = ()
    missing_units: tuple = ()
    review: str = "candidate"
    disposition: str = "open"
    head: str | None = None
    history: tuple = ()
    recheck_snapshot: str | None = None
    recheck_digest: str | None = None


LABELS = {
    "missing_candidate": "根拠なし・欠落疑い（未定義の確定ではない）",
    "conflict_candidate": "矛盾疑い（要確認）",
    "ambiguous": "解釈が複数（要確認）",
    "incomplete_search": "探索未完了（未判定）",
}


def register_implicit_candidates(probes, rules, inspected_refs, searched_version, profile):
    """Run implicit_gap and return (candidate GapStates, unjudged findings, all findings).

    States are candidate/open and never confirmed; confirmation still needs gap_review.apply_action.
    Persistence is the caller's job. Defined probes yield no state; incomplete_search is
    returned apart because it is unjudged, not a candidate.
    """
    import implicit_gap
    result = implicit_gap.register(probes, rules, inspected_refs, searched_version)
    states, unjudged = [], []
    for probe, finding in zip(probes, result["findings"]):
        if finding["classification"] == "incomplete_search":
            unjudged.append(finding)
        elif finding in result["candidates"]:
            ref = finding["probeRef"]
            states.append(GapState(
                gap_id="GAP-" + ref[:16].upper(), revision=1, digest=ref, profile=profile,
                target_refs=(probe["targetKey"] + ":" + probe["observableRef"],),
                inspected_units=tuple(sorted(set(probe["requiredSourceRefs"]) - set(finding["missingUnits"]))),
                missing_units=tuple(finding["missingUnits"])))
    return states, unjudged, result["findings"]


def implicit_gap_lines(findings):
    """Display lines for non-defined findings; no number or specification is asserted."""
    return [f"{f['probeRef'][:16]} [{f['classification']}] {LABELS[f['classification']]}"
            for f in findings if f["classification"] in LABELS]


def current_view(state, revision, digest, profile):
    if (state.revision, state.digest, state.profile) != (revision, digest, profile):
        return replace(state, review="stale")
    return state


def apply_action(state, action, *, verify_review, references, snapshot_id, rechecks, basis=None):
    """Return (state, applied). rechecks are independently verified Core results.

    references maps resolved IDs to kinds. rechecks maps evaluation digests to
    (snapshot ID, profile ID, gap digest, diagnostic_present). Pending actions
    never advance the head. basis is the source_completeness.approval_basis result; confirm requires it and
    a fetched, confirmed specification unit (RTL-only or unfetched evidence cannot confirm). Callers must serialize/CAS persistent writes.
    """
    if (action['gapRef'], action['gapRevision'], action['gapDigest'], action['profileId'],
        action['previousActionId']) != (state.gap_id, state.revision, state.digest, state.profile, state.head):
        raise GapConflict("Gap revision, digest, profile or head changed")
    if state.review == 'stale' or action['id'] in state.history:
        raise GapConflict("Stale or repeated action")
    if not action['reason'].strip():
        raise ValueError("Reason required")
    # The verifier must attest the exact action and, where material is missing,
    # that the reviewer acknowledged the limited search scope.
    limited_scope = action['action'] == 'confirm' and bool(state.missing_units)
    if verify_review(action, limited_scope_required=limited_scope) is not True:
        return state, False
    refs = action['relatedRefs']
    if any(ref not in references for ref in refs):
        raise ValueError("Unresolved action reference")
    op = action['action']
    review, disposition = next_state((state.review, state.disposition), op)
    if op == 'confirm' and basis is None:
        raise ValueError("Specification basis required: none given")
    if op == 'confirm' and basis.get('approvable') is not True:
        raise ValueError("Specification basis required: " + str(basis.get('reason')))
    if op == 'confirm' and (not state.target_refs or not state.inspected_units):
        raise ValueError("Target and inspected scope required")
    if op in ('reject', 'request_input', 'awaiting_change') and not refs:
        raise ValueError("Related evidence or scope required")
    if op == 'reject' and not any(references[r] == 'Anchor' for r in refs):
        raise ValueError("Counterevidence source anchor required")
    if op == 'draft_ready' and not any(references[r] in ('Proposal', 'LocalDraft') for r in refs):
        raise ValueError("Draft proposal required")
    if op in ('recheck', 'resolve'):
        digest = action['evaluationDigest']
        if (action['recheckSnapshotId'] != snapshot_id or not digest or digest not in rechecks):
            raise GapConflict("Current recheck required")
        result = rechecks[digest]
        if result[:3] != (snapshot_id, state.profile, state.digest):
            raise GapConflict("Recheck scope changed")
        if op == 'resolve' and (result[3] is not False or digest != state.recheck_digest
                                or snapshot_id != state.recheck_snapshot):
            raise ValueError("Diagnostic has not been cleared by this recheck")
    return replace(state, review=review, disposition=disposition, head=action['id'],
                   history=state.history + (action['id'],),
                   recheck_snapshot=snapshot_id if op == 'recheck' else state.recheck_snapshot,
                   recheck_digest=action['evaluationDigest'] if op == 'recheck' else state.recheck_digest), True
