"""Measure AI candidates against a fixed gold set (REM-045, docs/88 7.1-7.2).

usage: python tools/measure_ai_candidates.py --gold GOLD.json --candidates CANDS.json --out OUT.json
gold:       {"goldVersion", "evidenceClass", "cases": [{id, required:[key], forbidden?:[key], control?:bool}]}
candidates: {"cases": [{id, status: ok|not_run|failed, candidates: [{key, provenance:{anchorExists, digestMatch}}]}]}
Gold cases without a candidate result are not_run (undetermined), never dropped from the denominator.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_quality_regression as q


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


def merge(gold, candidates):
    gold_by_id = _index(gold['cases'], 'gold')
    result_by_id = _index(candidates['cases'], 'candidate')
    unknown = sorted(set(result_by_id) - set(gold_by_id))
    if unknown:
        raise ValueError(f'candidate result for unknown gold case: {unknown}')
    cases = []
    for cid, g in gold_by_id.items():
        r = result_by_id.get(cid, {})
        cases.append(dict(g, status=r.get('status', 'not_run'), candidates=r.get('candidates', [])))
    return cases


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--gold', required=True, type=Path)
    ap.add_argument('--candidates', required=True, type=Path)
    ap.add_argument('--out', required=True, type=Path)
    args = ap.parse_args(argv)
    gold = json.loads(args.gold.read_text(encoding='utf-8'))
    candidates = json.loads(args.candidates.read_text(encoding='utf-8'))
    measured = q.measure_candidates(merge(gold, candidates))
    report = dict(
        goldVersion=gold.get('goldVersion'),
        evidenceClass=gold.get('evidenceClass', 'unspecified'),
        goldDigest=_digest(gold),
        candidatesDigest=_digest(candidates),
        reproCommand='python tools/measure_ai_candidates.py --gold %s --candidates %s --out %s'
                     % (args.gold, args.candidates, args.out),
        **measured,
    )
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(report['verdict'], 'wrote', args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
