"""Summaries for the pattern catalog, using snapshot-local evidence only."""
from collections import Counter

# Attention order for catalog sorting. Unknown states remain visible and
# precede PASS. An absent profile and absent checkpoints are separate cases.
STATE_ORDER = ('fail', 'blocked', 'stale', 'demo', 'multiple', 'inconclusive', 'not_run', 'pass')


def verification_sort_key(summary):
    if not summary['profileApplicable']:
        return (2, (), 0)
    counts = summary['checkpointStates']
    if not counts:
        return (1, (), summary['approvedImplementationLinks'])
    ranks = {state: index for index, state in enumerate(STATE_ORDER)}
    ordered = tuple(sorted((ranks.get(state, len(ranks)), state, -count)
                           for state, count in counts.items()))
    return (0, ordered, summary['approvedImplementationLinks'])


def summarize(index, evidence, pattern, profile, valid_traces):
    record = index.patterns[pattern]
    if profile not in record.get('profiles', []):
        return dict(profileApplicable=False, checkpointStates={}, approvedImplementationLinks=0)
    states = Counter(evidence.states.get((pattern, cp['id']), ('not_run', 0))[0]
                     for cp in record.get('expected', []))
    links = [trace for trace in index.non_implementation_links.get(pattern, ())
             if trace['relation'] == 'realized_by' and trace['reviewState'] == 'approved'
             and trace['id'] in valid_traces and profile in trace.get('scope', [])]
    return dict(profileApplicable=True, checkpointStates=dict(sorted(states.items())),
                approvedImplementationLinks=len(links))
