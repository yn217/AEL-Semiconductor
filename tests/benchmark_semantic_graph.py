"""Focused SEC-020 synthetic page benchmark with an independent count oracle."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import semantic_graph as graph
import semantic_graph_workbench as workbench


def peak_rss():
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in ('peakWorkingSet', 'workingSet', 'peakPaged', 'paged',
                'peakNonPaged', 'nonPaged', 'pagefile', 'peakPagefile')]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL('psapi', use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise OSError(ctypes.get_last_error())
        return counters.peakWorkingSet
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == 'darwin' else 1024)


def run(pages):
    with tempfile.TemporaryDirectory() as root:
        directory = Path(root) / '.sael' / 'coverage'
        directory.mkdir(parents=True)
        db = sqlite3.connect(directory / 'identity.sqlite3')
        db.execute('CREATE TABLE occurrences(occurrence_id TEXT PRIMARY KEY,content_hash TEXT,text TEXT,locator TEXT)')
        db.executemany('INSERT INTO occurrences VALUES (?,?,?,?)',
            ((f'O{i}', f'H{i}', f'Page {i}: A and B update R', '{}') for i in range(pages)))
        db.commit()
        db.close()
        scope = dict(coverageScopeId='scope', snapshotId='snapshot', profileId='profile', generation=1,
            documents=[dict(sourceId='doc', revisionId='v1', sha256='fixture')],
            entries=[dict(occurrenceId=f'O{i}', processingRole='PRIMARY') for i in range(pages)])
        unknown = {k: 'fixture unspecified' for k in graph.UNKNOWN_FIELDS}
        nodes, edges, evidence = [], [], []
        for i in range(pages):
            for prefix, kind in (('A', 'Event'), ('B', 'Event'), ('R', 'Resource')):
                nid = f'{prefix}{i}'
                nodes.append(dict(id=nid, name=nid, kind=kind, scopeId='scope', unknownReasons=unknown))
            evidence.append(dict(id=f'E{i}', occurrenceId=f'O{i}', start=0, quote=f'Page {i}: A and B update R'))
            for prefix in ('A', 'B'):
                edges.append(dict(edgeId=f'{prefix}{i}', fromNodeId=f'{prefix}{i}', toNodeId=f'R{i}', kind='UPDATES',
                    origin='EXPLICIT', evidenceRefs=[f'E{i}'], sourceOccurrenceRefs=[f'O{i}']))
        start = time.perf_counter()
        g = graph.build(nodes, edges)
        build_seconds = time.perf_counter() - start
        assert not g['errors']
        start = time.perf_counter()
        result = graph.run_patterns(g, graph.obligations(g, ['scope'], 'v1'),
                                    dict(maxFindings=pages * 3 + 1, maxSteps=pages * 1000 + 100))
        explore_seconds = time.perf_counter() - start
        counts = {p: sum(f['patternId'] == p for f in result['findings']) for p in ('PAT-001', 'PAT-006')}
        assert counts == {'PAT-001': pages, 'PAT-006': pages} and not result['truncated']
        call = lambda op, payload: workbench.action(root, scope, op, 'benchmark', 'synthetic fixture', payload)
        spec = dict(nodes=nodes, edges=edges, evidence=evidence)
        start = time.perf_counter()
        preview = call('graph-preview', spec)
        saved = call('graph-save', dict(graph=spec, previewDigest=preview['previewDigest']))
        store_seconds = time.perf_counter() - start
        start = time.perf_counter()
        review = dict(expectedDigest=saved['digest'], edgeId='A0', decision='CONFIRMED')
        token = call('graph-review-preview', review)['previewDigest']
        call('graph-review', dict(review, previewDigest=token))
        update_seconds = time.perf_counter() - start
        return dict(pages=pages, nodes=len(nodes), edges=len(edges), oracleCounts=counts,
            buildSeconds=round(build_seconds, 4), exploreSeconds=round(explore_seconds, 4),
            storeSeconds=round(store_seconds, 4), revisionUpdateSeconds=round(update_seconds, 4),
            peakRssBytes=peak_rss(), storageBytes=sum(p.stat().st_size for p in directory.iterdir()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pages', type=int, choices=(500, 1000, 2000), required=True)
    print(json.dumps(run(parser.parse_args().pages), ensure_ascii=False))
