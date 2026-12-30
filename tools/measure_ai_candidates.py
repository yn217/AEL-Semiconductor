"""Measure AI candidates against a fixed gold set (REM-045, docs/88 7.1-7.3).

usage: python tools/measure_ai_candidates.py --gold GOLD.json --candidates CANDS.json --source SRC.txt --out OUT.json [--manifest MANIFEST.json]
gold:       {"goldVersion", "evidenceClass", "cases": [{id, required:[key], forbidden?:[key], control?:bool}]}
candidates: {"run": {id, targetVersion, modelVersion, promptVersion, unsupportedScope, artifactKind},
             "cases": [{id, status: ok|not_run|failed, unprocessed?: [key],
                        candidates: [{key, anchor, sourceDigest}]}]}
source:     the text the candidates were generated from; anchors and digests are checked against it here.
Gold cases without a candidate result are not_run (undetermined), never dropped from the denominator.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
import ai_quality_regression as q
import ai_candidate_quality as acq
from sael.source.model_loader import validate_ai_quality

RUN_FIELDS = ('id', 'targetVersion', 'modelVersion', 'promptVersion', 'unsupportedScope', 'artifactKind')


def repro_command(args):
    parts = ['python', 'tools/measure_ai_candidates.py', '--gold', args.gold, '--candidates', args.candidates,
             '--source', args.source, '--out', args.out]
    if args.manifest:
        parts += ['--manifest', args.manifest]
    if args.input_pack:
        parts += ['--input-pack', args.input_pack]
    return ' '.join(str(p) for p in parts)


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def _index(items, label):
    by_id = {}
    for item in items:
        cid = item.get('id')
        if not cid:
            raise ValueError(f'{label} case without id')
        if cid in by_id:
            raise ValueError(f'duplicate {label} case id: {cid}')
        by_id[cid] = item
    return by_id


def _bind(cand, source_text, source_digest):
    return dict(cand, provenance=acq.verify_provenance(cand, source_text, source_digest))


def merge(gold, candidates, source_text, source_digest):
    gold_by_id = _index(gold['cases'], 'gold')
    result_by_id = _index(candidates['cases'], 'candidate')
    unknown = sorted(set(result_by_id) - set(gold_by_id))
    if unknown:
        raise ValueError(f'candidate result for unknown gold case: {unknown}')
    cases = []
    for cid, g in gold_by_id.items():
        r = result_by_id.get(cid, {})
        bound = [_bind(c, source_text, source_digest) for c in r.get('candidates', [])]
        cases.append(dict(g, status=r.get('status', 'not_run'), candidates=bound,
                          unprocessed=r.get('unprocessed', [])))
    return cases


def load_gold(raw):
    """Accept a GoldSet (contracts/schemas) or the flat measurement form. Returns (flat gold, disagreements)."""
    if raw.get('kind') != 'GoldSet':
        return raw, None
    flat = dict(goldVersion=raw['version'], evidenceClass='goldset:' + raw['split'],
                cases=q.gold_set_to_measure_cases(raw))
    validate_ai_quality(raw)
    return flat, q.disagreement_summary(raw)


def _gold_needles(gold, raw):
    ids = [c['id'] for c in gold['cases']]
    keys = [k for c in gold['cases'] for k in c.get('required', []) + c.get('forbidden', [])]
    return dict(goldIds=sorted(set(ids + keys)), goldDigest=_digest(raw))


def role_measurement(raw_gold, candidates, source_text, source_digest):
    """Measure structured GoldSet roles separately from key-based accuracy."""
    if raw_gold.get('kind') != 'GoldSet':
        return None
    gold = [dict(id=c['id'], required=[dict(id=a['anchorRef'], role=a['role'])
                                       for a in c['requiredAnchors']],
                 control=c['normalControl'], undefinedExpected=c['label'] == 'undefined')
            for c in raw_gold['cases']]
    results = [dict(caseId=c['id'], status={'ok': 'ok', 'partial': 'partial',
                                            'failed': 'failed'}.get(c.get('status'), 'unprocessed'),
                    candidates=[dict(anchor=x.get('key'), role=x.get('role'),
                                     flaggedUndefined=x.get('flaggedUndefined', False))
                                for x in c.get('candidates', [])
                                if all(acq.verify_provenance(x, source_text, source_digest).values())])
               for c in candidates['cases']]
    return q.score(gold, results)['metrics']


def acceptance_evidence(raw_gold, leak, run):
    """Identify review prerequisites without claiming independent acceptance."""
    missing = []
    if raw_gold.get('kind') != 'GoldSet' or raw_gold.get('split') != 'evaluation':
        missing.append('evaluation_gold_set')
    reviewers = set(raw_gold.get('reviewerRefs') or [])
    authors = {c.get('authorRef') for c in raw_gold.get('cases', [])}
    if not reviewers or reviewers & authors:
        missing.append('independent_reviewer_references')
    if not isinstance(leak, dict) or leak.get('leaked') is not False:
        missing.append('clean_input_leak_check')
    if any(run.get(k) in (None, '', 'not_recorded') for k in RUN_FIELDS):
        missing.append('run_metadata')
    if raw_gold.get('kind') == 'GoldSet' and any(c.get('disagreements') for c in raw_gold['cases']):
        missing.append('reviewer_disagreements')
    return dict(status='incomplete' if missing else 'awaiting_independent_acceptance', missing=missing)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--gold', required=True, type=Path)
    ap.add_argument('--candidates', required=True, type=Path)
    ap.add_argument('--source', required=True, type=Path)
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--manifest', type=Path)
    ap.add_argument('--input-pack', type=Path, help='model input {units:[{unitId,text}]} checked for gold leakage')
    args = ap.parse_args(argv)
    raw_gold = json.loads(args.gold.read_text(encoding='utf-8'))
    gold, disagreements = load_gold(raw_gold)
    candidates = json.loads(args.candidates.read_text(encoding='utf-8'))
    source_raw = args.source.read_bytes()
    source_digest = acq.source_digest(source_raw)
    measured = q.measure_candidates(merge(gold, candidates, source_raw.decode('utf-8'), source_digest))
    evidence = gold.get('evidenceClass', 'unspecified')
    if q.is_synthetic(evidence):
        measured['verdict'] = 'NOT_RUN'
    leak = 'not_checked'
    pack_digest = 'not_recorded'
    if args.input_pack:
        pack_raw = args.input_pack.read_bytes()
        pack_digest = hashlib.sha256(pack_raw).hexdigest()
        leak = q.gold_leaks(json.loads(pack_raw.decode('utf-8')), _gold_needles(gold, raw_gold))
        if leak['leaked']:
            measured['verdict'] = 'FAIL'
    run_meta = candidates.get('run') or {}
    run = {k: run_meta.get(k, 'not_recorded') for k in RUN_FIELDS}
    if 'not_recorded' in run.values():
        measured['verdict'] = 'NOT_RUN'
    report = dict(
        goldVersion=gold.get('goldVersion'),
        evidenceClass=evidence,
        run=run,
        goldDigest=_digest(raw_gold),
        disagreements=disagreements or 'not_recorded',
        candidatesDigest=_digest(candidates),
        sourceDigest=source_digest,
        inputPackDigest=pack_digest,
        inputLeak=leak,
        roleMetrics=role_measurement(raw_gold, candidates, source_raw.decode('utf-8'), source_digest),
        acceptanceEvidence=acceptance_evidence(raw_gold, leak, run),
        reproCommand=repro_command(args),
        **measured,
    )
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(report['verdict'], 'wrote', args.out)
    if isinstance(leak, dict) and leak['leaked']:
        print('gold leaked into model input:', leak['hits'], file=sys.stderr)
        return 3
    if args.manifest:
        run = dict(candidates.get('run') or {}, inputDigest=source_digest, goldDigest=report['goldDigest'],
                   evidenceClass=evidence, reproCommand=report['reproCommand'], metrics=measured)
        try:
            q.save_measurement_manifest(args.manifest, [run])
        except ValueError as e:
            print('manifest not written:', e, file=sys.stderr)
            return 2
        print('wrote manifest', args.manifest)
    return 0


if __name__ == '__main__':
    sys.exit(main())
