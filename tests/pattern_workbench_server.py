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
import browse
import model_loader
import reviews
from task_router import ProviderSpec
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from unit.test_pattern_task import LocalPatternProvider


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8799)
    parser.add_argument('--test-source', action='store_true', help='Add a disposable verification source')
    parser.add_argument('--unicode-source', action='store_true', help='Add a disposable Unicode CRLF specification')
    parser.add_argument('--approved-test-links', action='store_true',
                        help='Approve selected links in the disposable demo copy for UI testing')
    parser.add_argument('--defer-pattern-links', action='store_true',
                        help='Exercise the paged link path in this test server')
    args = parser.parse_args()
    if args.defer_pattern_links:
        browse.PATTERN_LINK_DEFER = 0
    with TemporaryDirectory() as tmp:
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'fifo',
                                  ignore=shutil.ignore_patterns('.sael-cache'))
        if args.approved_test_links:
            for target in ('TR-RTL-002', 'TR-ST-SB-FIFO-002-01'):
                model = model_loader.load(project)
                reviews.write(project, model, '/api/v1/reviews', dict(
                    profileId=model.profile, expectedSnapshotId=model.snapshot_id,
                    targetId=target, targetDigest=model.target_digest(target), decision='approved',
                    reason='Synthetic UI test fixture only'))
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
