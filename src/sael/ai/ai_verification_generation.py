"""docs/81 §7.2 candidate contract and §7.3 durable generation processing (library; no model call, no Core/API wiring).

Targets are tracked per target key. A model response only completes a target when at least one
candidate passes validation; empty, partial, refused, failed and stale responses never do. Nothing
is approved here: valid candidates end in `needs_review` (human review queue). Counts are separate.
"""

from sael.project.resources import RESOURCE_ROOT
from functools import lru_cache
import json
import os
from pathlib import Path
import tempfile

from jsonschema import Draft202012Validator

BATCH_LIMIT = 5
MAX_ATTEMPTS = 3
KEY_FIELDS = ('obligationId', 'profileId', 'caseId', 'expectationId', 'viewpointVersion')
CAND_LIST = ('preconditions', 'stimulus', 'expected', 'observables', 'obligationRefs', 'profiles',
             'sourceAnchorRefs')
CHECKS = ('sideEffect', 'retention', 'conditionInversion')
ORIGINS = ('approved_spec', 'derived_candidate', 'TBD')
STATES = ('queued', 'in_flight', 'needs_input', 'needs_review', 'awaiting_independent', 'blocked', 'failed', 'stale')


class GenerationError(Exception):
    pass


ATTEMPT_FIELDS = ('modelVersion', 'promptVersion', 'inputDigest', 'outputRef', 'diagnostics')


def target_key(obligationId, profileId, viewpointVersion, caseId=None, expectationId=None):
    for name, v in (('obligationId', obligationId), ('profileId', profileId), ('viewpointVersion', viewpointVersion)):
        if not isinstance(v, str) or not v:
            raise GenerationError(f'{name} is required')
    for name, v in (('caseId', caseId), ('expectationId', expectationId)):
        if v is not None and (not isinstance(v, str) or not v):
            raise GenerationError(f'{name} must be nonempty text')
    if expectationId is not None and caseId is None:
        raise GenerationError('expectationId requires caseId')
    return json.dumps([obligationId, profileId, caseId, expectationId, viewpointVersion], ensure_ascii=False)


def _validate_target_candidate(cand, target, anchors):
    """Return a list of rejection reasons; empty means the candidate passed the format/evidence checks."""
    if not isinstance(cand, dict):
        return ['candidate is not an object']
    bad = []
    obligation, profile = json.loads(target)[:2]
    for f in CAND_LIST:
        if f == 'expected':
            continue
        if not isinstance(cand.get(f), list) or not cand[f]:
            bad.append(f'{f} missing or empty')
        elif any(not isinstance(x, str) or not x for x in cand[f]):
            bad.append(f'{f} contains an empty or non-text item')
    if not isinstance(cand.get('method'), str) or not cand.get('method'):
        bad.append('method missing')
    if not isinstance(cand.get('limitations'), list):
        bad.append('limitations missing')
    if not isinstance(cand.get('detectionRationale'), str) or not cand.get('detectionRationale'):
        bad.append('detectionRationale missing')
    origin = cand.get('expectedOrigin')
    if origin not in ORIGINS:
        bad.append('expectedOrigin invalid')
    expected = cand.get('expected')
    if origin == 'TBD':
        if expected:
            bad.append('TBD must not carry an executable expected value')
    elif origin in ORIGINS and (not isinstance(expected, list) or not expected):
        bad.append('stimulus without expected result')
    if isinstance(expected, list):
        seen = {}
        for item in expected:
            if not isinstance(item, dict):
                bad.append('expected item is not an object')
                continue
            cp = item.get('checkpoint')
            if not isinstance(cp, str) or not cp:
                bad.append('expected item without checkpoint')
            elif not isinstance(item.get('check'), str) or not item['check']:
                bad.append('expected item without check')
            elif cp in seen:
                bad.append(f'expected items share checkpoint {cp}; separate checkpoints are required')
            else:
                seen[cp] = item
    if isinstance(cand.get('obligationRefs'), list) and obligation not in cand['obligationRefs']:
        bad.append('obligationRefs does not reference the target obligation')
    if isinstance(cand.get('profiles'), list) and profile not in cand['profiles']:
        bad.append('profiles does not include the target profile')
    refs = cand.get('sourceAnchorRefs')
    if isinstance(refs, list):
        unknown = [r for r in refs if r not in anchors]
        if unknown:
            bad.append('sourceAnchorRefs not found in approved anchors: ' + ', '.join(map(str, unknown)))
    if origin == 'approved_spec' and not (isinstance(refs, list) and refs):
        bad.append('approved_spec expected needs anchors')
    return bad


