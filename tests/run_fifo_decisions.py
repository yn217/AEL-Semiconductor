"""Run fixed FIFO decision vectors and a data-order fault on isolated RTL copies."""
import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ORACLE = ROOT / 'tests/contracts/fifo-decision-oracle.json'
RTL = ROOT / 'examples/sync_fifo/rtl/sync_fifo.sv'
UI_TABLE = ROOT / 'examples/sync_fifo/analysis/decision-table-preview.json'
SPEC = ROOT / 'examples/sync_fifo/specs/fifo.md'
REFERENCE_VERILATOR_VERSION = '5.052'

# Each edit is applied to a fresh temporary copy. The expected failure must
# come from a behavioral check, never a failed build or a simulator crash.
MUTATIONS = (
    # The write-accept mutation first diverges while preparing the next row;
    # the harness detects that corrupted state at the row's pre-state check.
    ('MUT-01', 'rst_n && wr_en && !full', 'rst_n && wr_en && full', ' pre state'),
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

DATA_ORDER = ('data-order-mutant', 'rd_data <= mem[rd_ptr];',
              'rd_data <= mem[next_ptr(rd_ptr)];', 'CP-01 data order')
DATA_CONTROLS = {
    'DATA-HOLD': ('data-hold-mutant', "rd_valid <= rd_accept;\n      if (rd_accept)",
                  "rd_valid <= rd_accept;\n      if (!rd_accept) rd_data <= '0;\n      if (rd_accept)",
                  'CP-02 data hold', 7),
    'DATA-RESET': ('data-reset-mutant', "rd_data <= '0;", "rd_data <= '1;", 'CP-02 reset data', 0),
}
# Comment-only edit: a fixed-width shift of every anchor. Expected to behave exactly like the baseline.
COMMENT_SHIFT_LINES = '// MUT-10 comment shift\n' * 10
CONTROL_MODES = ('baseline', 'MUT-10')

# Change only the selected assertion in a temporary adapter. The expected
# failure must identify that assertion in the simulator output.
SVA_CONTROLS = {
    'full-reject': ('a_full_reject', 'rst_n && full && wr_en |-> !wr_accept',
                    'rst_n && full && wr_en |-> wr_accept'),
    'write-hold': ('a_write_hold', 'rst_n && !wr_accept |=> $stable(wr_ptr)',
                   'rst_n && !wr_accept |=> !$stable(wr_ptr)'),
    'memory-hold': ('a_mem_hold', 'rst_n && !wr_accept |=> cell_value == previous_cell',
                    'rst_n && !wr_accept |=> cell_value != previous_cell'),
}


def sva_control_source(source, name):
    """Return one isolated negative control of the adapted SVA source."""
    label, before, after = SVA_CONTROLS[name]
    if source.count(before) != 1:
        raise ValueError('Review SVA control against current assertion: ' + name)
    return source.replace(before, after), label


def sva_control_detected(label, exit_code, output):
    """A failure from another assertion or a simulator crash is not a detection."""
    failures = [line for line in output.splitlines() if 'Assertion failed' in line]
    return (exit_code != 0 and bool(failures) and all(
        re.search(r'\b' + re.escape(label) + r'\b', line) for line in failures))


def process_failure(stage, error):
    """Represent infrastructure failures without treating them as DUT detections."""
    return dict(stage=stage, type=type(error).__name__, message=str(error))


def mutation_cases(raw, *, all_mutations=False, selected=None):
    """Select isolated mutations without silently running unrelated cases."""
    if all_mutations and selected:
        raise ValueError('Choose all mutations or specific mutations')
    catalog = {name: (name, before, after, expected) for name, before, after, expected in MUTATIONS}
    catalog['DATA-ORDER'] = DATA_ORDER
    catalog.update({name: values[:4] for name, values in DATA_CONTROLS.items()})
    catalog['MUT-10'] = ('MUT-10', None, None, None)
    names = (['DATA-ORDER', *(name for name, *_ in MUTATIONS), 'MUT-10'] if all_mutations else
             list(dict.fromkeys(selected)) if selected else ['DATA-ORDER'])
    cases = [('baseline', raw, None)]
    for name in names:
        if name not in catalog:
            raise ValueError('Unknown mutation: ' + name)
        mode, before, after, expected = catalog[name]
        if before is None:
            cases.append((mode, COMMENT_SHIFT_LINES + raw, None))
            continue
        if raw.count(before) != 1:
            raise ValueError('Review mutation against current RTL: ' + name)
        cases.append((mode, raw.replace(before, after), expected))
    return cases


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


def score_decisions(observed):
    """Score DUT decision observations ({row id: post fields}) against the oracle through the scoreboard.

    Expectations come only from the oracle file (origin spec); observed values are never fed back into them.
    """
    sys.path.insert(0, str(ROOT))
    from reference_scoreboard import Scoreboard
    doc = json.loads(ORACLE.read_text(encoding='utf8'))
    digest = sha256(ORACLE.read_bytes()).hexdigest()
    rules = {name: dict(metric='exact') for row in doc['rows'] for name in row['expected']}
    board = Scoreboard(dict(orderingRule=dict(sameId='ordered', crossId='free'), resetRule='flush', fieldRules=rules))
    for row in doc['rows']:
        board.accept(row['id'], row['expected'], 'spec', source_refs=[ORACLE.name + '@' + digest, *row['requirementRefs']])
    for row_id, fields in observed.items():
        board.respond(row_id, fields, ref=row_id)
    return board.results, board.finish(0, terminated=True)


def decision_basis():
    """Pin the independent specification, UI input, oracle and DUT separately."""
    return {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in (SPEC, UI_TABLE, ORACLE, RTL)}


def decision_scoreboard(observed):
    """Judge measured decision rows through the scoreboard against the oracle expectations."""
    results, pending = score_decisions({row['id']: row['observed'] for row in observed})
    return dict(results=results, pending=pending)


def decision_observations(rows, output):
    """Keep measured fields separate from the fixed specification expectations."""
    by_id = {row['id']: row for row in rows}
    measured = {}
    for line in output.splitlines():
        if not line.startswith('ROW_OBS '):
            continue
        parts = line.split()
        if len(parts) != 10 or parts[1] not in by_id or parts[1] in measured:
            raise ValueError('Invalid or duplicate RTL observation: ' + line)
        values = list(map(int, parts[2:]))
        inputs = dict(zip(('rst_n', 'pre_occupancy', 'wr_en', 'rd_en'), values[:4]))
        observed = dict(zip(('wr_accept', 'rd_accept', 'post_occupancy', 'post_rd_valid'), values[4:]))
        row = by_id[parts[1]]
        if inputs != row['input']:
            raise ValueError('RTL row input differs: ' + parts[1])
        measured[parts[1]] = dict(id=parts[1], input=inputs, expected=row['expected'], observed=observed,
                                  requirementRefs=row.get('requirementRefs', []))
    return [measured[row['id']] for row in rows if row['id'] in measured]


def input_digests(sva=False):
    """Bind a run to the runner, oracle, RTL and both scoreboard inputs."""
    paths = [Path(__file__).resolve(), ROOT / 'tests/build_verilator_fifo.py', ORACLE, RTL, ROOT / 'tests/rtl/fifo_decision.cpp',
             ROOT / 'tests/rtl/fifo_verilator.cpp', ROOT / 'compat/python/reference_scoreboard.py',
             ROOT / 'src/sael/verification/reference_scoreboard.py', ROOT / 'tests/fifo_oracle_audit.py',
             ROOT / 'tests/fifo_data_order_assessment.py']
    if sva:
        paths.extend((ROOT / 'tests/run_fifo_sim.py', ROOT / 'examples/sync_fifo/verif/fifo_sva.sv'))
    return {path.relative_to(ROOT).as_posix(): sha256(path.read_bytes()).hexdigest() for path in paths}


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


def baseline_passed(rows, observed, output, exit_code):
    """Require each named row and scenario exactly once, in the expected order."""
    from run_fifo_sim import CASES
    lines = output.splitlines()
    return (exit_code == 0
            and [line for line in lines if line.startswith('ROW_PASS ')]
            == ['ROW_PASS ' + row['id'] for row in rows]
            and [line for line in lines if line.startswith('CASE_PASS ')]
            == ['CASE_PASS ' + case for case in CASES]
            and [line for line in lines if line.startswith('CP_PASS ')]
            == ['CP_PASS VP-FIFO-001-01 CP-01']
            and len(observed) == len(rows)
            and all(row['observed'] == row['expected'] for row in observed)
            and not any(line.startswith(('FAIL ', '%Error')) for line in lines))


def antecedent_coverage(path):
    """Keep raw Verilator counters with their digest for independent inspection."""
    from run_fifo_sim import coverage_counts
    if not path.is_file():
        return dict(passed=False, error='SVA coverage file was not produced')
    raw = path.read_bytes()
    try:
        counts = coverage_counts(path)
    except ValueError as error:
        return dict(passed=False, error=str(error), rawSha256=sha256(raw).hexdigest(),
                    rawData=raw.decode('utf8'))
    unreached = sorted(name for name, count in counts.items() if count == 0)
    return dict(metric='posedge_antecedent_hits', counts=counts, unreached=unreached,
                rawSha256=sha256(raw).hexdigest(), rawData=raw.decode('utf8'), passed=not unreached)


def compare(report, recorded):
    """List the ways a fresh run differs from a recorded one. Empty means reproduced."""
    differences = []
    for key, path in (('oracleSha256', ORACLE), ('rtlSha256', RTL)):
        if digest_match(recorded.get(key, ''), path) == 'mismatch':
            differences.append(key + ' does not match the current file')
    if bool(recorded.get('svaEnabled')) != bool(report['svaEnabled']):
        differences.append('svaEnabled differs')
    if bool(recorded.get('svaControl')) != bool(report.get('svaControl')):
        differences.append('svaControl differs')
    # Older records contain only log lines. Compare structured observations when
    # the reference record includes them, without requiring them in old records.
    for key in ('decisionRows', 'decisionScoreboard'):
        if key in recorded and report.get(key) != recorded[key]:
            differences.append(key + ' differs')
    if 'svaAntecedentCoverage' in recorded:
        before = recorded['svaAntecedentCoverage']
        after = report.get('svaAntecedentCoverage') or {}
        # Raw counters contain temporary source paths, so compare the measured
        # values rather than the raw file digest across separate executions.
        for key in ('metric', 'counts', 'unreached', 'passed'):
            if before.get(key) != after.get(key):
                differences.append('svaAntecedentCoverage.' + key + ' differs')
    for label, data in (('recorded', recorded), ('fresh', report)):
        modes = [result['mode'] for result in data.get('results', [])]
        if len(modes) != len(set(modes)):
            differences.append(label + ': duplicate mode')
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
        if 'dataOrderAssessment' in before and before['dataOrderAssessment'] != after.get('dataOrderAssessment'):
            differences.append(mode + ': data order assessment differs')
    return differences


def review_packet(report):
    """Hand the fixed expectations to a person. Nothing here approves them."""
    oracle = json.loads(ORACLE.read_text(encoding='utf8'))
    audit = report.get('oracleAudit')
    if audit and (audit['oracleSha256'] != sha256(ORACLE.read_bytes()).hexdigest()
                  or audit['specSha256'] != sha256(SPEC.read_bytes()).hexdigest()
                  or audit['oracleSha256'] != report['oracleSha256']):
        raise ValueError('Oracle or specification changed since the mechanical audit')
    packet = dict(kind='fifo-decision-oracle-review-request', state='awaiting_independent_review',
                reviewer=None, decision=None, independentOfOracleAuthor=None,
                specSha256=sha256(SPEC.read_bytes()).hexdigest(), oracle=ORACLE.relative_to(ROOT).as_posix(),
                oracleSha256=report['oracleSha256'], oracleLfSha256=report['oracleLfSha256'],
                oracleStatus=oracle['status'], oracleNote=oracle['note'],
                rtlLfSha256=report['rtlLfSha256'], tool=report['tool'],
                dutResultsAreNotReview=True,
                rows=[dict(id=row['id'], input=row['input'], expected=row['expected'],
                           requirementRefs=row.get('requirementRefs', []), reviewState='unreviewed',
                           reviewedExpected=None)
                      for row in oracle['rows']])
    if audit:
        packet['mechanicalAudit'] = {key: audit[key] for key in
                                     ('method', 'passed', 'humanReview', 'specSha256', 'oracleSha256', 'proseLines')}
        lines = {row['id']: row['specLine'] for row in audit['rows']}
        for row in packet['rows']:
            row['specLine'] = lines[row['id']]
    return packet


def missing_tools(verilator, make):
    """Check executables before creating a simulation workspace."""
    return [name for name in (verilator, make) if not shutil.which(name)]


def version_comparison(tool_version):
    """Describe the difference from the previously validated simulator version."""
    match = re.search(r'\bVerilator\s+(\d+\.\d+(?:\.\d+)?)\b', tool_version)
    actual = match.group(1) if match else None
    return dict(referenceValidatedVersion=REFERENCE_VERILATOR_VERSION, actualVersion=actual,
                comparison=('unknown' if actual is None else 'same' if actual == REFERENCE_VERILATOR_VERSION
                            else 'different'), compatibility='requires execution evidence')


def execution_environment():
    """Record the working revision without requiring Git in exported source trees."""
    def git_output(*args):
        try:
            result = subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True, timeout=15)
            return result.stdout.strip() if result.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    revision = git_output('rev-parse', 'HEAD')
    changes = git_output('status', '--porcelain', '--untracked-files=no') if revision else None
    return dict(platform=platform.platform(), python=platform.python_version(), gitHead=revision,
                trackedChanges=None if changes is None else bool(changes))


