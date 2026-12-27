"""#182: explicit SDC clock relations through the registered-artifact CLI."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from project_init import record


class SdcClockDeclarationsCli(unittest.TestCase):
    def test_only_explicit_clock_groups_produce_relations(self):
        with TemporaryDirectory() as temporary:
            project = Path(temporary) / 'project'
            shutil.copytree(ROOT / 'examples/sync_fifo', project)
            path = project / 'verif/domains.sdc'
            path.write_text('create_clock -name a -period 10 [get_ports a]\n'
                            'create_clock -name b -period 10 [get_ports b]\n'
                            'set_clock_groups -asynchronous -group [get_ports a] -group [get_clocks b]\n'
                            'set_clock_groups -asynchronous -group [get_clocks *] -group [get_clocks b]\n'
                            'set_clock_groups -asynchronous -group {a b} -group {b}\n'
                            'set_clock_groups -asynchronous -group [get_clocks a] -group [get_clocks b]\n', 'utf8')
            artifact = record('Artifact', 'ART-SDC-TEST', artifactKind='other', path='verif/domains.sdc',
                              profiles=['default'], contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
            (project / '.sael/artifacts/ART-SDC-TEST.json').write_text(json.dumps(artifact), 'utf8')
            process = subprocess.run([sys.executable, '-B', '-m', 'sael.core.sdc_inspect', '--project', str(project),
                                      '--artifact', 'ART-SDC-TEST', '--clock-declarations'], cwd=ROOT,
                                     text=True, capture_output=True, timeout=30, check=True)
            result = json.loads(process.stdout)
            self.assertEqual(set(result['clocks']), {'a', 'b'})
            self.assertEqual(result['clocks']['a']['anchorRef'], 'ART-SDC-TEST:1')
            self.assertEqual([(r['a'], r['b'], r['anchorRef']) for r in result['relations']],
                             [('a', 'b', 'ART-SDC-TEST:6')])


if __name__ == '__main__':
    unittest.main()
