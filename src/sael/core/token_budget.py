"""SEC-010 token budget: model capability profile, budget check, split and policy (no AI/API)."""
import hashlib
import json
import math
import sqlite3

REASONING = ('IN_OUTPUT', 'SEPARATE', 'HIDDEN')
FIXED = ('system', 'instruction', 'context', 'schema', 'tool')
PROFILE_STATUS = ('VERIFIED', 'UNVERIFIED')
PROFILE_INFO = ('provider', 'model', 'version', 'client', 'tokenizerId', 'historyCompression',
                'supportsImages', 'verifiedAt')
VERIFIED_REQUIRES = ('provider', 'model', 'version', 'client', 'historyCompression', 'supportsImages', 'verifiedAt')
# Candidate factor (not in the spec): unverified profiles use this share of their stated limits.
UNVERIFIED_FACTOR = 0.5
WORKLOADS = ('SIMPLE_TEXT', 'DENSE_CONDITION', 'TRUTH_TABLE', 'TIMING_DIAGRAM', 'FSM', 'CODE',
             'CROSS_REFERENCE', 'INDEPENDENT_REVIEW')
SEARCH_RANGE = (1000, 4000)
COMPARE_SIZES = (500, 1000, 2000, 4000)
USAGE_KEYS = ('inputTokens', 'cachedInputTokens', 'outputTokens', 'reasoningTokens')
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
        if getattr(tokenizer, 'external', False) and not getattr(tokenizer, 'approved', False):
            raise PermissionError('unapproved external tokenizer: source text is not sent')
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
        if v is not None and (type(v) is not int or v < 1):
            raise ValueError('invalid %s' % key)
    if p['contextLimit'] is None or p['outputLimit'] is None:
        raise ValueError('context and output limits must be known')
    if p['status'] not in PROFILE_STATUS:
        raise ValueError('invalid status')
    for key in ('provider', 'model', 'version', 'client', 'tokenizerId', 'historyCompression', 'verifiedAt'):
        if p.get(key) is not None and not isinstance(p[key], str):
            raise ValueError('invalid %s' % key)
    if p.get('supportsImages') is not None and not isinstance(p['supportsImages'], bool):
        raise ValueError('invalid supportsImages')
    if p['status'] == 'VERIFIED':
        missing = [k for k in VERIFIED_REQUIRES if p.get(k) is None]
        if missing:
            raise ValueError('verified profile missing %s' % ', '.join(missing))
    return p


def profile_digest(p):
    body = {k: p.get(k) for k in ('profileId', 'contextLimit', 'inputLimit', 'outputLimit',
                                  'reasoningAccounting', 'status') + PROFILE_INFO}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode('utf-8')).hexdigest()[:16]


def effective_profile(p):
    """Unverified profiles get reduced limits; unknown image support is treated as unsupported."""
    validate_profile(p)
    eff = dict(p)
    if p['status'] != 'VERIFIED':
        for key in ('contextLimit', 'outputLimit', 'inputLimit'):
            if p.get(key) is not None:
                eff[key] = max(1, int(p[key] * UNVERIFIED_FACTOR))
        eff['supportsImages'] = False
        eff['conservative'] = True
    return eff


def _scaled(est, correction):
    fi, fo = (correction or {}).get('input', 1.0), (correction or {}).get('output', 1.0)
    out = {}
    for k, v in est.items():
        f = fi if k in FIXED + ('primary',) else fo if k in ('output', 'reasoning') else 1.0
        out[k] = v if v is None else math.ceil(v * f)
    return out


