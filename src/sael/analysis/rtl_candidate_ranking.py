"""STR-04 evidence-based ranking. Scores are heuristics, never probabilities."""

WEIGHTS = dict(role=25, semantics=25, dependency=20, terms=15, hierarchy=10, timing=5)
VERSION = 'STR4-weights-1'


def score(features, contradictions=()):
    """Unknown features contribute zero without renormalizing known weights."""
    if not isinstance(features, dict) or set(features) - set(WEIGHTS):
        raise ValueError('Unknown ranking feature')
    if not isinstance(contradictions, (tuple, list)):
        raise ValueError('Invalid contradiction list')
    values, total, known = {}, 0, 0
    for name, weight in WEIGHTS.items():
        feature = features.get(name)
        if feature is not None and not isinstance(feature, dict):
            raise ValueError('Invalid feature evidence')
        value = None if feature is None else feature.get('value')
        evidence = None if feature is None else feature.get('evidence')
        if value is not None:
            if type(value) not in (int, float) or value not in (0, .5, 1) or not isinstance(evidence, str) or not evidence:
                raise ValueError('Known feature requires a supported value and evidence')
            total += weight * value
            known += weight
        values[name] = dict(value=value, weight=weight, evidence=evidence)
    if any(not isinstance(c, str) or not c for c in contradictions):
        raise ValueError('Invalid contradiction')
    return dict(score=total, knownWeight=known, featureValues=values,
                contradictions=list(contradictions), rankingVersion=VERSION)


def rank(candidates):
    """Candidates supply a stable canonicalKey and independently obtained features."""
    ranked = [dict(c, **score(c.get('features', {}), c.get('contradictions', ()))) for c in candidates]
    keys = [c.get('canonicalKey') for c in ranked]
    if any(not isinstance(k, str) or not k for k in keys) or len(set(keys)) != len(keys):
        raise ValueError('Unique canonical keys required')
    return sorted(ranked, key=lambda c: (bool(c['contradictions']), -c['score'], -c['knownWeight'], c['canonicalKey']))
