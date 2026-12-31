"""Simulate the two Full FIFO interaction cases against independent spec vectors."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ORACLE = ROOT / 'tests/contracts/fifo-interaction-oracle.json'
RTL = ROOT / 'examples/sync_fifo/rtl/sync_fifo.sv'
UI = ROOT / 'examples/sync_fifo/analysis/interaction-preview.json'
SPEC = ROOT / 'examples/sync_fifo/specs/fifo.md'
RULES = ROOT / 'docs/34-operation-combination-workbench.md'
BENCH = ROOT / 'tests/rtl/fifo_interaction.cpp'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def fingerprints(paths):
    result = {}
    for path in paths:
        try:
            key = path.relative_to(ROOT).as_posix()
        except ValueError:
            key = str(path)
        result[key] = digest(path)
    return result


def vectors(oracle):
    """Generate stimulus only. Expected results never enter the simulator."""
    if oracle['depth'] != 8 or oracle['profile'] != 'default':
        raise ValueError('Unsupported FIFO profile')
    lines = []
    for case in oracle['cases']:
        if not re.fullmatch(r'OPC-FIFO-0[12]', case['id']):
            raise ValueError('Invalid case ID')
        for step in case['steps']:
            i = step['input']
            if not re.fullmatch(r'S[01]', step['id']) or any(
                    type(i[k]) is not int or i[k] not in (0, 1) for k in ('rst_n', 'wr_en', 'rd_en')):
                raise ValueError('Invalid step')
            lines.append('{"%s","%s",%d,%d,%d}' %
                         (case['id'], step['id'], i['rst_n'], i['wr_en'], i['rd_en']))
    return ('struct Step {const char *case_id, *step_id; int rst, wr, rd;};\n'
            'static const int FIFO_DEPTH = 8;\nstatic const Step interaction_steps[] = {\n'
            + ',\n'.join(lines) + '\n};\n')


def compare(oracle, output):
    expected = {(case['id'], step['id']): step for case in oracle['cases'] for step in case['steps']}
    observed = {}
    for line in output.splitlines():
        if not line.startswith('OBS '):
            continue
        parts = line.split()
        if len(parts) != 9:
            raise ValueError('Malformed observation')
        key = tuple(parts[1:3])
        if key not in expected or key in observed:
            raise ValueError('Unexpected or duplicate step')
        pre, wa, ra, post, valid, pointer = map(int, parts[3:])
        fields = dict(pre=dict(occupancy=pre), sample=dict(wr_accept=wa, rd_accept=ra),
                      post=dict(occupancy=post, rd_valid=valid, write_pointer_changed=pointer))
        step = expected[key]
        matches = all(fields[phase].get(name) == value for phase in ('pre', 'sample', 'post')
                      for name, value in step[phase].items())
        observed[key] = dict(caseId=key[0], stepId=key[1], input=step['input'],
                             expected={p: step[p] for p in ('pre', 'sample', 'post')},
                             observed=fields, matches=matches)
    return [observed[k] for k in expected if k in observed], len(observed) == len(expected) and all(
        r['matches'] for r in observed.values())


def run(verilator, make, rtl, cxx=None, cxx_args=(), verilator_root=None):
    paths = (ORACLE, UI, SPEC, RULES, BENCH, Path(__file__).resolve(),
             ROOT / 'tests/build_verilator_fifo.py', rtl)
    before = fingerprints(paths)
    oracle = json.loads(ORACLE.read_text(encoding='utf8'))
    with tempfile.TemporaryDirectory(prefix='sael-fifo-interaction-') as tmp:
        folder = Path(tmp)
        (folder / 'fifo_interaction_steps.h').write_text(vectors(oracle), encoding='utf8')
        shutil.copyfile(BENCH, folder / 'fifo_interaction.cpp')
        shutil.copyfile(rtl, folder / 'sync_fifo.sv')
        version = subprocess.run([verilator, '--version'], check=True, capture_output=True, text=True).stdout.strip()
        build = ([sys.executable, str(ROOT / 'tests/build_verilator_fifo.py'),
                  '--obj', str(folder / 'obj'), '--root', str(verilator_root), '--cxx', cxx,
                  '--harness', str(folder / 'fifo_interaction.cpp'),
                  *['--cxx-arg=' + arg for arg in cxx_args]] if cxx else
                 [make, '-C', str(folder / 'obj'), '-f', 'Vsync_fifo.mk', '-j2'])
        commands = ([verilator, '--cc', '--exe', '--public-flat-rw', '--Mdir', str(folder / 'obj'),
                     '--top-module', 'sync_fifo', str(folder / 'sync_fifo.sv'), str(folder / 'fifo_interaction.cpp')],
                    build)
        for command in commands:
            env = dict(os.environ, VERILATOR_ROOT=str(verilator_root)) if verilator_root else None
            subprocess.run(command, check=True, capture_output=True, text=True, timeout=300, env=env)
        executable = folder / 'obj' / 'Vsync_fifo'
        if not executable.exists():
            executable = executable.with_suffix('.exe')
        result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=60, check=True)
    after = fingerprints(paths)
    if before != after:
        raise ValueError('Inputs changed during simulation')
    rows, passed = compare(oracle, result.stdout)
    return dict(status='passed' if passed else 'failed', passed=passed, tool=version,
                inputSha256=before, rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verilator', default='verilator')
    parser.add_argument('--make', default='make')
    parser.add_argument('--cxx')
    parser.add_argument('--cxx-arg', action='append', default=[])
    parser.add_argument('--verilator-root', type=Path)
    parser.add_argument('--rtl', type=Path, default=RTL, help='Optional isolated RTL copy for fault injection')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if bool(args.cxx) != bool(args.verilator_root) or (args.cxx_arg and not args.cxx):
        parser.error('--cxx and --verilator-root must be provided together')
    missing = [tool for tool in (args.verilator, args.cxx or args.make) if not shutil.which(tool)]
    if missing:
        report = dict(status='blocked', passed=False, missingTools=missing)
    else:
        report = run(args.verilator, args.make, args.rtl.resolve(), args.cxx, args.cxx_arg, args.verilator_root)
    payload = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.report:
        args.report.write_text(payload, encoding='utf8')
    print(payload, end='')
    return 2 if missing else 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