def run(verilator, make, make_args=(), sva=False, mutations=False, mutation_ids=None, sva_control=False,
        sva_coverage=False, sva_control_cases=(), cxx=None, cxx_args=(), verilator_root=None):
    if sva_control and sva_control_cases:
        raise ValueError('Choose legacy SVA control or specific SVA controls')
    control_names = list(dict.fromkeys(sva_control_cases)) if sva_control_cases else (
        ['full-reject'] if sva_control else [])
    if any(name not in SVA_CONTROLS for name in control_names):
        raise ValueError('Unknown SVA control')
    if sva_coverage and control_names:
        raise ValueError('Run SVA coverage separately from the SVA negative control')
    sva = sva or bool(control_names) or sva_coverage
    inputs = input_digests(sva)
    basis = decision_basis()
    from fifo_oracle_audit import audit
    oracle_audit = audit()
    if not oracle_audit['passed']:
        failed = ', '.join(row['id'] for row in oracle_audit['rows'] if not row['passed'])
        raise ValueError('FIFO oracle differs from written specification: ' + failed)
    raw = RTL.read_text(encoding='utf8')
    if sva and (mutations or mutation_ids):
        raise ValueError('Run behavioral mutations without --sva to identify the failing checker')
    # SVA may terminate the simulator on a mutant before the behavioral
    # checker reports its expected failure. Run the unmodified RTL only.
    cases = [('baseline', raw, None)] if sva else mutation_cases(raw, all_mutations=mutations, selected=mutation_ids)
    controls_by_mode = {'sva-' + name + '-control': name for name in control_names}
    if control_names:
        # The new selectable controls always include an unmodified SVA baseline.
        # Preserve the existing single-control invocation for recorded runs.
        cases = ([] if sva_control else cases) + [(mode, raw, None) for mode in controls_by_mode]
    rows = json.loads(ORACLE.read_text(encoding='utf8'))['rows']
    results = []
    decision_rows = []
    decision_board = None
    coverage_report = None
    not_run = []
    with tempfile.TemporaryDirectory(prefix='sael-fifo-decisions-') as tmp:
        base = Path(tmp)
        (base / 'fifo_decision_rows.h').write_text(header(rows), encoding='utf8')
        for name in ('fifo_decision.cpp', 'fifo_verilator.cpp'):
            shutil.copyfile(ROOT / 'tests/rtl' / name, base / name)
        sva_path = base / 'fifo_sva_verilator.sv'
        if sva:
            from run_fifo_sim import prepare_sva
            if sva_coverage:
                prepare_sva(ROOT / 'examples/sync_fifo/verif/fifo_sva.sv', sva_path, coverage=True)
            else:
                prepare_sva(ROOT / 'examples/sync_fifo/verif/fifo_sva.sv', sva_path)
        adapted_sva = sva_path.read_text(encoding='utf8') if control_names else None
        version = ''
        version_failure = None
        try:
            probe = subprocess.run([verilator, '--version'], capture_output=True, text=True, timeout=30)
            if probe.returncode:
                version_failure = dict(stage='version', type='NonzeroExit', exitCode=probe.returncode,
                                       message=(probe.stdout + probe.stderr)[-8000:])
            else:
                version = probe.stdout.strip()
                if not version:
                    version_failure = dict(stage='version', type='EmptyOutput', message='No version reported')
                elif not version.startswith('Verilator'):
                    # Native Windows builds can report only a revision. Confirm
                    # the executable's identity without inventing a version.
                    identity = subprocess.run([verilator, '-V'], capture_output=True, text=True, timeout=30)
                    if identity.returncode == 0 and 'Verilator is free software' in identity.stdout:
                        version = 'Verilator (native binary: ' + version + ')'
                    else:
                        version_failure = dict(stage='version', type='UnknownIdentity',
                                               message=version)
        except (OSError, subprocess.TimeoutExpired) as error:
            version_failure = process_failure('version', error)
        if version_failure:
            results.append(dict(mode=cases[0][0], passed=False, exitCode=None, observations=[],
                                commands=[[verilator, '--version']], infrastructureFailure=version_failure))
            not_run = [case[0] for case in cases[1:]]
        for case_index, (mode, source, expected) in enumerate(cases):
            if version_failure:
                break
            folder = base / mode
            folder.mkdir()
            rtl = folder / 'sync_fifo.sv'
            rtl.write_text(source, encoding='utf8')
            obj = folder / 'obj'
            compiled_sva = sva_path
            control_label = None
            if mode in controls_by_mode:
                control_source, control_label = sva_control_source(adapted_sva, controls_by_mode[mode])
                compiled_sva = folder / 'fifo_sva_verilator.sv'
                compiled_sva.write_text(control_source, encoding='utf8')
            compile_command = [verilator, '--cc', '--exe', '--public-flat-rw', '--Mdir', str(obj),
                               '--top-module', 'sync_fifo']
            if sva:
                compile_command.extend(['--assert', str(compiled_sva)])
            if sva_coverage:
                compile_command.append('--coverage-user')
            compile_command.extend([str(rtl), str(base / 'fifo_decision.cpp')])
            if cxx:
                build = [sys.executable, str(ROOT / 'tests/build_verilator_fifo.py'),
                         '--obj', str(obj), '--root', str(verilator_root), '--cxx', cxx,
                         '--harness', str(base / 'fifo_decision.cpp')]
                build.extend('--cxx-arg=' + arg for arg in cxx_args)
                if sva_coverage:
                    build.append('--coverage')
            else:
                build = [make, '-C', str(obj), '-f', 'Vsync_fifo.mk', '-j2', *make_args]
            build_commands = [compile_command, build]
            failure = None
            attempted_commands = []
            for command in build_commands:
                attempted_commands.append(command)
                try:
                    build_env = dict(os.environ, VERILATOR_ROOT=str(verilator_root)) if verilator_root else None
                    build = subprocess.run(command, capture_output=True, text=True, timeout=300, env=build_env)
                except (OSError, subprocess.TimeoutExpired) as error:
                    failure = process_failure('build', error)
                    break
                if build.returncode:
                    failure = dict(stage='build', type='NonzeroExit', exitCode=build.returncode,
                                   message=(build.stdout + build.stderr)[-8000:])
                    break
            if failure:
                results.append(dict(mode=mode, passed=False, exitCode=None, observations=[],
                                    commands=attempted_commands, infrastructureFailure=failure))
                if mode == 'baseline':
                    not_run = [case[0] for case in cases[case_index + 1:]]
                    break
                continue
            exe = obj / 'Vsync_fifo'
            if not exe.exists():
                exe = exe.with_suffix('.exe')
            coverage_path = folder / 'fifo_sva_coverage.dat'
            env = dict(os.environ, SAEL_COVERAGE_FILE=str(coverage_path)) if sva_coverage else None
            try:
                proc = subprocess.run([str(exe)], cwd=folder, capture_output=True, text=True, timeout=60, env=env)
            except (OSError, subprocess.TimeoutExpired) as error:
                results.append(dict(mode=mode, passed=False, exitCode=None, observations=[],
                                    commands=[*build_commands, [str(exe)]],
                                    infrastructureFailure=process_failure('simulation', error)))
                if mode == 'baseline':
                    not_run = [case[0] for case in cases[case_index + 1:]]
                    break
                continue
            if sva_coverage:
                coverage_report = antecedent_coverage(coverage_path)
            output = proc.stdout + proc.stderr
            data_assessment = None
            data_controls = {values[0]: values[4] for values in DATA_CONTROLS.values()}
            if mode in ('baseline', 'MUT-10', 'data-order-mutant') or mode in data_controls:
                from fifo_data_order_assessment import assess as assess_data_order
                data_assessment = assess_data_order(output)
            if control_label:
                passed = sva_control_detected(control_label, proc.returncode, output)
            elif expected is None:
                observed = decision_observations(rows, output)
                if mode == 'baseline':
                    decision_rows = observed
                    decision_board = decision_scoreboard(observed)
                passed = (baseline_passed(rows, observed, output, proc.returncode)
                          and data_assessment['status'] == 'conformant')
            else:
                passed = proc.returncode == 1 and any(
                    line.startswith('FAIL ') and expected in line for line in output.splitlines())
                if mode == 'data-order-mutant':
                    passed = (passed and data_assessment['status'] == 'violating'
                              and data_assessment.get('signal') == 'rd_data' and data_assessment.get('cycle') == 4)
                if mode in data_controls:
                    passed = (passed and data_assessment['status'] == 'violating'
                              and data_assessment.get('signal') == 'rd_data'
                              and data_assessment.get('cycle') == data_controls[mode])
            result = dict(mode=mode,
                                commands=[*build_commands, [str(exe)]],
                                compiledRtlSha256=sha256(source.encode('utf8')).hexdigest(),
                                passed=passed, exitCode=proc.returncode,
                                observations=[line for line in output.splitlines()
                                              if line.startswith(('ROW_PASS ', 'CP_PASS ', 'CASE_PASS ', 'FAIL ', '%Error'))
                                              or 'Assertion failed' in line])
            if sva:
                result['compiledSvaSha256'] = sha256(compiled_sva.read_bytes()).hexdigest()
            if data_assessment is not None:
                result['dataOrderAssessment'] = data_assessment
            if control_label:
                result['expectedAssertion'] = control_label
            results.append(result)
            # A failing reference makes every subsequent fault/control result
            # uninterpretable. Keep the failure and identify the skipped cases.
            if mode == 'baseline' and not passed:
                not_run = [case[0] for case in cases[case_index + 1:]]
                break
    if inputs != input_digests(sva) or basis != decision_basis():
        raise ValueError('FIFO inputs changed during execution; discard this run')
    report = dict(tool=version, versionComparison=version_comparison(version), oracleAudit=oracle_audit,
                executionEnvironment=execution_environment(), svaEnabled=sva, svaControl=bool(control_names), inputSha256=inputs,
                decisionBasis=basis, decisionRows=decision_rows, makeArgs=list(make_args),
                decisionScoreboard=decision_board,
                oracleSha256=sha256(ORACLE.read_bytes()).hexdigest(),
                rtlSha256=sha256(RTL.read_bytes()).hexdigest(),
                oracleLfSha256=lf_sha256(ORACLE.read_bytes()), rtlLfSha256=lf_sha256(RTL.read_bytes()),
                results=results,
                passed=all(r['passed'] for r in results))
    if sva_control_cases:
        report['svaControlCases'] = control_names
    if not_run:
        report['notRun'] = not_run
    if sva_coverage:
        report['svaAntecedentCoverage'] = coverage_report or dict(passed=False, error='Simulation did not complete')
        report['passed'] = report['passed'] and report['svaAntecedentCoverage']['passed']
    return report


