"""Connect SEC-010 budget manifests to SEC-009 task planning."""
import json
import math

import ai_task_planner as planner
import token_budget as budget

DEFAULT_PROFILE = dict(profileId='UNVERIFIED-LOCAL', revision=1, contextLimit=16000, outputLimit=4000,
                       inputLimit=None, reasoningAccounting='HIDDEN', status='UNVERIFIED')
DEFAULT_RESERVES = dict(system=500, instruction=500, schema=300, tool=100, safety=500,
                        reasoning=500, outputPerObligation=250, instructionPerPerspective=100)


def settings(profile=None, limits=None, reserves=None, correction=None, policy_revision=1):
    profile = dict(profile or DEFAULT_PROFILE)
    budget.validate_profile(profile)
    reserves = dict(DEFAULT_RESERVES, **(reserves or {}))
    if set(reserves) != set(DEFAULT_RESERVES) or any(type(v) is not int or v < 0 for v in reserves.values()):
        raise ValueError('invalid token reserves')
    if limits and set(limits) - set(budget.WORKLOADS):
        raise ValueError('unknown workload quality limit')
    if type(policy_revision) is not int or policy_revision < 1:
        raise ValueError('invalid budget policy revision')
    if correction is not None and (not isinstance(correction, dict) or correction.get('approved') is not True or
            not correction.get('approver') or correction.get('kind') != 'CORRECTION_CANDIDATE' or
            any(type(correction.get(k)) not in (int, float) or not math.isfinite(correction[k]) or correction[k] < 1
                for k in ('input', 'output'))):
        raise ValueError('approved correction factors >= 1 required')
    policies = budget.WorkloadPolicies(limits)
    eff = budget.effective_profile(profile)
    reasoning = reserves['reasoning']
    fo = (correction or {}).get('output', 1)
    output = eff['outputLimit'] - (math.ceil(reasoning * fo) if profile['reasoningAccounting'] == 'IN_OUTPUT' else 0)
    context = min(eff['contextLimit'], eff.get('inputLimit') or eff['contextLimit'])
    if output < 1:
        raise ValueError('reasoning reserve exceeds output limit')
    fixed = sum(reserves[k] for k in ('system', 'instruction', 'schema', 'tool'))
    fi, fo = (correction or {}).get('input', 1), (correction or {}).get('output', 1)
    quality = min(p.limit for p in policies.policies.values())
    return dict(profile=profile, limits={w: p.limit for w, p in policies.policies.items()},
                reserves=reserves, correction=correction, policyRevision=policy_revision,
                plannerModel=dict(contextLimit=context, outputLimit=output),
                plannerPolicy=dict(maxPrimaryTokens=max(1, quality), instructionBaseTokens=max(1, math.ceil(fixed * fi)),
                    instructionPerPerspectiveTokens=max(1, math.ceil(reserves['instructionPerPerspective'] * fi)),
                    outputTokensPerObligation=max(1, math.ceil(reserves['outputPerObligation'] * fo)),
                    safetyTokens=max(1, math.ceil((reserves['safety'] + reasoning) * max(1, fo)))))


def planner_options(policy, model, config):
    bp = config['plannerPolicy']
    policy = dict(policy or {})
    policy['maxPrimaryTokens'] = min(policy.get('maxPrimaryTokens', bp['maxPrimaryTokens']), bp['maxPrimaryTokens'])
    for key in ('instructionBaseTokens', 'instructionPerPerspectiveTokens', 'outputTokensPerObligation', 'safetyTokens'):
        policy[key] = max(policy.get(key, bp[key]), bp[key])
    if model and any(type(v) is not int or v < 1 for v in model.values()):
        raise ValueError('invalid planner model limit')
    return policy, {k: min((model or {}).get(k, v), v) for k, v in config['plannerModel'].items()}


def workload(task, occurrences):
    kinds = {occurrences.get(e['occurrenceId'], {}).get('elementType') for e in task['primary']}
    for kind, label in (('FIGURE', 'TIMING_DIAGRAM'), ('TABLE_CELL', 'TRUTH_TABLE'),
                        ('TABLE_ROW', 'TRUTH_TABLE'), ('CODE_BLOCK', 'CODE'), ('EQUATION', 'DENSE_CONDITION')):
        if kind in kinds:
            return label
    return 'CROSS_REFERENCE' if task['supplementary'] else 'SIMPLE_TEXT'


