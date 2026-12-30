"""SEC-036/029 honest real-data check: measures the repo's real spec files and refuses to claim 500-2000 page or Recall/Precision results it cannot support."""
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import sael  # initializes checkout compatibility imports
from run_ledger import RunLedger  # noqa: E402
import extraction_eval  # noqa: E402

MIN_PAGES = 500
TOKENS_PER_PAGE = 800  # issue simulator default; real page size is unknown, so pages are an estimate
CHARS_PER_TOKEN = 4    # rough estimate, not a tokenizer measurement


def split_elements(text):
    return [p.strip() for p in text.split('\n\n') if p.strip()]


def corpus_report(paths):
    paths = [Path(p) for p in paths]
    if not paths:
        raise ValueError('no spec files given')
    elements, per_file = [], {}
    for p in paths:
        els = split_elements(p.read_text(encoding='utf-8'))
        per_file[p.name] = len(els)
        elements += [(f'{p.stem}:{i:04d}', e) for i, e in enumerate(els)]
    tokens = sum(len(e) for _, e in elements) / CHARS_PER_TOKEN
    pages = tokens / TOKENS_PER_PAGE
    ledger = _ledger_run(elements)
    return {'files': per_file, 'elements': len(elements), 'estimatedTokens': round(tokens),
            'estimatedPages': round(pages, 2), 'scaleReached': pages >= MIN_PAGES,
            'ledger': ledger,
            'notMeasured': ['500-2000 page real spec run', 'reference resolution with real cross-document specs',
                            'independent AI review', 'real AI output truncation']}


def _ledger_run(elements):
    ids = [i for i, _ in elements]
    step = 5
    exp = {f'T{n:03d}': set(ids[n * step:(n + 1) * step]) for n in range((len(ids) + step - 1) // step)}
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / 'l.db'
        led = RunLedger(path)
        t0 = time.perf_counter()
        led.create_plan('P', 'pd', {t: {'scope_digest': 's', 'obligations': sorted(k)} for t, k in exp.items()})
        plan_s = time.perf_counter() - t0
        done = 0
        for _ in range(len(exp) // 2):
            tid, att, gen = led.lease('w', 0, 10)
            led.start(att, gen)
            ks = sorted(exp[tid])[:max(1, len(exp[tid]) // 2)]
            led.stage_result(att, {k: f'r-{k}' for k in ks})
            led.commit_result(att, gen)
            done += len(ks)
        led.close()
        led = RunLedger(path)
        t1 = time.perf_counter()
        rep = led.recover(0, exp, force=True)
        rec_s = time.perf_counter() - t1
        resub = sum(len(t['remaining']) for t in rep['tasks'].values())
        led.close()
    return {'tasks': len(exp), 'planSeconds': round(plan_s, 4), 'recoverSeconds': round(rec_s, 4),
            'problems': rep['problems'], 'committed': done, 'resubmit': resub, 'total': len(ids)}


def evaluate_real(gold_doc, extraction_doc):
    """Both inputs must declare provenance 'human' (gold) / 'ai-run' (extraction); synthetic data is rejected."""
    if gold_doc.get('provenance') != 'human':
        raise extraction_eval.EvalError('gold must have provenance "human"; synthetic gold is not accepted')
    if extraction_doc.get('provenance') != 'ai-run':
        raise extraction_eval.EvalError('extraction must have provenance "ai-run"')
    return extraction_eval.evaluate(gold_doc['gold'], extraction_doc['extracted'], extraction_doc['matches'])


if __name__ == '__main__':
    files = sorted((ROOT / 'examples').glob('*/specs/*.md'))
    print(json.dumps(corpus_report(files), ensure_ascii=False, indent=1))