class GenerationRun:
    """snapshot/profile-bound run. `keys` may be a lazy iterable; call enumerate_targets to pull more."""

    def __init__(self, snapshot, profile, keys, anchors=None, batch_limit=BATCH_LIMIT, max_attempts=MAX_ATTEMPTS):
        self.snapshot, self.profile = snapshot, profile
        self.batch_limit, self.max_attempts = batch_limit, max_attempts
        self._source = iter(keys)
        self.exhausted = False
        self.anchors = dict(anchors or {})  # targetKey -> set of approved anchor refs
        self.targets = {}
        self.candidates = {}  # targetKey -> list of accepted candidate records
        self.generated = 0
        self.superseded_by = None

    def enumerate_targets(self, limit=None):
        if self.superseded_by is not None:
            raise GenerationError('stale run requires a new snapshot-bound run')
        n = 0
        while limit is None or n < limit:
            try:
                key = next(self._source)
            except StopIteration:
                self.exhausted = True
                return n
            if json.loads(key)[1] != self.profile:
                raise GenerationError('target profile differs from run profile: ' + key)
            if key not in self.targets:
                self.targets[key] = {'state': 'queued', 'attempts': 0, 'reason': None, 'history': []}
                n += 1
        return n

    def next_batch(self, budget=None):
        if self.superseded_by is not None:
            return {'snapshot': self.snapshot, 'targets': [], 'partial': True, 'reason': 'stale snapshot'}
        limit = self.batch_limit if budget is None else min(self.batch_limit, budget)
        if limit <= 0:
            return {'snapshot': self.snapshot, 'targets': [], 'partial': True, 'reason': 'budget exhausted'}
        if sum(t['state'] == 'queued' for t in self.targets.values()) < limit and not self.exhausted:
            self.enumerate_targets(limit)
        picked = [k for k, t in self.targets.items() if t['state'] == 'queued'][:limit]
        for k in picked:
            self.targets[k]['state'] = 'in_flight'
            self.targets[k]['attempts'] += 1
        return {'snapshot': self.snapshot, 'targets': picked, 'partial': False, 'reason': None}

    def _retry(self, key, reason, terminal_state='failed'):
        t = self.targets[key]
        t['reason'] = reason
        t['history'].append(reason)
        t['state'] = 'queued' if t['attempts'] < self.max_attempts else terminal_state

    def submit(self, snapshot, responses, provenance=None):
        """responses: targetKey -> list of candidates | {'refused': reason} | {'error': reason}.
        provenance: targetKey -> {modelVersion, promptVersion, inputDigest, outputRef, diagnostics}; missing fields stay None."""
        if self.superseded_by is not None or snapshot != self.snapshot:
            raise GenerationError('stale snapshot response rejected')
        for key in responses:
            if key not in self.targets or self.targets[key]['state'] != 'in_flight':
                raise GenerationError('response for a target that is not in flight: ' + key)
        provenance = provenance or {}
        for key, t in self.targets.items():
            if t['state'] != 'in_flight':
                continue
            record = {f: None for f in ATTEMPT_FIELDS}
            record.update({f: v for f, v in provenance.get(key, {}).items() if f in ATTEMPT_FIELDS})
            t.setdefault('attemptRecords', []).append(dict(record, attempt=t['attempts']))
            if key not in responses:
                self._retry(key, 'missing from model response', 'needs_input')
                continue
            resp = responses[key]
            if isinstance(resp, dict) and ('refused' in resp or 'error' in resp):
                self._retry(key, 'refused: ' + str(resp['refused']) if 'refused' in resp else 'failed: ' + str(resp['error']))
                continue
            if not isinstance(resp, list) or not resp:
                self._retry(key, 'empty response', 'needs_input')
                continue
            good, reasons = [], []
            anchors = self.anchors.get(key, set())
            for c in resp:
                try:
                    bad = validate_candidate(c, key, anchors)
                except (TypeError, ValueError, KeyError):
                    bad = ['invalid candidate']
                if isinstance(c, dict) and c.get('expectedOrigin') == 'TBD':
                    bad = [*bad, 'TBD expectation is not executable']
                (reasons.append(bad) if bad else good.append(c))
            self.generated += len(resp)
            if not good:
                self._retry(key, 'no valid candidate: ' + '; '.join(sorted({r for b in reasons for r in b})), 'blocked')
                continue
            self.candidates[key] = [{'candidate': c, 'duplicates': [], 'independent': None} for c in good]
            t['state'], t['reason'] = 'awaiting_independent', None

    def check_duplicates(self, key, finder):
        """finder(candidate) -> list of related ids (docs/82). Duplicates are flagged; the obligation is kept."""
        for rec in self._records(key):
            rec['duplicates'] = list(finder(rec['candidate']))

    def independent_review(self, key, reviewer, generator, checker):
        """checker(candidate) -> {sideEffect, retention, conditionInversion: True|False|None}."""
        if (not isinstance(reviewer, str) or not reviewer.strip() or
                not isinstance(generator, str) or not generator.strip() or reviewer.strip() == generator.strip()):
            raise GenerationError('independent review needs distinct agent identities')
        recs = self._records(key)
        outcomes = []
        for rec in recs:
            r = checker({k: v for k, v in rec['candidate'].items() if k != 'selfEvaluation'})
            r = r if isinstance(r, dict) else {}
            res = {c: (r.get(c) if type(r.get(c)) is bool else None) for c in CHECKS}
            rec['independent'] = {'reviewer': reviewer, **res}
            outcomes.append(res)
        t = self.targets[key]
        if any(v is False for o in outcomes for v in o.values()) and all(
                any(v is False for v in o.values()) for o in outcomes):
            self._retry(key, 'independent review rejected all candidates', 'blocked')
        elif any(all(v is True for v in o.values()) for o in outcomes):
            t['state'], t['reason'] = 'needs_review', None
        else:
            t['reason'] = 'independent check unknown'

    def _records(self, key):
        if self.targets.get(key, {}).get('state') != 'awaiting_independent':
            raise GenerationError('target is not awaiting review steps: ' + key)
        return self.candidates[key]

    def mark_stale(self, snapshot):
        """Invalidate this frozen scope. A new run must enumerate the new snapshot's targets."""
        if not isinstance(snapshot, str) or not snapshot or snapshot == self.snapshot:
            raise GenerationError('a different snapshot is required')
        self.superseded_by = snapshot
        for t in self.targets.values():
            t.update(state='stale', reason='stale snapshot')

    def counts(self):
        by = {s: 0 for s in STATES}
        for t in self.targets.values():
            by[t['state']] += 1
        done = by['needs_review']
        return {'targetsRegistered': len(self.targets), 'enumerationComplete': self.exhausted,
                'targetsTotal': len(self.targets) if self.exhausted else None,
                'candidatesGenerated': self.generated,
                'targetsProcessed': done,
                'candidatesValid': sum(
                    1 for k, records in self.candidates.items() if self.targets[k]['state'] == 'needs_review'
                    for rec in records if rec.get('independent') and
                    all(rec['independent'].get(c) is True for c in CHECKS)),
                'humanApproved': 0, 'obligationsSatisfied': None,
                'unprocessed': len(self.targets) - done, 'byState': by,
                'partial': not self.exhausted or len(self.targets) - done > 0}

    def to_json(self):
        return json.dumps({'snapshot': self.snapshot, 'profile': self.profile, 'targets': self.targets,
                           'candidates': self.candidates, 'generated': self.generated,
                           'exhausted': self.exhausted, 'supersededBy': self.superseded_by,
                           'anchors': {k: sorted(v) for k, v in self.anchors.items()},
                           'batchLimit': self.batch_limit, 'maxAttempts': self.max_attempts},
                          ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, text, keys=(), expected_keys=None):
        """Resume a saved run. In-flight targets lost their response, so they return to queued (no target is dropped).
        `keys` supplies the remaining lazy enumeration; already registered keys are skipped.
        `expected_keys`, when given, must all be registered in the saved run or GenerationError is raised."""
        d = json.loads(text)
        if expected_keys is not None:
            lost = sorted(set(expected_keys) - set(d['targets']))
            if lost:
                raise GenerationError('saved run lost %d target(s): %s' % (len(lost), ', '.join(lost)))
        run = cls(d['snapshot'], d['profile'], keys, anchors={k: set(v) for k, v in d['anchors'].items()},
                  batch_limit=d['batchLimit'], max_attempts=d['maxAttempts'])
        run.targets, run.candidates = d['targets'], d['candidates']
        run.generated, run.exhausted = d['generated'], d['exhausted']
        run.superseded_by = d.get('supersededBy')
        for t in run.targets.values():
            if t['state'] == 'in_flight':
                t['state'], t['reason'] = 'queued', 'interrupted before response'
                t['attempts'] = max(0, t['attempts'] - 1)
        return run

    def save(self, path):
        """Atomic write so an interruption never leaves a truncated queue file."""
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(self.to_json())
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    @classmethod
    def load(cls, path, keys=()):
        with open(path, encoding='utf-8') as f:
            return cls.from_json(f.read(), keys)

