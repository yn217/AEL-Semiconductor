"""Summaries for the pattern catalog, using snapshot-local evidence only."""
from collections import Counter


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
