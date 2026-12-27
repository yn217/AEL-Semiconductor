"""Export compact, separate normal and fault evidence from the evaluation gold tests.

These controls exercise the independent Python oracles. RTL simulation remains
the responsibility of the corresponding *_rtl.py tests.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.dir08_path_map import current_path, move_map


def load_test(name):
    path = ROOT / current_path('tests/' + name + '.py', move_map())
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def axi_controls():
    t = load_test('test_axi_write_arbiter_oracle')
    normal = t.run(t.GOLD)
    faults = {}
    for name, (trace, _, _) in t.FAULTS.items():
        failures = [r for r in t.run(trace).results if r['status'] == 'fail']
        faults[name] = failures[0] if failures else None
    return dict(checks=len(normal.results), failures=[r for r in normal.results if r['status'] == 'fail'],
                environmentViolations=normal.violations), faults


def noc_controls():
    t = load_test('test_noc_credit_oracle')
    normal = [t.orc.check(t.orc.random_trace(seed, resets=(200,))) for seed in t.SEEDS]
    faults = {}
    for name in t.FAULTS:
        for seed in t.SEEDS:
            errors = t.orc.check(t.orc.random_trace(seed, fault=name, ret_prob=0.15)).errors
            if errors:
                faults[name] = dict(seed=seed, firstFailure=errors[0])
                break
        else:
            faults[name] = None
    return dict(seeds=len(normal), accepted=sum(o.accepted for o in normal),
                failures=[e for o in normal for e in o.errors],
                environmentViolations=[e for o in normal for e in o.env_violations]), faults


def mshr_controls():
    t = load_test('test_l2_mshr_oracle')
    normal = t.run()
    faults = {}
    for name in t.FAULTS:
        failures = [r for r in t.run(name) if r['status'] == 'fail']
        faults[name] = failures[0] if failures else None
    return dict(checks=len(normal), failures=[r for r in normal if r['status'] == 'fail']), faults


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for name, run in (('axi-write-arbiter', axi_controls), ('noc-credit', noc_controls), ('l2-mshr', mshr_controls)):
        normal, faults = run()
        if normal['failures'] or normal.get('environmentViolations') or not all(faults.values()):
            raise RuntimeError(f'{name} oracle controls failed')
        for kind, data in (('normal', normal), ('fault', faults)):
            path = args.output / f'{name}-{kind}.json'
            path.write_text(json.dumps(dict(scope='python_oracle_controls', **{kind: data}),
                                       ensure_ascii=False, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
