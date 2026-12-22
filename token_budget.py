"""SEC-010 token budget: model capability profile, budget check, split and policy (no AI/API)."""
import math

REASONING = ('IN_OUTPUT', 'SEPARATE', 'HIDDEN')
FIXED = ('system', 'instruction', 'context', 'schema', 'tool')
# (tokens per char, relative error bound) per format; conservative, not tokenizer output.
RATIOS = {'ENGLISH': (0.3, 0.3), 'JAPANESE': (1.0, 0.3), 'SYSTEMVERILOG': (0.4, 0.35),
          'JSON': (0.45, 0.35), 'TABLE': (0.45, 0.35), 'MATH': (0.6, 0.4)}


def _cjk(ch):
    return '　' <= ch <= '鿿' or '＀' <= ch <= '￯'


def estimate_tokens(text, kind='ENGLISH', tokenizer=None):
    """Return an estimate dict; never a char/byte count presented as exact."""
    if kind == 'IMAGE':
        return {'tokens': None, 'errorBound': None, 'method': 'PROVIDER_ESTIMATE_REQUIRED'}
    if tokenizer is not None:
        return {'tokens': tokenizer.count(text), 'errorBound': 0, 'method': 'TOKENIZER:' + tokenizer.id}
    if kind not in RATIOS:
        raise ValueError('unknown kind: %s' % kind)
    rate, err = RATIOS[kind]
    cjk = sum(1 for c in text if _cjk(c))
    tokens = math.ceil(cjk * RATIOS['JAPANESE'][0] + (len(text) - cjk) * rate)
    return {'tokens': tokens, 'errorBound': math.ceil(tokens * err), 'method': 'FORMAT_ESTIMATE:' + kind}


def validate_profile(p):
    for key in ('profileId', 'revision', 'contextLimit', 'outputLimit', 'reasoningAccounting', 'status'):
        if key not in p:
            raise ValueError('profile missing %s' % key)
    if p['reasoningAccounting'] not in REASONING:
        raise ValueError('invalid reasoningAccounting')
    for key in ('contextLimit', 'outputLimit', 'inputLimit'):
        v = p.get(key)
        if v is not None and (not isinstance(v, int) or v < 1):
            raise ValueError('invalid %s' % key)
    return p


def build_manifest(profile, task_id, workload, estimated, quality_primary_limit,
                   min_unit=0, policy_revision=1, actual_usage=None, estimate_method='FORMAT_ESTIMATE'):
    """estimated: system/instruction/context/schema/tool/primary(requested)/output/reasoning/safety.
    None means UNKNOWN and is never treated as 0."""
    validate_profile(profile)
    diag, est = [], dict(estimated)
    unknown = [k for k in FIXED + ('output', 'safety') if est.get(k) is None]
    acct = profile['reasoningAccounting']
    reasoning = 0 if acct == 'IN_OUTPUT' else est.get('reasoning')
    if reasoning is None:
        unknown.append('reasoning')
        reasoning = 0
    if profile['status'] != 'VERIFIED':
        diag.append('PROFILE_UNVERIFIED')
    manifest = {'taskId': task_id, 'profileRevision': profile['revision'], 'policyRevision': policy_revision,
                'workload': workload, 'estimated': est, 'qualityPrimaryLimit': quality_primary_limit,
                'actualUsage': actual_usage, 'estimateMethod': estimate_method, 'diagnostics': diag,
                'reasoningAccounting': acct, 'capacityResidual': None, 'inputResidual': None,
                'primaryLimit': None}
    if unknown:
        diag += ['UNKNOWN_' + k.upper() for k in unknown]
        manifest['status'] = 'UNKNOWN'
        return manifest
    fixed = sum(est[k] for k in FIXED)
    out = est['output']
    if out > profile['outputLimit']:
        diag.append('OUTPUT_RESERVE_EXCEEDS_LIMIT')
    cap = profile['contextLimit'] - (fixed + out + reasoning + est['safety'])
    inp = None if profile.get('inputLimit') is None else profile['inputLimit'] - fixed
    limits = [cap, quality_primary_limit] + ([] if inp is None else [inp])
    manifest['capacityResidual'], manifest['inputResidual'] = max(cap, 0), None if inp is None else max(inp, 0)
    manifest['primaryLimit'] = max(min(limits), 0)
    if cap < 0:
        diag.append('FIXED_BUDGET_EXCEEDS_CONTEXT')
    if inp is not None and inp < 0:
        diag.append('FIXED_BUDGET_EXCEEDS_INPUT')
    if manifest['primaryLimit'] < max(min_unit, 1):
        diag.append('PRIMARY_BELOW_MIN_UNIT')
    manifest['status'] = 'BLOCKED' if any(d in diag for d in (
        'OUTPUT_RESERVE_EXCEEDS_LIMIT', 'FIXED_BUDGET_EXCEEDS_CONTEXT', 'FIXED_BUDGET_EXCEEDS_INPUT',
        'PRIMARY_BELOW_MIN_UNIT')) else 'ESTIMATED'
    if est['primary'] is not None and manifest['status'] == 'ESTIMATED' and est['primary'] > manifest['primaryLimit']:
        diag.append('RESPLIT_REQUIRED')
    return manifest


