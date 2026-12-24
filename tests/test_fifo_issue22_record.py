"""Issue #22: checks the consolidated FIFO evidence record against the files it cites."""
import copy, hashlib, json, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / 'evidence/core/fifo-issue22-record.json'
MUTATION_COMMAND = 'python -B tests/run_fifo_decisions.py --mutations'


def sha(p):
    return hashlib.sha256((ROOT / p).read_bytes()).hexdigest()


def load_record():
    return json.loads(RECORD.read_text(encoding='utf-8'))


def problems(rec):
    out = []
    behaviour = rec['records']['behaviourMutations']
    mutations = json.loads((ROOT / behaviour['file']).read_text(encoding='utf-8'))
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


if __name__ == '__main__':
    unittest.main()