def build_manifest(profile, task_id, workload, estimated, quality_primary_limit,
                   min_unit=0, policy_revision=1, actual_usage=None, estimate_method='FORMAT_ESTIMATE',
                   correction=None):
    """estimated: system/instruction/context/schema/tool/primary(requested)/output/reasoning/safety.
    None means UNKNOWN and is never treated as 0. correction: an approved calibrate() candidate."""
    validate_profile(profile)
    if correction is not None and correction.get('approved') is not True:
        raise ValueError('correction candidate is not approved')
    for key in FIXED + ('primary', 'output', 'reasoning', 'safety'):
        value = estimated.get(key)
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError('invalid estimate: ' + key)
    if type(quality_primary_limit) is not int or quality_primary_limit < 0 \
            or type(min_unit) is not int or min_unit < 0:
        raise ValueError('invalid quality limit or minimum unit')
    for key in ('input', 'output'):
        factor = (correction or {}).get(key, 1.0)
        if type(factor) not in (int, float) or not math.isfinite(factor) or factor < 1:
            raise ValueError('invalid correction factor: ' + key)
    base = dict(estimated)
    diag, est = [], _scaled(base, correction)
    unknown = [k for k in FIXED + ('primary', 'output', 'safety') if est.get(k) is None]
    acct = profile['reasoningAccounting']
    reasoning = 0 if acct == 'IN_OUTPUT' else est.get('reasoning')
    if reasoning is None:
        unknown.append('reasoning')
        reasoning = 0
    if profile['status'] != 'VERIFIED':
        diag.append('PROFILE_UNVERIFIED')
    diag += ['PROFILE_FIELD_UNKNOWN:' + k for k in PROFILE_INFO if profile.get(k) is None]
    manifest = {'taskId': task_id, 'profileRevision': profile['revision'], 'policyRevision': policy_revision,
                'workload': workload, 'estimated': est, 'baseEstimated': base,
                'qualityPrimaryLimit': quality_primary_limit, 'minUnit': min_unit,
                'actualUsage': actual_usage, 'estimateMethod': estimate_method, 'diagnostics': diag,
                'reasoningAccounting': acct, 'capacityResidual': None, 'inputResidual': None,
                'primaryLimit': None, 'correction': correction,
                'basis': {'profileId': profile['profileId'], 'profileRevision': profile['revision'],
                          'profileDigest': profile_digest(profile), 'contextLimit': profile['contextLimit'],
                          'inputLimit': profile.get('inputLimit'), 'outputLimit': profile['outputLimit'],
                          'reserve': None}}
    if unknown:
        diag += ['UNKNOWN_' + k.upper() for k in unknown]
        manifest['status'] = 'UNKNOWN'
        return manifest
    fixed = sum(est[k] for k in FIXED)
    out = est['output']
    if out > profile['outputLimit']:
        diag.append('OUTPUT_RESERVE_EXCEEDS_LIMIT')
    manifest['basis']['reserve'] = out + reasoning + est['safety']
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
    if type(primary_limit) is not int or primary_limit < 0:
        raise ValueError('primary_limit must be a non-negative integer')
    # Materialize once: callers may supply a generator, and duplicate unit IDs
    # would otherwise overwrite obligations in the conservation check.
    units = [(uid, tokens, tuple(obligations)) for uid, tokens, obligations in units]
    ids, obligations_seen = set(), set()
    for uid, tokens, obligations in units:
        if uid in ids or type(tokens) is not int or tokens < 0:
            raise ValueError('duplicate unit ID or invalid token count')
        ids.add(uid)
        for obligation in obligations:
            if obligation in obligations_seen:
                raise ValueError('duplicate obligation across units')
            obligations_seen.add(obligation)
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


def plan_manifest(profile, task_id, workload, estimated, policies, min_unit=0, correction=None,
                  estimate_method='FORMAT_ESTIMATE'):
    """Manifest under the workload policy; unverified profiles are reduced by effective_profile()."""
    eff = effective_profile(profile)
    manifest = build_manifest(eff, task_id, workload, estimated, policies.limit(workload), min_unit,
                              policies.policies[workload].revision, None, estimate_method, correction)
    manifest['basis']['profileDigest'] = profile_digest(profile)
    manifest['basis']['statedContextLimit'] = profile['contextLimit']
    if eff.get('conservative'):
        manifest['diagnostics'].append('CONSERVATIVE_PROFILE_APPLIED')
        manifest['basis']['conservative'] = True
    return manifest


def rebuild_manifest(old, new_profile, policies=None):
    """Re-evaluate an old manifest's estimates under a changed profile (and optionally current policy)."""
    eff = effective_profile(new_profile)
    quality = policies.limit(old['workload']) if policies else old['qualityPrimaryLimit']
    rev = policies.policies[old['workload']].revision if policies else old['policyRevision']
    new = build_manifest(eff, old['taskId'], old['workload'], old['baseEstimated'], quality, old['minUnit'],
                         rev, None, old['estimateMethod'], old['correction'])
    new['basis']['profileDigest'] = profile_digest(new_profile)
    if eff.get('conservative'):
        new['diagnostics'].append('CONSERVATIVE_PROFILE_APPLIED')
        new['basis']['conservative'] = True
    return new


