"""Issue #22: checks the consolidated FIFO evidence record against the files it cites."""
import copy, hashlib, json, re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RECORD = ROOT / 'evidence/core/fifo-issue22-record.json'
MUTATION_COMMAND = 'python -B tests/run_fifo_decisions.py --mutations'


def sha(p):
    return hashlib.sha256((ROOT / p).read_bytes()).hexdigest()


def load_record():
    return json.loads(RECORD.read_text(encoding='utf-8'))


def matrix_problems(rec, mutations):
    out = []
    results = {r['mode']: r for r in mutations['results']}
    for row in rec['mutationMatrix']:
        if row['mode'] is None:
            source = (ROOT / 'tests/unit/test_fifo_analysis_mutations.py').read_text(encoding='utf-8')
            for name in row['analysisTests']:
                if 'def ' + name + '(' not in source:
                    out.append(row['id'] + ' analysis test is missing: ' + name)
            if not row.get('expectedFail'):
                out.append(row['id'] + ' analysis row has no expected result')
            if not (ROOT / row.get('resultFile', '')).is_file():
                out.append(row['id'] + ' analysis result file is missing')
            continue
        result = results.get(row['mode'])
        if result is None or result['exitCode'] != 1:
            out.append(row['id'] + ' has no failing reproduction run')
            continue
        lines = [o for o in result['observations'] if o.startswith('FAIL ')]
        if len(lines) != 1 or row['expectedFail'] not in lines[0]:
            out.append(row['id'] + ' expected FAIL is not in the log')
    if len(rec['mutationMatrix']) != 12:
        out.append('mutationMatrix must list MUT-01 to MUT-12')
    return out


def problems(rec, mutations=None):
    out = []
    behaviour = rec['records']['behaviourMutations']
    if mutations is None:
        mutations = json.loads((ROOT / behaviour['file']).read_text(encoding='utf-8'))
    if not re.fullmatch(r'[0-9a-f]{40}', behaviour['sourceRunCommit']):
        out.append('sourceRunCommit is not a full commit hash')
    out.extend(matrix_problems(rec, mutations))
    if behaviour['oracleSha256'] != mutations['oracleSha256']:
        out.append('oracleSha256 differs from mutation record')
    if behaviour['rtlSha256'] != mutations['rtlSha256']:
        out.append('rtlSha256 differs from mutation record')
    if behaviour['oracleSha256'] != sha('tests/contracts/fifo-decision-oracle.json'):
        out.append('oracleSha256 differs from current oracle file')
    if behaviour['rtlSha256'] != sha('examples/sync_fifo/rtl/sync_fifo.sv'):
        out.append('rtlSha256 differs from current RTL file')
    if 'UIA-05' not in rec['acceptanceIds'] or 'DT-AT-01' not in rec['acceptanceIds']:
        out.append('acceptance IDs UIA-05 / DT-AT-01 are missing')
    if not any(s.startswith(MUTATION_COMMAND) for s in rec['steps']):
        out.append('mutation reproduction command is missing from steps')
    if rec['records']['currentReproduction']['status'] != 'passed' and not rec['unmet']:
        out.append('reproduction is not passed but unmet is empty')
    out.extend(linux_problems(rec))
    return out


def linux_problems(rec):
    out = []
    linux = rec['records']['linuxReproduction']
    record = json.loads((ROOT / linux['file']).read_text(encoding='utf-8'))
    modes = [r['mode'] for r in record['results']]
    if modes != linux['modes']:
        out.append('linux reproduction modes differ from the cited file')
    if linux['modesIncludeMUT10'] != ('MUT-10' in modes):
        out.append('linux reproduction MUT-10 flag differs from the cited file')
    if not linux['modesIncludeMUT10'] and not any('MUT-10' in u for u in rec['unmet']):
        out.append('linux reproduction lacks MUT-10 but unmet does not say so')
    return out


class Issue22Record(unittest.TestCase):
    def test_record_matches_cited_files(self):
        self.assertEqual(problems(load_record()), [])

    def test_changed_hash_is_reported(self):
        rec = load_record()
        rec['records']['behaviourMutations']['rtlSha256'] = '0' * 64
        self.assertIn('rtlSha256 differs from mutation record', problems(rec))

    def test_missing_steps_are_reported(self):
        rec = copy.deepcopy(load_record())
        rec['steps'] = [s for s in rec['steps'] if not s.startswith(MUTATION_COMMAND)]
        self.assertIn('mutation reproduction command is missing from steps', problems(rec))

    def test_unrun_reproduction_must_list_unmet(self):
        rec = copy.deepcopy(load_record())
        rec['unmet'] = []
        self.assertIn('reproduction is not passed but unmet is empty', problems(rec))

    def test_unrecorded_source_commit_is_reported(self):
        rec = load_record()
        rec['records']['behaviourMutations']['sourceRunCommit'] = 'not-recorded'
        self.assertIn('sourceRunCommit is not a full commit hash', problems(rec))

    def test_missing_expected_fail_line_is_reported(self):
        rec = load_record()
        mutations = json.loads((ROOT / rec['records']['behaviourMutations']['file']).read_text(encoding='utf-8'))
        for result in mutations['results']:
            if result['mode'] == 'MUT-03':
                result['observations'] = [o for o in result['observations'] if not o.startswith('FAIL ')]
        self.assertTrue(any(p.startswith('MUT-03 ') for p in problems(rec, mutations)))

    def test_missing_analysis_test_is_reported(self):
        rec = load_record()
        for row in rec['mutationMatrix']:
            if row['id'] == 'MUT-10':
                row['analysisTests'] = ['test_mut10_renamed']
        self.assertIn('MUT-10 analysis test is missing: test_mut10_renamed', problems(rec))

    def test_analysis_row_without_expected_result_is_reported(self):
        rec = load_record()
        for row in rec['mutationMatrix']:
            if row['id'] == 'MUT-09':
                row['expectedFail'] = None
        self.assertIn('MUT-09 analysis row has no expected result', problems(rec))

    def test_linux_modes_mismatch_is_reported(self):
        rec = copy.deepcopy(load_record())
        rec['records']['linuxReproduction']['modes'] = rec['records']['linuxReproduction']['modes'][:-1]
        self.assertIn('linux reproduction modes differ from the cited file', problems(rec))


if __name__ == '__main__':
    unittest.main()