ANALYSIS_MODULE = 'unit.test_fifo_analysis_mutations'
ANALYSIS_TESTS = (
    ('baseline', 'AnalysisMutationTest.test_unmodified_fixture_control_is_not_stale_and_anchors_resolve'),
    ('MUT-01', 'AnalysisMutationTest.test_mut01_accept_condition_change_is_stale_not_functional_fail'),
    ('MUT-09', 'AnalysisMutationTest.test_mut09_sva_antecedent_change_is_stale_not_functional_fail'),
    ('MUT-10', 'AnalysisMutationTest.test_mut10_leading_comments_move_the_range_only'),
    ('MUT-11', 'AnalysisMutationTest.test_mut11_duplicate_is_ambiguous_and_deleted_is_missing'),
    ('MUT-11', 'AnalysisMutationTest.test_mut11_deleted_range_is_not_relocated'),
    ('MUT-12', 'EvidenceMutationTest.test_mut12_changed_version_is_stale_and_not_counted'),
    ('MUT-12', 'EvidenceMutationTest.test_mut12_deleted_log_file_is_missing_not_current_success'),
    ('MUT-12', 'EvidenceMutationTest.test_mut12_removed_evidence_is_not_current_success'),
)

ANALYSIS_EXPECTATIONS = {
    'test_unmodified_fixture_control_is_not_stale_and_anchors_resolve': 'current artifacts and resolved anchors',
    'test_mut01_accept_condition_change_is_stale_not_functional_fail': 'stale RTL and unresolved acceptance anchor',
    'test_mut09_sva_antecedent_change_is_stale_not_functional_fail': 'stale SVA and ANC-001 diagnostic',
    'test_mut10_leading_comments_move_the_range_only': 'resolved spans move by ten lines',
    'test_mut11_duplicate_is_ambiguous_and_deleted_is_missing': 'two ambiguous anchor candidates',
    'test_mut11_deleted_range_is_not_relocated': 'no candidate for deleted anchor',
    'test_mut12_changed_version_is_stale_and_not_counted': 'version mismatch is stale',
    'test_mut12_deleted_log_file_is_missing_not_current_success': 'missing log cannot count as current success',
    'test_mut12_removed_evidence_is_not_current_success': 'removed evidence leaves no current result',
}