# docs/81 7.2 candidate contract (request-bound candidates). Nothing here approves or
# registers a pattern, and RTL is never used to fill expectations.
SCHEMA =RESOURCE_ROOT / "contracts/schemas/ai-verification-generation-candidate.schema.json"


@lru_cache(maxsize=1)
def _validators():
    defs = json.loads(SCHEMA.read_text("utf8"))["$defs"]
    return {name: Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": defs})
            for name in ("generationRequest", "patternCandidate")}


def _schema_errors(name, value):
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
            for e in sorted(_validators()[name].iter_errors(value), key=lambda e: list(map(str, e.absolute_path)))]


def validate_request(request):
    """Return a list of problems; empty means the request is well formed."""
    errors = _schema_errors("generationRequest", request)
    if errors:
        return errors
    key = request["targetKey"]
    if ("expectationId" in key or request["expectationRefs"]) and "caseId" not in key:
        errors.append("expectation references require a caseId")
    if key["obligationId"] not in request["obligationRefs"]:
        errors.append("targetKey.obligationId is not in obligationRefs")
    if key.get("caseId") != request.get("caseRef"):
        errors.append("targetKey.caseId and caseRef differ")
    if "expectationId" in key and key["expectationId"] not in request["expectationRefs"]:
        errors.append("targetKey.expectationId is not in expectationRefs")
    return errors