def _usage_value(v, key):
    if v is not None and (type(v) is not int or v < 0):
        raise ValueError('invalid %s' % key)
    return v


def record_actual(manifest, usage, definition):
    """Return a copy with measured usage. Estimates stay separate; missing values stay None (never 0).
    definition: how the provider counts input/cached/output/reasoning (str or None = unknown)."""
    for key in ('input', 'cached', 'output', 'reasoning'):
        if key not in definition:
            raise ValueError('usage definition missing %s' % key)
    rec = {k: _usage_value(usage.get(k), k) for k in USAGE_KEYS}
    out = dict(manifest)
    out['actualUsage'] = dict(rec, kind='MEASURED', definition=dict(definition))
    return out


def _actual_input(a):
    if a['inputTokens'] is None:
        return None
    cached = a['definition']['cached']
    if cached == 'SEPARATE':
        return None if a['cachedInputTokens'] is None else a['inputTokens'] + a['cachedInputTokens']
    if cached == 'INCLUDED_IN_INPUT':
        return a['inputTokens']
    return None


def _actual_output(a, accounting):
    """Normalize provider output to the profile's accounting without guessing usage."""
    output, reasoning = a['outputTokens'], a['reasoningTokens']
    definition = a['definition']['reasoning']
    if output is None or definition not in ('IN_OUTPUT', 'SEPARATE'):
        return None
    if accounting == 'IN_OUTPUT':
        return output if definition == 'IN_OUTPUT' else None if reasoning is None else output + reasoning
    if definition == 'SEPARATE':
        return output
    if reasoning is None or reasoning > output:
        return None
    return output - reasoning


def calibrate(manifests, profile_revision=None):
    """Derive a correction candidate from measured vs base-estimated usage. Only under-estimation raises the
    factor (max observed ratio, >= 1.0); over-estimation is reported but never lowers a budget. Needs approval."""
    ratios = {'input': [], 'output': []}
    diag = []
    for m in manifests:
        a = m.get('actualUsage')
        if not a or a.get('kind') != 'MEASURED':
            diag.append({'code': 'NO_ACTUAL_USAGE', 'taskId': m['taskId']})
            continue
        if profile_revision is not None and m['profileRevision'] != profile_revision:
            diag.append({'code': 'PROFILE_REVISION_MISMATCH', 'taskId': m['taskId']})
            continue
        base = m['baseEstimated']
        parts = [base.get(k) for k in FIXED + ('primary',)]
        got = _actual_input(a)
        if got is None or any(p is None for p in parts) or sum(parts) == 0:
            diag.append({'code': 'INPUT_NOT_COMPARABLE', 'taskId': m['taskId']})
        else:
            ratios['input'].append(got / sum(parts))
        output = _actual_output(a, m['reasoningAccounting'])
        if a['outputTokens'] is None or not base.get('output'):
            diag.append({'code': 'OUTPUT_NOT_COMPARABLE', 'taskId': m['taskId']})
        elif output is None:
            diag.append({'code': 'USAGE_DEFINITION_MISMATCH', 'taskId': m['taskId']})
        else:
            ratios['output'].append(output / base['output'])
    cand = {'kind': 'CORRECTION_CANDIDATE', 'approved': False, 'diagnostics': diag,
            'samples': {k: len(v) for k, v in ratios.items()},
            'observed': {k: {'min': min(v), 'max': max(v)} for k, v in ratios.items() if v}}
    for k, v in ratios.items():
        cand[k] = max(1.0, max(v)) if v else 1.0
    return cand


def approve_correction(candidate, approver):
    if candidate.get('kind') != 'CORRECTION_CANDIDATE' or not approver:
        raise ValueError('approver and a correction candidate are required')
    return dict(candidate, approved=True, approver=approver)