def split_units(units, primary_limit):
    """units: [(unitId, tokens, obligations)]. Greedy in-order packing; oversize units are blocked, never dropped."""
    tasks, blocked, cur, used = [], [], [], 0
    for unit in units:
        if unit[1] > primary_limit:
            blocked.append(unit[0])
            continue
        if cur and used + unit[1] > primary_limit:
            tasks.append(cur)
            cur, used = [], 0
        cur.append(unit[0])
        used += unit[1]
    if cur:
        tasks.append(cur)
    before = set(o for u in units for o in u[2])
    by_id = {u[0]: u for u in units}
    after = set(o for t in tasks for i in t for o in by_id[i][2])
    after |= set(o for i in blocked for o in by_id[i][2])
    if before != after:
        raise AssertionError('obligation set changed by split')
    return {'tasks': tasks, 'blocked': blocked}


class SizePolicy:
    """Primary-size policy with approval, history and rollback. Growth needs independent approval."""

    def __init__(self, limit=2000, floor=500, ceiling=4000, min_samples=3):
        self.history = [{'revision': 1, 'limit': limit, 'reason': 'initial', 'from': None}]
        self.floor, self.ceiling, self.min_samples = floor, ceiling, min_samples

    @property
    def limit(self):
        return self.history[-1]['limit']

    @property
    def revision(self):
        return self.history[-1]['revision']

    def propose(self, runs, fingerprint, independent_approval=False):
        """runs: dicts truncated/missingObligations/qualityOk/fingerprint. Stale fingerprints are ignored."""
        valid = [r for r in runs if r.get('fingerprint') == fingerprint]
        if any(r.get('truncated') or r.get('missingObligations') for r in valid):
            new = max(self.floor, self.limit // 2)
            return {'action': 'SHRINK', 'limit': new, 'reason': 'truncation or missing obligations'} \
                if new < self.limit else {'action': 'KEEP', 'limit': self.limit, 'reason': 'at floor'}
        if len(valid) < self.min_samples:
            return {'action': 'KEEP', 'limit': self.limit, 'reason': 'insufficient samples'}
        if independent_approval and all(r.get('qualityOk') is True for r in valid) and self.limit < self.ceiling:
            return {'action': 'GROW', 'limit': min(self.ceiling, self.limit * 2), 'reason': 'approved quality maintained'}
        return {'action': 'KEEP', 'limit': self.limit, 'reason': 'growth not approved'}

    def apply(self, proposal, approved):
        if proposal['action'] == 'KEEP' or not approved:
            return False
        self.history.append({'revision': self.revision + 1, 'limit': proposal['limit'],
                             'reason': proposal['reason'], 'from': self.revision})
        return True

    def rollback(self):
        if len(self.history) < 2:
            raise ValueError('nothing to roll back')
        prev = self.history[-2]
        self.history.append({'revision': self.revision + 1, 'limit': prev['limit'],
                             'reason': 'rollback to r%d' % prev['revision'], 'from': self.revision})