def _validate_request_candidate(candidate, request):
    """Check a candidate against its request.

    Returns {"problems": [...], "status": ...}. status is "rejected" on any
    problem, "not_executable" for TBD expectations (never registrable as an
    executable expectation) and "candidate" otherwise. Nothing is approved.
    """
    problems = validate_request(request)
    if problems:
        return {"problems": ["request: " + p for p in problems], "status": "rejected"}
    problems = _schema_errors("patternCandidate", candidate)
    if not problems:
        if not set(candidate["obligationRefs"]) <= set(request["obligationRefs"]):
            problems.append("obligationRefs outside the request")
        if request["targetKey"]["obligationId"] not in candidate["obligationRefs"]:
            problems.append("target obligation missing from candidate")
        if not set(candidate["requirements"]) <= set(request["requirementRefs"]):
            problems.append("requirements outside the request")
        if request["targetKey"]["profileId"] not in candidate["profiles"]:
            problems.append("profiles do not include the target profile")
        if candidate["method"] not in request["methodCandidates"]:
            problems.append("method is not in methodCandidates")
        stimulus = {s["id"] for s in candidate["stimulus"]}
        for item in candidate["expected"]:
            if item["stimulusRef"] not in stimulus:
                problems.append(f"expected {item['id']} references unknown stimulus {item['stimulusRef']}")
            if not set(item["obligationRefs"]) <= set(candidate["obligationRefs"]):
                problems.append(f"expected {item['id']} obligationRefs outside the candidate")
        unknown = set(candidate["sourceAnchorRefs"]) - set(request["approvedSpecAnchors"])
        if unknown:
            problems.append("sourceAnchorRefs not in approvedSpecAnchors")
    if problems:
        return {"problems": problems, "status": "rejected"}
    status = "not_executable" if candidate["expectedOrigin"] == "TBD" else "candidate"
    return {"problems": [], "status": status}


def validate_candidate(candidate, target, anchors=None):
    """A targetKey string (+ approved anchors) returns a list of rejection reasons;
    a generation request dict returns {"problems": [...], "status": ...}."""
    if isinstance(target, dict):
        return _validate_request_candidate(candidate, target)
    return _validate_target_candidate(candidate, target, anchors if anchors is not None else set())


def validate_structured_candidate(candidate, target, anchors):
    """Validate the canonical pattern shape and bind it to a queued target."""
    problems = _schema_errors("patternCandidate", candidate)
    if problems:
        return problems
    obligation, profile = json.loads(target)[:2]
    if obligation not in candidate["obligationRefs"]:
        problems.append("target obligation missing")
    if profile not in candidate["profiles"]:
        problems.append("target profile missing")
    if set(candidate["sourceAnchorRefs"]) - set(anchors):
        problems.append("source anchors outside approved scope")
    for field in ("preconditions", "stimulus", "expected"):
        ids = [item["id"] for item in candidate[field]]
        if len(ids) != len(set(ids)):
            problems.append(field + " contains duplicate IDs")
    stimuli = {item["id"] for item in candidate["stimulus"]}
    for item in candidate["expected"]:
        if item["stimulusRef"] not in stimuli:
            problems.append("expected references unknown stimulus")
        if set(item["obligationRefs"]) - set(candidate["obligationRefs"]):
            problems.append("expected references an unrelated obligation")
    return problems
