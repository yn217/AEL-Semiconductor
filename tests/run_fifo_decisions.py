"""Run fixed FIFO decision vectors and a data-order fault on isolated RTL copies."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ORACLE = ROOT / 'tests/contracts/fifo-decision-oracle.json'
RTL = ROOT / 'examples/sync_fifo/rtl/sync_fifo.sv'


def header(rows):
    expected_inputs = {(rst, occ, wr, rd) for rst in (0, 1) for occ in (0, 4, 8)
                       for wr in (0, 1) for rd in (0, 1)}
    seen, ids, lines = set(), set(), []
    for row in rows:
        i, e = row['input'], row['expected']
        key = tuple(i[k] for k in ('rst_n', 'pre_occupancy', 'wr_en', 'rd_en'))
        if key not in expected_inputs or key in seen or row['id'] in ids:
            raise ValueError('Invalid or duplicate decision row')
        seen.add(key)
        ids.add(row['id'])
        values = [*key, *(e[k] for k in ('wr_accept', 'rd_accept', 'post_occupancy', 'post_rd_valid'))]
        bits = (i['rst_n'], i['wr_en'], i['rd_en'], e['wr_accept'], e['rd_accept'], e['post_rd_valid'])
        if (not all(type(v) is int and v in (0, 1) for v in bits)
                or type(e['post_occupancy']) is not int or not 0 <= e['post_occupancy'] <= 8
                or not row['id'].isascii() or not row['id'].replace('-', '').isalnum()):
            raise ValueError('Invalid decision values')
        lines.append('  {"' + row['id'] + '", ' + ', '.join(map(str, values)) + '}')
    if seen != expected_inputs:
        raise ValueError('Incomplete decision table')
    return ('struct DecisionRow { const char* id; int rst, pre, wr, rd, wa, ra, post, valid; };\n'
            'static const DecisionRow decision_rows[] = {\n' + ',\n'.join(lines) + '\n};\n')


def run(verilator, make, make_args=(), sva=False):
    raw = RTL.read_text(encoding='utf8')
    old = 'rd_data <= mem[rd_ptr];'
    if raw.count(old) != 1:
        raise ValueError('Review the data-order mutation against current RTL')
    rows = json.loads(ORACLE.read_text(encoding='utf8'))['rows']
    results = []
    with tempfile.TemporaryDirectory(prefix='sael-fifo-decisions-') as tmp:
        base = Path(tmp)
        (base / 'fifo_decision_rows.h').write_text(header(rows), encoding='utf8')
        for name in ('fifo_decision.cpp', 'fifo_verilator.cpp'):
            shutil.copyfile(ROOT / 'tests/rtl' / name, base / name)
        sva_path = base / 'fifo_sva_verilator.sv'
        if sva:
            from run_fifo_sim import prepare_sva
            prepare_sva(ROOT / 'examples/sync_fifo/verif/fifo_sva.sv', sva_path)
        version = subprocess.run([verilator, '--version'], capture_output=True, text=True,
                                 check=True, timeout=30).stdout.strip()
        for mode, source in (('baseline', raw), ('data-order-mutant', raw.replace(old, "rd_data <= mem[next_ptr(rd_ptr)];"))):
            folder = base / mode
            folder.mkdir()
            rtl = folder / 'sync_fifo.sv'
            rtl.write_text(source, encoding='utf8')
            obj = folder / 'obj'
            compile_command = [verilator, '--cc', '--exe', '--public-flat-rw', '--Mdir', str(obj),
                               '--top-module', 'sync_fifo']
            if sva:
                compile_command.extend(['--assert', str(sva_path)])
            compile_command.extend([str(rtl), str(base / 'fifo_decision.cpp')])
            for command in (compile_command,
                            [make, '-C', str(obj), '-f', 'Vsync_fifo.mk', '-j2', *make_args]):
                build = subprocess.run(command, capture_output=True, text=True, timeout=300)
                if build.returncode:
                    raise RuntimeError('Build failed: ' + (build.stdout + build.stderr)[-8000:])
            exe = obj / 'Vsync_fifo'
            if not exe.exists():
                exe = exe.with_suffix('.exe')
            proc = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            output = proc.stdout + proc.stderr
            if mode == 'baseline':
                passed = (proc.returncode == 0 and output.count('ROW_PASS ') == len(rows)
                          and 'CP_PASS VP-FIFO-001-01 CP-01' in output and output.count('CASE_PASS ') == 12)
            else:
                passed = proc.returncode != 0 and 'FAIL VP-FIFO-001-01 CP-01 data order' in output
            results.append(dict(mode=mode, passed=passed, exitCode=proc.returncode,
                                observations=[line for line in output.splitlines()
                                              if line.startswith(('ROW_PASS ', 'CP_PASS ', 'CASE_PASS ', 'FAIL '))]))
    return dict(tool=version, svaEnabled=sva, oracleSha256=sha256(ORACLE.read_bytes()).hexdigest(),
                rtlSha256=sha256(RTL.read_bytes()).hexdigest(), results=results,
                passed=all(r['passed'] for r in results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verilator', default='verilator')
    parser.add_argument('--make', default='make')
    parser.add_argument('--make-arg', action='append', default=[])
    parser.add_argument('--sva', action='store_true', help='Enable adapted SVA assertions')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    report = run(args.verilator, args.make, args.make_arg, args.sva)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload + '\n', encoding='utf8')
    print(payload)
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
