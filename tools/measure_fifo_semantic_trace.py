"""Measure current RTL candidate search against the pinned STR-13 span fixture.

This produces candidate-only evidence. It never approves a trace or a requirement.
"""
import argparse
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
import sael  # initializes checkout compatibility imports
from check_semantic_fixture import validate
import semantic_trace_pipeline as pipeline
import source_index
import sv_adapter
from rtl_candidate_search import RtlCandidateIndex

FIXTURE = ROOT / 'tests/contracts/sync-fifo-semantic-trace-vectors.json'
RTL = 'examples/sync_fifo/rtl/sync_fifo.sv'


def query(case, role, symbol, mode='write'):
    return dict(caseId=case, role=role, symbols=[symbol], mode=mode)


# Manually selected queries. Expected spans are read only by the evaluator.
QUERIES = (query('F01', 'acceptance', 'wr_accept'), query('F02', 'acceptance', 'rd_accept'),
           query('F03', 'condition', 'empty'), query('F03', 'acceptance', 'rd_accept'),
           query('F03', 'state_update', 'rd_ptr'), query('F04', 'acceptance', 'wr_accept'),
           query('F04', 'storage', 'mem'), query('F05', 'state_update', 'occupancy'),
           query('F06', 'datapath', 'next_ptr'), query('F06', 'state_update', 'wr_ptr'),
           query('F06', 'state_update', 'rd_ptr'), query('F07', 'output', 'rd_valid'),
           query('F07', 'condition', 'rd_accept', 'control'))


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, stderr=subprocess.PIPE)


def measure():
    fixture = json.loads(FIXTURE.read_text(encoding='utf8'))
    inputs = [Path(__file__).resolve(), FIXTURE, *(ROOT / f['path'] for f in fixture['files']),
              *(ROOT / path for path in ('src/sael/traceability/semantic_trace_pipeline.py',
                                        'src/sael/traceability/semantic_trace_metrics.py',
                                        'src/sael/analysis/semantic_fixture_eval.py',
                                        'src/sael/analysis/rtl_candidate_search.py',
                                        'src/sael/parsers/sv_adapter.py', 'src/sael/source/source_index.py',
                                        'src/sael/traceability/check_semantic_fixture.py'))]

    def fingerprints():
        return {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in inputs}

    before = fingerprints()
    head = git('rev-parse', 'HEAD').decode().strip()
    validation = validate(ROOT, fixture)
    blob = next(f['blobSha'] for f in fixture['files'] if f['path'] == RTL)
    data = git('cat-file', 'blob', blob)
    # The pinned Git blob defines byte offsets, independently of CRLF checkout.
    with tempfile.TemporaryDirectory(prefix='fifo-semantic-trace-') as folder:
        path = Path(folder) / 'sync_fifo.sv'
        path.write_bytes(data)
        parsed = sv_adapter.parse_module(source_index.open_source(path), 'sync_fifo')
        index = RtlCandidateIndex(parsed, 'ART-RTL', blob, fixture['profile'])
        runs = pipeline.run_searches(QUERIES, lambda symbols, mode: index.search(
            symbols, mode, snapshot_id=blob, profile_id=fixture['profile'], scope='sync_fifo'), path=RTL)
    traces = pipeline.build_traces(runs, {RTL: data})
    result = pipeline.measure(fixture, runs, traces)
    if before != fingerprints() or head != git('rev-parse', 'HEAD').decode().strip():
        raise ValueError('Measurement inputs changed during the run')
    return dict(kind='fifo-semantic-candidate-measurement', gitHead=head, inputSha256=before,
                python=platform.python_version(), platform=platform.platform(), pyslang=version('pyslang'),
                fixtureSha256=sha256(FIXTURE.read_bytes()).hexdigest(), rtlBlob=blob,
                rtlBlobSha256=sha256(data).hexdigest(), rtlCheckoutSha256=sha256((ROOT / RTL).read_bytes()).hexdigest(),
                fixtureValidation=validation, queries=list(QUERIES), runs=runs, measurement=result,
                limitations=['Pinned Git blob offsets; checkout line endings may differ.',
                             'Manual queries and candidate gold require independent review.',
                             'No functional simulation or trace approval was performed.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    report = measure()
    payload = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload, encoding='utf8')
    else:
        print(payload, end='')


if __name__ == '__main__':
    main()
