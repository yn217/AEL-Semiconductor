"""SEC-021 synthetic page benchmark. API page time measures the backend and JSON encoding."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import combination_workbench as workbench
from benchmark_semantic_graph import peak_rss


def run(pages):
    with tempfile.TemporaryDirectory() as root:
        directory = Path(root) / '.sael' / 'coverage'
        directory.mkdir(parents=True)
        db = sqlite3.connect(directory / 'identity.sqlite3')
        db.execute('CREATE TABLE occurrences(occurrence_id TEXT PRIMARY KEY,content_hash TEXT,text TEXT,locator TEXT,'
                   'document_id TEXT,revision_id TEXT)')
        db.executemany('INSERT INTO occurrences VALUES (?,?,?,?,?,?)',
            ((f'O{i}', f'H{i}', f'Page {i}: reset inhibits output', '{}', 'doc', 'v1') for i in range(pages)))
        db.commit()
        db.close()
        scope = dict(coverageScopeId='s', snapshotId='snap', profileId='p', generation=1,
            documents=[dict(sourceId='doc', revisionId='v1', sha256='fixture')],
            entries=[dict(occurrenceId=f'O{i}', processingRole='PRIMARY') for i in range(pages)])
        spec = dict(evidence=[dict(id=f'E{i}', occurrenceId=f'O{i}', start=0, quote=f'Page {i}: reset inhibits output')
                              for i in range(pages)],
            domains=[dict(id=n, type='bool', evidenceRefs=['E0']) for n in ('reset', 'read', 'write', 'full')],
            targets=[f'T{i}' for i in range(pages)], constraints=[], requirements=[dict(id=f'R{i}',
                guard={'var': 'reset'}, effects={f'T{i}': 0}, origin='EXPLICIT', evidenceRefs=[f'E{i}'])
                for i in range(pages)])
        call = lambda op, actor, p: workbench.action(root, scope, op, actor, 'fixture', p)
        start = time.perf_counter()
        token = call('combination-preview', 'author', spec)['previewDigest']
        digest = call('combination-save', 'author', dict(spec=spec, previewDigest=token))['specDigest']
        token = call('combination-approve-preview', 'reviewer', dict(specDigest=digest))['previewDigest']
        call('combination-approve', 'reviewer', dict(specDigest=digest, previewDigest=token))
        store_time = time.perf_counter() - start
        start = time.perf_counter()
        result = call('combination-generate', 'reviewer', dict(specDigest=digest, size=16, limit=1))
        generate_time = time.perf_counter() - start
        assert result['status'] == 'COMPLETE_GENERATION' and result['total'] == '16'
        db = sqlite3.connect(directory / 'combinations.sqlite3')
        states = dict(db.execute('SELECT state,COUNT(*) FROM row_states GROUP BY state'))
        db.close()
        assert states == {'DEFINED': 8, 'UNDEFINED_CANDIDATE': 8}
        start = time.perf_counter()
        page = call('combination-page', 'reviewer', dict(specDigest=digest, state='UNDEFINED_CANDIDATE', limit=1))
        encoded = json.dumps(page)
        page_time = time.perf_counter() - start
        return dict(pages=pages, targets=pages, rows=16, outputObligations=16 * pages,
            oracleRowStates=states, approvalSeconds=round(store_time, 4), generationSeconds=round(generate_time, 4),
            backendPageSeconds=round(page_time, 4), pageBytes=len(encoded.encode()), peakRssBytes=peak_rss(),
            storageBytes=sum(p.stat().st_size for p in directory.iterdir()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pages', type=int, choices=(500, 1000, 2000), required=True)
    print(json.dumps(run(parser.parse_args().pages)))
