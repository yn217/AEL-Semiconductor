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

# Each edit is applied to a fresh temporary copy. The expected failure must
# come from a behavioral check, never a failed build or a simulator crash.
MUTATIONS = (
    ('MUT-01', 'rst_n && wr_en && !full', 'rst_n && wr_en && full', ' acceptance'),
    ('MUT-02', 'wr_ptr <= next_ptr(wr_ptr);\n    end',
     'wr_ptr <= next_ptr(wr_ptr);\n    end else if (wr_en) begin\n      wr_ptr <= next_ptr(wr_ptr);\n    end', 'pointers'),
    ('MUT-03', 'mem[wr_ptr] <= wr_data;\n      wr_ptr <= next_ptr(wr_ptr);\n    end',
     'mem[wr_ptr] <= wr_data;\n      wr_ptr <= next_ptr(wr_ptr);\n    end else if (wr_en) begin\n      mem[wr_ptr] <= wr_data;\n    end', 'physical memory write'),
    ('MUT-04', "default: occupancy <= occupancy;",
     "2'b11: occupancy <= occupancy + OCC_W'(1);\n        default: occupancy <= occupancy;", 'post state'),
    ('MUT-05', 'rst_n && wr_en && !full', 'rst_n && wr_en && (!full || rd_accept)', ' acceptance'),
    ('MUT-06', 'rst_n && rd_en && !empty', 'rst_n && rd_en && (!empty || wr_en)', ' acceptance'),
    ('MUT-07', "ptr == PTR_W'(DEPTH-1)", "ptr == PTR_W'(DEPTH-2)", 'pointers'),
    ('MUT-08', "rd_valid <= 1'b0;", 'rd_valid <= rd_valid;', 'registered response'),
)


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


def lf_sha256(data):
    """Digest of the content with CRLF line ends folded to LF."""
    return sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def digest_match(recorded, path):
    """Compare a recorded file digest with the current file, allowing a CRLF checkout."""
    data = path.read_bytes()
    if recorded == sha256(data).hexdigest():
        return 'raw'
    lf = data.replace(b'\r\n', b'\n')
    if recorded in (sha256(lf).hexdigest(), sha256(lf.replace(b'\n', b'\r\n')).hexdigest()):
        return 'line_endings_only'
    return 'mismatch'


def first_failure(result):
    return next((line for line in result['observations'] if line.startswith('FAIL ')), None)


def compare(report, recorded):
    """List the ways a fresh run differs from a recorded one. Empty means reproduced."""
    differences = []
    for key, path in (('oracleSha256', ORACLE), ('rtlSha256', RTL)):
        if digest_match(recorded.get(key, ''), path) == 'mismatch':
            differences.append(key + ' does not match the current file')
    if bool(recorded.get('svaEnabled')) != bool(report['svaEnabled']):
        differences.append('svaEnabled differs')
    old = {r['mode']: r for r in recorded.get('results', [])}
    new = {r['mode']: r for r in report['results']}
    for mode in sorted(old.keys() - new.keys()):
        differences.append('missing mode: ' + mode)
    for mode in sorted(new.keys() - old.keys()):
        differences.append('extra mode: ' + mode)
    for mode in sorted(old.keys() & new.keys()):
        before, after = old[mode], new[mode]
        if not (before['passed'] and after['passed']):
            differences.append(mode + ': not passed in both runs')
        if before['exitCode'] != after['exitCode']:
            differences.append(mode + ': exit code differs')
        if first_failure(before) != first_failure(after):
            differences.append(mode + ': first failure differs')
        # Rows and checkpoints are compared line by line, not only counted.
        elif before['observations'] != after['observations']:
            differences.append(mode + ': observations differ')
    return differences


