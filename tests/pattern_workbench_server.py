"""Local, disposable Workbench fixture for inspecting pattern obligation coverage."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from task_router import ProviderSpec
from test_pattern_task import LocalPatternProvider


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8799)
    parser.add_argument('--test-source', action='store_true', help='Add a disposable verification source')
    parser.add_argument('--unicode-source', action='store_true', help='Add a disposable Unicode CRLF specification')
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'fifo',
                                  ignore=shutil.ignore_patterns('.sael-cache'))
        if args.test_source:
            source = b'module search_fixture;\n  initial $display("search_fixture_marker");\nendmodule\n'
            (project / 'verif/search_fixture.sv').write_bytes(source)
            record = json.loads((project / '.sael/artifacts/ART-SVA.json').read_text(encoding='utf8'))
            record.update(id='ART-SEARCH-TEST', title='verif/search_fixture.sv', artifactKind='test',
                          path='verif/search_fixture.sv', contentHash=hashlib.sha256(source).hexdigest())
            (project / '.sael/artifacts/ART-SEARCH-TEST.json').write_text(json.dumps(record), encoding='utf8')
        if args.unicode_source:
            source = '# 文字位置\r\n甲😀乙 target位置\r\n次行😀終\r\n'.encode('utf8')
            (project / 'specs/unicode-fixture.md').write_bytes(source)
            record = json.loads((project / '.sael/artifacts/ART-SPEC.json').read_text(encoding='utf8'))
            record.update(id='ART-UNICODE-SPEC', title='specs/unicode-fixture.md',
                          path='specs/unicode-fixture.md', contentHash=hashlib.sha256(source).hexdigest())
            (project / '.sael/artifacts/ART-UNICODE-SPEC.json').write_text(json.dumps(record), encoding='utf8')
        adapter = LocalPatternProvider()
        provider = ProviderSpec(adapter.provider_id, adapter.model_id, frozenset({'propose_pattern'}),
                                500_000, frozenset({'internal'}), is_local=True)
        with serve.ThreadingHTTPServer(('127.0.0.1', args.port), serve.Handler) as server:
            server.project, server.profile = project, None
            server.task_providers = (provider,)
            server.task_adapters = {provider.provider_id: adapter}
            server.external_send_enabled = False
            server.state = serve.State(server)
            server.state.refresh()
            print(f'http://127.0.0.1:{server.server_port}/', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