def attach(plan, occurrences, config):
    policies = budget.WorkloadPolicies(config['limits'])
    reserve = config['reserves']
    for task in plan['tasks']:
        if task['status'] == 'SUPERSEDED':
            continue
        base = task.get('budgetBaseInputDigest', task['inputDigest'])
        task['budgetBaseInputDigest'] = base
        b = task['budget']
        perspectives = len({e['perspectiveId'] for e in task['primary']})
        accounting = config['profile']['reasoningAccounting']
        correction = config.get('correction') or {}
        fo = correction.get('output', 1)
        out = math.ceil(b['outputTokensReserve'] / fo) + (reserve['reasoning'] if accounting == 'IN_OUTPUT' else 0)
        primary_ids = {e['occurrenceId'] for e in task['primary']}
        context_ids = {e['occurrenceId'] for e in task['supplementary'] if e.get('status', 'AVAILABLE') == 'AVAILABLE'}
        def raw_total(ids, fallback):
            if not all('rawTokens' in occurrences.get(oid, {}) for oid in ids):
                return fallback
            return sum(occurrences[oid]['rawTokens'] for oid in ids)
        estimates = dict(system=reserve['system'], instruction=reserve['instruction'] +
            reserve['instructionPerPerspective'] * perspectives, schema=reserve['schema'], tool=reserve['tool'],
            primary=raw_total(primary_ids, b['primaryTokensEstimate']),
            context=raw_total(context_ids, b['supplementaryTokensEstimate']), output=out,
            reasoning=reserve['reasoning'] if accounting != 'IN_OUTPUT' else None, safety=reserve['safety'])
        work = workload(task, occurrences)
        manifest = budget.plan_manifest(config['profile'], task['taskId'], work, estimates, policies,
                                        correction=config.get('correction'))
        manifest['policyRevision'] = config['policyRevision']
        manifest['estimateMethod'] = 'FORMAT_ESTIMATE_WITH_RESERVE'
        manifest['reasoningReserveAssumption'] = accounting == 'HIDDEN'
        task['budgetManifest'] = manifest
        if (manifest['status'] != 'ESTIMATED' or 'RESPLIT_REQUIRED' in manifest['diagnostics']) and task['status'] == 'PLANNED':
            task['status'], task['blockReason'] = 'BLOCKED', 'TOKEN_BUDGET_EXCEEDED'
        task['inputDigest'] = planner.digest([base, manifest])
    plan['summary'] = planner._summary(plan['tasks'])
    plan['planDigest'] = planner.digest({k: v for k, v in plan.items() if k != 'planDigest'})
 
