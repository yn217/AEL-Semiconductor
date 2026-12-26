"""SEC-022 synthetic source-page benchmark; browser rendering is measured separately."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sequence_workbench as workbench
from benchmark_semantic_graph import peak_rss


def run(pages):
    with tempfile.TemporaryDirectory() as root:
        directory = Path(root) / '.sael' / 'coverage'
        directory.mkdir(parents=True)
        db = sqlite3.connect(directory / 'identity.sqlite3')
        db.execute('CREATE TABLE occurrences(occurrence_id TEXT PRIMARY KEY,content_hash TEXT,text TEXT,locator TEXT,'
                   'document_id TEXT,revision_id TEXT)')
        db.executemany('INSERT INTO occurrences VALUES (?,?,?,?,?,?)',
            ((f'O{i}', f'H{i}', f'Page {i}: event output is zero', '{}', 'doc', 'v1') for i in range(pages)))
        db.commit()
        db.close()
        scope = dict(coverageScopeId='s', snapshotId='snap', profileId='p', generation=1,
            documents=[dict(sourceId='doc', revisionId='v1', sha256='fixture')],
            entries=[dict(occurrenceId=f'O{i}', processingRole='PRIMARY') for i in range(pages)])
        kinds = [f'K{i}' for i in range(8)]
        obs = [dict(id=f'V{i}', atKind=kinds[i % 8], target=f'T{i}', evidenceRefs=['E0']) for i in range(64)]
        spec = dict(evidence=[dict(id=f'E{i}', occurrenceId=f'O{i}', start=0, quote=f'Page {i}: event output is zero')
                              for i in range(pages)], events=[dict(id=k, clockDomain='clk', evidenceRefs=['E0']) for k in kinds],
            observations=obs, rules=[dict(id=f'R{i}', observationId=f'V{i % 64}', origin='EXPLICIT', value=0,
                                        evidenceRefs=[f'E{i}']) for i in range(pages)],
            policy=dict(mode='BOUNDED_EXHAUSTIVE', slots=[kinds[i:i + 2] for i in range(0, 8, 2)],
                        length=3, evidenceRefs=['E0']))
        call = lambda op, actor, p: workbench.action(root, scope, op, actor, 'fixture', p)
        start = time.perf_counter()
        token = call('sequence-preview', 'author', spec)['previewDigest']
        digest = call('sequence-save', 'author', dict(spec=spec, previewDigest=token))['specDigest']
        token = call('sequence-approve-preview', 'reviewer', dict(specDigest=digest))['previewDigest']
        call('sequence-approve', 'reviewer', dict(specDigest=digest, previewDigest=token))
        approval = time.perf_counter() - start
        start = time.perf_counter()
        first = call('sequence-generate', 'reviewer', dict(specDigest=digest, size=32))
        generate = time.perf_counter() - start
        start = time.perf_counter()
        final = call('sequence-generate', 'reviewer', dict(specDigest=digest, size=32))
        resume = time.perf_counter() - start
        assert first['cursor'] == '32' and final['cursor'] == '64' and final['total'] == '64'
        assert final['observationCounts'] == {'DEFINED': str(64 * 3 * 2 * 8)}
        start = time.perf_counter()
        detail = call('sequence-detail', 'reviewer', dict(specDigest=digest, index='0'))
        encoded = json.dumps(detail)
        page = time.perf_counter() - start
        return dict(pages=pages, sequences=64, observations=64 * 3 * 2 * 8, approvalSeconds=round(approval, 4),
            generationSeconds=round(generate, 4), resumeSeconds=round(resume, 4), backendDetailSeconds=round(page, 4),
            detailBytes=len(encoded.encode()), peakRssBytes=peak_rss(), storageBytes=sum(p.stat().st_size for p in directory.iterdir()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pages', type=int, choices=(500, 1000, 2000), required=True)
    print(json.dumps(run(parser.parse_args().pages)))