class WorkloadPolicies:
    """One SizePolicy per workload class, with Golden Dataset / mutation evaluations tied to sizes."""

    def __init__(self, initial=None, **policy_kw):
        initial = initial or {}
        self.policies = {}
        for w in WORKLOADS:
            limit = initial.get(w, 2000)
            if not SEARCH_RANGE[0] <= limit <= SEARCH_RANGE[1]:
                raise ValueError('initial limit for %s outside %s' % (w, SEARCH_RANGE))
            self.policies[w] = SizePolicy(limit=limit, **policy_kw)
        self.evaluations = []

    def limit(self, workload):
        return self.policies[workload].limit

    def attach_evaluation(self, workload, size, fixture_id, recall, precision, mutation_detection, fingerprint):
        if workload not in self.policies:
            raise ValueError('unknown workload: %s' % workload)
        for name, v in (('recall', recall), ('precision', precision), ('mutation', mutation_detection)):
            if not isinstance(v, (int, float)) or not 0 <= v <= 1:
                raise ValueError('invalid %s' % name)
        self.evaluations.append({'workload': workload, 'size': size, 'fixtureId': fixture_id, 'recall': recall,
                                 'precision': precision, 'mutationDetection': mutation_detection,
                                 'fingerprint': fingerprint})

    def evaluation(self, workload, size, fingerprint):
        found = [e for e in self.evaluations if (e['workload'], e['size'], e['fingerprint']) == (workload, size, fingerprint)]
        return found[-1] if found else None

    def propose(self, workload, stats, profile_id, fingerprint, independent_approval=False):
        policy = self.policies[workload]
        runs = [r for r in stats.runs if r['profileId'] == profile_id and r['workload'] == workload
                and r['size'] == policy.limit]
        proposal = policy.propose(runs, fingerprint, independent_approval)
        if proposal['action'] == 'GROW':
            cur = self.evaluation(workload, policy.limit, fingerprint)
            new = self.evaluation(workload, proposal['limit'], fingerprint)
            if cur is None or new is None:
                return {'action': 'KEEP', 'limit': policy.limit, 'reason': 'EVALUATION_MISSING'}
            proposal['comparison'] = {'current': cur, 'proposed': new}
        return proposal

    def apply(self, workload, proposal, approved):
        policy = self.policies[workload]
        changed = policy.apply(proposal, approved)
        if changed:
            policy.history[-1]['evaluation'] = proposal.get('comparison')
        return changed


class RunStats:
    """Per profile / workload / size run statistics. Self-reported completion is not a quality signal."""

    METRICS = ('structOk', 'truncated', 'retries', 'seconds')

    def __init__(self):
        self.runs = []

    def record(self, run):
        for key in ('profileId', 'profileRevision', 'workload', 'size', 'fingerprint'):
            if run.get(key) is None:
                raise ValueError('run missing %s' % key)
        if run['workload'] not in WORKLOADS:
            raise ValueError('unknown workload: %s' % run['workload'])
        self.runs.append(dict(run))

    def aggregate(self, workload, profile_id=None, fingerprint=None):
        rows = {}
        for r in self.runs:
            if r['workload'] != workload or (profile_id and r['profileId'] != profile_id) \
                    or (fingerprint and r['fingerprint'] != fingerprint):
                continue
            rows.setdefault(r['size'], []).append(r)
        out = {}
        for size, rs in rows.items():
            def rate(pred):
                vals = [pred(r) for r in rs if pred(r) is not None]
                return None if not vals else sum(vals) / len(vals)
            out[size] = {'runs': len(rs),
                         'structOkRate': rate(lambda r: None if r.get('structOk') is None else int(bool(r['structOk']))),
                         'truncatedRate': rate(lambda r: None if r.get('truncated') is None else int(bool(r['truncated']))),
                         'missingObligationRate': rate(lambda r: None if r.get('missingObligations') is None
                                                       else int(bool(r['missingObligations']))),
                         'meanRetries': rate(lambda r: r.get('retries')),
                         'meanSeconds': rate(lambda r: r.get('seconds'))}
        return out


def comparison_table(policies, stats, workload, fingerprint, profile_id=None, sizes=COMPARE_SIZES):
    """Size vs quality rows; absent data stays None (shown as unknown), never 0."""
    agg = stats.aggregate(workload, profile_id, fingerprint)
    rows = []
    for size in sizes:
        ev = policies.evaluation(workload, size, fingerprint)
        row = {'size': size, 'recall': ev and ev['recall'], 'precision': ev and ev['precision'],
               'mutationDetection': ev and ev['mutationDetection'], 'fixtureId': ev and ev['fixtureId']}
        row.update(agg.get(size) or {'runs': 0})
        rows.append(row)
    return rows


