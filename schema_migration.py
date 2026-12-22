"""Decision rules for schema-migration abnormal handling and resume (docs/94 8.3).

Pure rules only: no file switching, journal storage or CLI. Anything the spec
does not determine is returned as 'unknown' and never as a confirmed value.
"""
from dataclasses import dataclass

STATES = ('planned', 'staged', 'validated', 'publishing', 'committed', 'rolled_back', 'failed')
TERMINAL_STATES = frozenset({'committed', 'rolled_back', 'failed'})
UNFINISHED_STATES = frozenset(STATES) - TERMINAL_STATES
_FORWARD = {'planned': 'staged', 'staged': 'validated', 'validated': 'publishing', 'publishing': 'committed'}

# Candidates only; distinct from the existing commands of docs/20.
ADDITIONAL_CANDIDATE_COMMANDS = frozenset({'migrate --dry-run'})


@dataclass(frozen=True)
class Decision:
    action: str
    read_write: bool
    reason: str


def can_transition(old, new):
    if old not in STATES or new not in STATES:
        raise ValueError('Unknown state')
    if old in TERMINAL_STATES:
        return False
    if new == 'failed':
        return True
    if new == 'rolled_back':
        return old != 'planned'
    return _FORWARD.get(old) == new


def recover(journal, current_digest):
    """Startup decision for one journal given the observed live generation digest.

    journal: dict with state, preDigest, postDigest (optional).
    Never opens a half-published version read-write.
    """
    state = journal.get('state')
    pre, post = journal.get('preDigest'), journal.get('postDigest')
    if state not in STATES:
        return Decision('unknown', False, 'unknown journal state')
    if state == 'committed':
        if post is not None and current_digest == post:
            return Decision('none', True, 'committed generation is live')
        return Decision('unknown', False, 'committed journal does not match live generation')
    if state in ('rolled_back', 'failed', 'planned', 'staged', 'validated'):
        if pre is not None and current_digest == pre:
            action = 'none' if state in TERMINAL_STATES else 'keep_old_generation'
            return Decision(action, True, 'previous generation is live')
        return Decision('unknown', False, 'live generation does not match preDigest')
    if pre is not None and current_digest == pre:
        return Decision('keep_old_generation', True, 'switch not applied; previous generation kept')
    if post is not None and current_digest == post:
        return Decision('restore_validated_generation', False, 'validated generation is live; finish journal before read-write')
    return Decision('unknown', False, 'mixed or unidentified generation; read-write refused')


def check_resume(journal, plan_digest, steps):
    """Compare a re-run against the journal; steps: [{id, inputHash, outputHash}].

    Every step in journal['completedSteps'] must match on id and both hashes.
    """
    if journal.get('planDigest') != plan_digest:
        return Decision('refuse', False, 'planDigest mismatch')
    by_id = {step.get('id'): step for step in steps}
    for done in journal.get('completedSteps', ()):
        step = by_id.get(done.get('id'))
        if step is None:
            return Decision('refuse', False, 'completed step missing from plan: %s' % done.get('id'))
        for key in ('inputHash', 'outputHash'):
            if done.get(key) is None or done.get(key) != step.get(key):
                return Decision('refuse', False, '%s mismatch: %s' % (key, done.get('id')))
    return Decision('resume', False, 'hashes match')


def check_downgrade(current_version, target_version):
    """Schema versions are integers (currently 1); forced downgrade is never allowed."""
    for value in (current_version, target_version):
        if type(value) is not int:
            return Decision('unknown', False, 'non-integer schemaVersion')
    if target_version < current_version:
        return Decision('refuse', False, 'downgrade is not allowed')
    return Decision('allow', False, 'not a downgrade')


def derived_failure_action(canonical_changed, derived_ok):
    """A derived-DB-only failure keeps canonical data and triggers re-index."""
    if derived_ok:
        return Decision('none', True, 'derived index updated')
    if canonical_changed:
        return Decision('unknown', False, 'canonical changed with derived failure; use journal recovery')
    return Decision('reindex', True, 'canonical unchanged; rebuild derived index')


def classify_command(name):
    if name in ADDITIONAL_CANDIDATE_COMMANDS:
        return 'additional_candidate'
    return 'unknown'