def review_packet(report):
    """Hand the fixed expectations to a person. Nothing here approves them."""
    oracle = json.loads(ORACLE.read_text(encoding='utf8'))
    return dict(kind='fifo-decision-oracle-review-request', state='awaiting_independent_review',
                reviewer=None, decision=None, oracle=ORACLE.relative_to(ROOT).as_posix(),
                oracleSha256=report['oracleSha256'], oracleLfSha256=report['oracleLfSha256'],
                oracleStatus=oracle['status'], oracleNote=oracle['note'],
                rtlLfSha256=report['rtlLfSha256'], tool=report['tool'],
                dutResultsAreNotReview=True,
                rows=[dict(id=row['id'], input=row['input'], expected=row['expected'],
                           requirementRefs=row.get('requirementRefs', []), reviewState='unreviewed')
                      for row in oracle['rows']])


def fault_log(report):
    """Plain log of the behavioral fault controls, kept apart from SVA measurement."""
    lines = ['# FIFO decision vectors and fault controls', 'tool: ' + report['tool'],
             'svaEnabled: ' + str(report['svaEnabled']).lower(),
             'oracleLfSha256: ' + report['oracleLfSha256'], 'rtlLfSha256: ' + report['rtlLfSha256']]
    for result in report['results']:
        lines.append('')
        lines.append('[%s] passed=%s exitCode=%d' % (result['mode'], str(result['passed']).lower(),
                                                    result['exitCode']))
        lines.extend(result['observations'])
    return '\n'.join(lines) + '\n'


def run(verilator, make, make_args=(), sva=False, mutations=False):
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
        cases = [('baseline', raw, None), ('data-order-mutant', raw.replace(old, "rd_data <= mem[next_ptr(rd_ptr)];"), 'CP-01 data order')]
        if mutations:
            if sva:
                raise ValueError('Run behavioral mutations without --sva to identify the failing checker')
            for name, before, after, expected in MUTATIONS:
                if raw.count(before) != 1:
                    raise ValueError('Review mutation against current RTL: ' + name)
                cases.append((name, raw.replace(before, after), expected))
        for mode, source, expected in cases:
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
                passed = proc.returncode == 1 and any(
                    line.startswith('FAIL ') and expected in line for line in output.splitlines())
            results.append(dict(mode=mode, passed=passed, exitCode=proc.returncode,
                                observations=[line for line in output.splitlines()
                                              if line.startswith(('ROW_PASS ', 'CP_PASS ', 'CASE_PASS ', 'FAIL '))]))
    return dict(tool=version, svaEnabled=sva, oracleSha256=sha256(ORACLE.read_bytes()).hexdigest(),
                rtlSha256=sha256(RTL.read_bytes()).hexdigest(),
                oracleLfSha256=lf_sha256(ORACLE.read_bytes()), rtlLfSha256=lf_sha256(RTL.read_bytes()),
                results=results,
                passed=all(r['passed'] for r in results))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verilator', default='verilator')
    parser.add_argument('--make', default='make')
    parser.add_argument('--make-arg', action='append', default=[])
    parser.add_argument('--sva', action='store_true', help='Enable adapted SVA assertions')
    parser.add_argument('--mutations', action='store_true', help='Run isolated behavioral mutations MUT-01 through MUT-08')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--compare', type=Path,
                        help='Recorded report to reproduce: modes, row results and first failures must match')
    parser.add_argument('--log', type=Path, help='Write the fault-control observations as a separate text log')
    parser.add_argument('--review-packet', type=Path,
                        help='Write the fixed expectations for independent human review (not an approval)')
    args = parser.parse_args()
    recorded = json.loads(args.compare.read_text(encoding='utf8')) if args.compare else None
    report = run(args.verilator, args.make, args.make_arg, args.sva, args.mutations)
    ok = report['passed']
    if recorded is not None:
        differences = compare(report, recorded)
        report['reproduction'] = dict(recordedTool=recorded.get('tool'), reproduced=not differences,
            oracleDigestMatch=digest_match(recorded.get('oracleSha256', ''), ORACLE),
            rtlDigestMatch=digest_match(recorded.get('rtlSha256', ''), RTL), differences=differences)
        ok = ok and not differences
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    for path, text in ((args.report, payload + '\n'), (args.log, fault_log(report) if args.log else None),
                       (args.review_packet, json.dumps(review_packet(report), ensure_ascii=False, indent=2) + '\n'
                        if args.review_packet else None)):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf8')
    print(payload)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