def run_analysis():
    """Run MUT-09..12 static-analysis checks (no simulator) and record each outcome."""
    import importlib
    import unittest
    sys.path.insert(0, str(ROOT / 'tests'))
    def fingerprints():
        fixture = ROOT / 'examples/sync_fifo'
        paths = [Path(__file__).resolve(), ROOT / 'tests/unit/test_fifo_analysis_mutations.py',
                 ROOT / 'src/sael/core/resolver.py', ROOT / 'src/sael/source/model_loader.py',
                 ROOT / 'src/sael/source/source_index.py', ROOT / 'src/sael/verification/evidence.py']
        paths.extend(p for p in fixture.rglob('*') if p.is_file()
                     and not any(part in ('__pycache__', '.sael-cache') for part in p.parts))
        return {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}

    inputs = fingerprints()
    module = importlib.import_module(ANALYSIS_MODULE)
    results = []
    for mode, name in ANALYSIS_TESTS:
        class_name, method = name.split('.')
        test = getattr(module, class_name)(method)
        outcome = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(test)
        evidence = getattr(test, 'evidence', None)
        results.append(dict(mode=mode, test=name, kind='control' if mode == 'baseline' else 'fault',
                            scope='static_analysis', expected=ANALYSIS_EXPECTATIONS[method], observed=evidence,
                            passed=outcome.wasSuccessful() and outcome.testsRun == 1 and evidence is not None,
                            failures=[text for _, text in outcome.failures + outcome.errors][-3:]))
    if inputs != fingerprints():
        raise ValueError('FIFO analysis inputs changed during execution')
    return dict(platform=platform.platform(), python=platform.python_version(),
                inputSha256=inputs,
                results=results, passed=all(r['passed'] for r in results))