def request_resplit(manifest):
    """SEC-009 resplit request for a manifest whose requested primary exceeds its limit."""
    if 'RESPLIT_REQUIRED' not in manifest['diagnostics']:
        return None
    return {'taskId': manifest['taskId'], 'reason': 'BUDGET_EXCEEDED', 'primaryLimit': manifest['primaryLimit'],
            'requestedPrimary': manifest['estimated']['primary']}


def resplit_in_planner(plan, request, occurrences):
    import ai_task_planner
    return ai_task_planner.resplit_task(plan, request['taskId'], request['reason'], occurrences=occurrences)


def planner_settings(profile, primary_limit):
    """model/policy for ai_task_planner.plan_tasks from the effective profile. A separate input limit is
    applied by capping the shared context at it (safe, over-conservative)."""
    eff = effective_profile(profile)
    ctx = eff['contextLimit'] if eff.get('inputLimit') is None else min(eff['contextLimit'], eff['inputLimit'])
    return {'model': {'contextLimit': ctx, 'outputLimit': eff['outputLimit']},
            'policy': {'maxPrimaryTokens': primary_limit}}


class BudgetStop(Exception):
    pass


class BudgetStore:
    """SQLite store: versioned manifests with basis, checkpoints and the unprocessed-obligation ledger."""

    def __init__(self, path=':memory:'):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS manifests(task_id TEXT, version INTEGER, status TEXT, residual INTEGER,
                basis TEXT, body TEXT, PRIMARY KEY(task_id, version));
            CREATE TABLE IF NOT EXISTS checkpoints(checkpoint_id TEXT PRIMARY KEY, task_id TEXT, reason TEXT, body TEXT);
            CREATE TABLE IF NOT EXISTS unprocessed(id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT,
                occurrence_id TEXT, perspective_id TEXT, reason TEXT, checkpoint_id TEXT, state TEXT DEFAULT 'OPEN');
        """)

    def close(self):
        self.db.close()

    def save_manifest(self, manifest, note=None):
        row = self.db.execute('SELECT MAX(version) FROM manifests WHERE task_id=?', (manifest['taskId'],)).fetchone()
        version = (row[0] or 0) + 1
        basis = dict(manifest['basis'], diagnostics=manifest['diagnostics'], note=note)
        with self.db:
            self.db.execute('INSERT INTO manifests VALUES (?,?,?,?,?,?)', (
                manifest['taskId'], version, manifest['status'], manifest['capacityResidual'],
                json.dumps(basis, sort_keys=True), json.dumps(manifest, sort_keys=True)))
        return version

    def latest(self, task_id):
        row = self.db.execute('SELECT version, body FROM manifests WHERE task_id=? ORDER BY version DESC LIMIT 1',
                              (task_id,)).fetchone()
        return None if row is None else dict(json.loads(row[1]), version=row[0])

    def history(self, task_id):
        return [dict(json.loads(b), version=v) for v, b in self.db.execute(
            'SELECT version, body FROM manifests WHERE task_id=? ORDER BY version', (task_id,))]

    def basis(self, task_id, version):
        row = self.db.execute('SELECT basis FROM manifests WHERE task_id=? AND version=?', (task_id, version)).fetchone()
        return None if row is None else json.loads(row[0])

    def task_ids(self):
        return [r[0] for r in self.db.execute('SELECT DISTINCT task_id FROM manifests ORDER BY task_id')]

    def add_unprocessed(self, task_id, obligations, reason, checkpoint_id=None):
        with self.db:
            self.db.executemany('INSERT INTO unprocessed(task_id, occurrence_id, perspective_id, reason, checkpoint_id)'
                                ' VALUES (?,?,?,?,?)', [(task_id, o[0], o[1], reason, checkpoint_id) for o in obligations])

    def open_unprocessed(self, task_id=None):
        q, args = 'SELECT task_id, occurrence_id, perspective_id, reason, checkpoint_id FROM unprocessed WHERE state=\'OPEN\'', ()
        if task_id:
            q, args = q + ' AND task_id=?', (task_id,)
        return [dict(zip(('taskId', 'occurrenceId', 'perspectiveId', 'reason', 'checkpointId'), r))
                for r in self.db.execute(q + ' ORDER BY id', args)]

    def checkpoint(self, checkpoint_id):
        row = self.db.execute('SELECT body FROM checkpoints WHERE checkpoint_id=?', (checkpoint_id,)).fetchone()
        return None if row is None else json.loads(row[0])

    def save_checkpoint(self, cp):
        with self.db:
            self.db.execute('INSERT INTO checkpoints VALUES (?,?,?,?)',
                            (cp['checkpointId'], cp['taskId'], cp['reason'], json.dumps(cp, sort_keys=True)))

    def reevaluate(self, new_profile, policies=None):
        """Rebuild the latest manifest of every task whose profile digest differs; save as a new version."""
        digest = profile_digest(new_profile)
        changes = []
        for task_id in self.task_ids():
            old = self.latest(task_id)
            if old['basis']['profileDigest'] == digest:
                continue
            new = rebuild_manifest(old, new_profile, policies)
            version = self.save_manifest(new, 'profile changed r%s -> r%s' % (
                old['basis']['profileRevision'], new_profile['revision']))
            changes.append({'taskId': task_id, 'version': version, 'oldStatus': old['status'], 'newStatus': new['status'],
                            'oldPrimaryLimit': old['primaryLimit'], 'newPrimaryLimit': new['primaryLimit'],
                            'resplit': request_resplit(new)})
        return changes

    def ledger_blocked(self, task_id, units, split_result):
        """Record obligations of units split_units() could not place (BLOCKED) in the ledger."""
        by_id = {u[0]: u for u in units}
        obs = sorted((o for i in split_result['blocked'] for o in by_id[i][2]), key=str)
        self.add_unprocessed(task_id, [o if isinstance(o, tuple) else (str(o), None) for o in obs],
                             'BLOCKED_OVERSIZE')
        return len(obs)


class RunGuard:
    """Watches growth of tool results/history during a run; stops and checkpoints before the budget is exceeded."""

    def __init__(self, store, manifest, obligations):
        if manifest['status'] != 'ESTIMATED':
            raise ValueError('manifest is not runnable: %s' % manifest['status'])
        if 'RESPLIT_REQUIRED' in manifest['diagnostics']:
            raise ValueError('manifest must be split before execution')
        est, basis = manifest['estimated'], manifest['basis']
        self.store, self.task_id, self.manifest = store, manifest['taskId'], manifest
        self.used = sum(est[k] for k in FIXED) + (est['primary'] or 0)
        self.reserve = basis['reserve']
        self.limit, self.input_limit = basis['contextLimit'], basis['inputLimit']
        self.remaining = [tuple(o) for o in obligations]
        self.completed, self.stopped, self.events = [], None, []

    def complete(self, obligation):
        o = tuple(obligation)
        if o not in self.remaining:
            raise ValueError('not a remaining obligation')
        self.remaining.remove(o)
        self.completed.append(o)

    def note_compression(self):
        """History compression never marks source text as processed."""
        self.events.append('HISTORY_COMPRESSED')

    def charge(self, tokens, source='tool'):
        """Add growth. None (unknown) is treated as a risk, not as 0. Returns False once stopped."""
        if self.stopped:
            raise BudgetStop(self.stopped['checkpointId'])
        if tokens is not None and (type(tokens) is not int or tokens < 0):
            raise ValueError('invalid tokens')
        if tokens is None:
            return self._stop('USAGE_UNKNOWN:' + source)
        self.used += tokens
        over_ctx = self.used + self.reserve > self.limit
        over_in = self.input_limit is not None and self.used > self.input_limit
        if over_ctx or over_in:
            return self._stop('BUDGET_EXCEEDED_RISK:' + source)
        return True

    def _stop(self, reason):
        cp = {'checkpointId': 'CP-%s-%d' % (self.task_id, len(self.store.db.execute(
            'SELECT 1 FROM checkpoints WHERE task_id=?', (self.task_id,)).fetchall()) + 1),
              'taskId': self.task_id, 'reason': reason, 'used': self.used, 'reserve': self.reserve,
              'limit': self.limit, 'completed': [list(o) for o in self.completed],
              'remaining': [list(o) for o in self.remaining], 'events': list(self.events)}
        self.store.save_checkpoint(cp)
        self.store.add_unprocessed(self.task_id, self.remaining, reason, cp['checkpointId'])
        self.stopped = cp
        return False