class PolicyStore:
    """Local immutable policy revisions and explicitly reviewed proposals."""

    def __init__(self, path):
        import sqlite3
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS revisions (
                revision INTEGER PRIMARY KEY, body TEXT NOT NULL, actor TEXT NOT NULL, reason TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS proposals (
                id TEXT PRIMARY KEY, base INTEGER NOT NULL, body TEXT NOT NULL, state TEXT NOT NULL);
        """)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO revisions VALUES (1,?,?,?)",
                            (json.dumps(dict(profile=DEFAULT_PROFILE, limits=settings()['limits'],
                                             reserves=DEFAULT_RESERVES, correction=None)), 'system', 'initial'))

    def close(self):
        self.db.close()

    def current(self, revision=None):
        row = self.db.execute("SELECT revision,body FROM revisions " +
            ("ORDER BY revision DESC LIMIT 1" if revision is None else "WHERE revision=?"),
            () if revision is None else (revision,)).fetchone()
        if not row:
            raise ValueError('policy revision not found')
        return row[0], json.loads(row[1])

    def propose(self, evidence, reviewer=None):
        revision, config = self.current()
        policies = budget.WorkloadPolicies(config['limits'], floor=budget.SEARCH_RANGE[0])
        stats = budget.RunStats()
        for run in evidence.get('runs', []):
            stats.record(run)
        for ev in evidence.get('evaluations', []):
            policies.attach_evaluation(ev['workload'], ev['size'], ev['fixtureId'], ev['recall'],
                                       ev['precision'], ev['mutationDetection'], ev['fingerprint'])
        fingerprint = evidence['fingerprint']
        profile = config['profile']
        # Evidence must match the exact model profile revision.
        stats.runs = [r for r in stats.runs if r['profileRevision'] == profile['revision']]
        proposals = {}
        for w in budget.WORKLOADS:
            p = policies.propose(w, stats, profile['profileId'], fingerprint, bool(reviewer))
            if p['action'] == 'GROW':
                a, b = p['comparison']['current'], p['comparison']['proposed']
                if a['fixtureId'] != b['fixtureId'] or any(b[k] < a[k] for k in
                        ('recall', 'precision', 'mutationDetection')):
                    p = dict(action='KEEP', limit=config['limits'][w], reason='QUALITY_REGRESSION')
            proposals[w] = p
        correction = budget.calibrate([m for m in evidence.get('manifests', [])
            if m['basis']['profileDigest'] == budget.profile_digest(budget.effective_profile(profile))],
            profile['revision'])
        body = dict(base=revision, proposals=proposals, correction=correction, evidence=evidence,
                    independentReviewer=reviewer)
        ident = planner.digest(body)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO proposals VALUES (?,?,?,?)",
                            (ident, revision, json.dumps(body, ensure_ascii=False), 'PENDING'))
        return dict(id=ident, base=revision, proposals=proposals, correction=correction)

    def approve(self, ident, actor, reason):
        if not actor or not reason:
            raise ValueError('actor and reason required')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            revision, config = self.current()
            row = self.db.execute("SELECT base,body,state FROM proposals WHERE id=?", (ident,)).fetchone()
            if not row or row[0] != revision or row[2] != 'PENDING':
                raise ValueError('proposal is missing, stale or already reviewed')
            body = json.loads(row[1])
            if body.get('replacement'):
                config = body['replacement']
            for w, p in body['proposals'].items():
                config['limits'][w] = p['limit']
            correction = body.get('correction')
            if correction and any(correction['samples'].values()):
                config['correction'] = budget.approve_correction(correction, actor)
            settings(config['profile'], config['limits'], config['reserves'], config['correction'], revision + 1)
            self.db.execute("INSERT INTO revisions VALUES (?,?,?,?)",
                            (revision + 1, json.dumps(config, ensure_ascii=False), actor, reason))
            self.db.execute("UPDATE proposals SET state='APPROVED' WHERE id=?", (ident,))
        return revision + 1

    def propose_profile(self, replacement):
        revision, _ = self.current()
        if set(replacement) - {'profile', 'limits', 'reserves'} or 'profile' not in replacement:
            raise ValueError('profile configuration required')
        cfg = settings(replacement['profile'], replacement.get('limits'), replacement.get('reserves'))
        body = dict(base=revision, proposals={}, replacement=dict(profile=cfg['profile'], limits=cfg['limits'],
                    reserves=cfg['reserves'], correction=None))
        ident = planner.digest(body)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO proposals VALUES (?,?,?,?)",
                            (ident, revision, json.dumps(body, ensure_ascii=False), 'PENDING'))
        return dict(id=ident, base=revision, replacement=body['replacement'])

    def rollback(self, target, actor, reason):
        if not actor or not reason:
            raise ValueError('actor and reason required')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            revision, _ = self.current()
            _, config = self.current(target)
            self.db.execute("INSERT INTO revisions VALUES (?,?,?,?)",
                            (revision + 1, json.dumps(config, ensure_ascii=False), actor, 'rollback r%d: %s' % (target, reason)))
        return revision + 1


def main():
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', required=True)
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('show')
    q = sub.add_parser('propose')
    q.add_argument('evidence')
    q.add_argument('--independent-reviewer')
    q = sub.add_parser('propose-profile')
    q.add_argument('configuration')
    q = sub.add_parser('approve')
    q.add_argument('id')
    q.add_argument('--actor', required=True)
    q.add_argument('--reason', required=True)
    q = sub.add_parser('rollback')
    q.add_argument('revision', type=int)
    q.add_argument('--actor', required=True)
    q.add_argument('--reason', required=True)
    args = p.parse_args()
    store = PolicyStore(args.db)
    try:
        if args.command == 'show':
            result = store.current()
        elif args.command == 'propose':
            with open(args.evidence, encoding='utf-8') as f:
                result = store.propose(json.load(f), args.independent_reviewer)
        elif args.command == 'approve':
            result = store.approve(args.id, args.actor, args.reason)
        elif args.command == 'propose-profile':
            with open(args.configuration, encoding='utf-8') as f:
                result = store.propose_profile(json.load(f))
        else:
            result = store.rollback(args.revision, args.actor, args.reason)
        print(json.dumps(result, ensure_ascii=False))
    finally:
        store.close()


if __name__ == '__main__':
    main()