def write_split_logs(report, folder):
    """Keep normal (baseline/control) and fault-injection operation logs in separate files."""
    folder.mkdir(parents=True, exist_ok=True)
    normal, fault = [], []
    for r in report.get('results', []):
        (normal if r['mode'] in CONTROL_MODES else fault).append(dict(r, source='verilator'))
    for r in report.get('analysis', {}).get('results', []):
        (normal if r['kind'] == 'control' else fault).append(dict(r, source='analysis'))
    for name, rows in (('normal-operation-log.json', normal), ('fault-operation-log.json', fault)):
        (folder / name).write_text(json.dumps(dict(runId=report.get('platform'), entries=rows),
                                              ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    if 'svaAntecedentCoverage' in report:
        coverage = report['svaAntecedentCoverage']
        (folder / 'sva-antecedent-log.json').write_text(
            json.dumps(dict(runId=report.get('platform'), coverage=coverage), ensure_ascii=False, indent=2) + '\n',
            encoding='utf8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verilator', default='verilator')
    parser.add_argument('--make', default='make')
    parser.add_argument('--make-arg', action='append', default=[])
    parser.add_argument('--cxx', help='Build directly with this C++ compiler instead of make')
    parser.add_argument('--cxx-arg', action='append', default=[], help='Compiler launcher argument, e.g. --cxx-arg=c++ for Zig')
    parser.add_argument('--verilator-root', type=Path, help='Verilator installation root for direct compilation')
    parser.add_argument('--sva', action='store_true', help='Enable adapted SVA assertions')
    parser.add_argument('--sva-control', action='store_true', help='Require the full-reject SVA negative control to fail')
    parser.add_argument('--sva-control-case', action='append', choices=[*SVA_CONTROLS, 'all'], default=[],
                        help='Run a normal SVA baseline and selected isolated negative controls')
    parser.add_argument('--sva-coverage', action='store_true',
                        help='Enable SVA and record separate antecedent hit counters')
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--mutations', action='store_true', help='Run the standard historical mutation set')
    selection.add_argument('--mutation', action='append', choices=[m[0] for m in MUTATIONS] + ['DATA-ORDER', *DATA_CONTROLS, 'MUT-10'],
                           help='Run a specific mutation; repeat to select more')
    parser.add_argument('--analysis', action='store_true',
                        help='Also run MUT-09..12 analysis mutations into the same report')
    parser.add_argument('--analysis-only', action='store_true', help='Run only MUT-09..12 (no Verilator)')
    parser.add_argument('--log-dir', type=Path, help='Write normal and fault operation logs separately')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--compare', type=Path,
                        help='Recorded report to reproduce: modes, row results and first failures must match')
    parser.add_argument('--review-packet', type=Path,
                        help='Write the fixed expectations for independent human review (not an approval)')
    args = parser.parse_args()
    if args.cxx and not args.verilator_root:
        parser.error('--cxx requires --verilator-root')
    if (args.cxx_arg or args.verilator_root) and not args.cxx:
        parser.error('--cxx-arg and --verilator-root require --cxx')
    if args.cxx and args.make_arg:
        parser.error('--make-arg cannot be used with --cxx')
    if args.sva_control_case and (args.sva_control or args.analysis_only or args.sva_coverage):
        parser.error('--sva-control-case cannot be combined with --sva-control, --sva-coverage or --analysis-only')
    if args.sva_coverage and (args.sva_control or args.analysis_only):
        parser.error('--sva-coverage requires a simulator run without --sva-control')
    if args.analysis_only and (args.compare or args.review_packet):
        parser.error('--compare and --review-packet need a simulator run')
    if not args.analysis_only:
        missing = missing_tools(args.verilator, args.cxx or args.make)
        if missing:
            report = dict(status="BLOCKED", passed=False, missingTools=missing, results=[],
                          message="Install the required simulator/build tools or provide their executable paths.")
            payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            if args.report:
                args.report.parent.mkdir(parents=True, exist_ok=True)
                args.report.write_text(payload, encoding="utf8")
            print(payload, end="")
            return 2
    if args.analysis_only:
        report = dict(tool=None, results=[], passed=True)
    else:
        control_cases = (list(SVA_CONTROLS) if 'all' in args.sva_control_case else args.sva_control_case)
        report = run(args.verilator, args.make, args.make_arg, args.sva, args.mutations, args.mutation,
                     args.sva_control, args.sva_coverage, control_cases, args.cxx, args.cxx_arg, args.verilator_root)
        report['invocation'] = [sys.executable, *sys.argv]
    if args.analysis or args.analysis_only:
        report['analysis'] = run_analysis()
        report['platform'] = report['analysis']['platform']
        report['passed'] = report['passed'] and report['analysis']['passed']
    ok = report['passed']
    if args.compare:
        recorded = json.loads(args.compare.read_text(encoding='utf8'))
        differences = compare(report, recorded)
        report['reproduction'] = dict(recordedTool=recorded.get('tool'), reproduced=not differences,
            oracleDigestMatch=digest_match(recorded.get('oracleSha256', ''), ORACLE),
            rtlDigestMatch=digest_match(recorded.get('rtlSha256', ''), RTL), differences=differences)
        ok = ok and not differences
    if args.log_dir:
        write_split_logs(report, args.log_dir)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    for path, text in ((args.report, payload + '\n'),
                       (args.review_packet, json.dumps(review_packet(report), ensure_ascii=False, indent=2) + '\n'
                        if args.review_packet else None)):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf8')
    print(payload)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
