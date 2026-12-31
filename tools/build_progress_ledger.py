"""要求・実装・検証の進捗台帳を既存readiness台帳から自動集計する (DIR-07).

入力: docs/readiness-trace-matrix.json (要求/受入/DEV/REMの対応), management/requirements/evidence-links.json (手動の実装・試験・Issue/PR記録)
出力: management/{requirements,milestones,progress,backlog,audits}/ 配下の生成物
状態は証跡から機械的に導く。証跡が無ければ「未着手」。手入力のstatus値は受け付けない。
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath, PureWindowsPath

STATES = ['未着手', '部分', '実装', '試験合格', '受入完了']
KNOWN_SCOPES = {'MVP', 'MVP_PARTIAL', 'LATER'}
KINDS = [('requirements', '要求'), ('acceptance', '受入'), ('devTasks', 'DEV'), ('remaining', 'REM')]
MATRIX = 'docs/readiness-trace-matrix.json'
LINKS = 'management/requirements/evidence-links.json'
SPEC_MOVES = 'inventory/dir02-spec-moves.json'
SCENARIOS = 'tests/contracts/workbench-scenarios.json'
OUTPUTS = {
    'management/requirements/requirements-ledger.json': 'ledger',
    'management/milestones/milestones.json': 'milestones',
    'management/progress/progress-summary.json': 'summary',
    'management/progress/progress-summary.md': 'markdown',
    'management/backlog/backlog.json': 'backlog',
    'management/audits/ledger-audit.json': 'audit',
}


def load(root, rel):
    return json.loads((root / rel).read_text(encoding='utf8'))


def evidence_path_map(root):
    """Resolve recorded legacy paths through the available relocation ledgers."""
    paths = {}
    for ledger, key, prefix in (
        ('inventory/dir02-spec-moves.json', 'entries', ''),
        ('inventory/dir03-package-moves.json', 'moves', ''),
        ('inventory/dir06-test-moves.json', 'entries', 'tests/'),
        ('inventory/dir06-followup-moves.json', 'entries', 'tests/'),
        ('inventory/dir06-batch-moves.json', 'entries', 'tests/'),
        ('contracts/LEDGER.json', 'entries', ''),
    ):
        if (root / ledger).is_file():
            for row in load(root, ledger).get(key, []):
                old = row.get('legacy_path') if ledger == 'contracts/LEDGER.json' else row.get('old_path')
                new = row.get('path') if ledger == 'contracts/LEDGER.json' else row.get('new_path')
                if old and new:
                    paths[prefix + old] = prefix + new
    resolved = {}
    for old in paths:
        current, seen = old, set()
        while current in paths and paths[current] != current and current not in resolved:
            if current in seen:
                raise ValueError('cyclic evidence relocation: ' + old)
            seen.add(current)
            current = paths[current]
        destination = resolved.get(current, current)
        for visited in seen:
            resolved[visited] = destination
        resolved[old] = destination
    return resolved


def evidence_file(root, name):
    """Only files inside the checkout can support an implementation or test claim."""
    if not isinstance(name, str) or not name or "\\" in name or ":" in name:
        return False
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or PureWindowsPath(name).is_absolute():
        return False
    resolved = (root / name).resolve()
    return resolved.is_relative_to(root.resolve()) and resolved.is_file()


def item_state(entry, root, problems, paths=None):
    """証跡から状態を導く。根拠不足の昇格は問題として記録し、降格した状態を返す。"""
    if not entry:
        return '未着手'
    iid = entry['_id']
    impl = entry.get('implementation') or {}
    paths = paths or {}
    files = [paths.get(f, f) for f in (impl.get('files') or [])]
    for f in files:
        if not evidence_file(root, f):
            problems.append({'id': iid, 'problem': 'implementation file missing', 'path': f})
    if not files:
        return '部分' if any(evidence_file(root, t.get('path', '')) for t in entry.get('tests', [])) else '未着手'
    if any(not evidence_file(root, f) for f in files):
        return '未着手'
    state = '実装' if impl.get('completeness') == 'complete' else '部分'
    tests = entry.get('tests') or []
    ok = bool(tests)
    for t in tests:
        test_path = paths.get(t.get('path', ''), t.get('path', ''))
        if not evidence_file(root, test_path):
            problems.append({'id': iid, 'problem': 'test file missing', 'path': t.get('path')})
            ok = False
        if t.get('result') != 'pass' or not t.get('command'):
            ok = False
    if state == '実装' and ok:
        state = '試験合格'
    acc = entry.get('acceptance')
    if acc:
        valid = (state == '試験合格' and impl.get('author') and acc.get('reviewer') and acc.get('reviewer') != impl.get('author')
                 and acc.get('decision') == 'approved')
        if valid:
            state = '受入完了'
        else:
            problems.append({'id': iid, 'problem': 'acceptance record rejected: needs passing tests and independent reviewer'})
    return state


def build(root):
    matrix = load(root, MATRIX)
    links = load(root, LINKS) if (root / LINKS).is_file() else {'entries': []}
    paths = evidence_path_map(root)
    spec_moves = ({e['old_path']: e['new_path'] for e in load(root, SPEC_MOVES)['entries']}
                  if (root / SPEC_MOVES).is_file() else {})
    designs = defaultdict(list)
    if (root / SCENARIOS).is_file():
        for scenario in load(root, SCENARIOS)['scenarios']:
            for iid in sorted(set(scenario.get('covers', []))):
                designs[iid].append({'path': SCENARIOS, 'scenarioId': scenario['id'], 'state': 'design_only'})
    problems, findings = [], []
    entries = {}
    for e in links.get('entries', []):
        if e.get('id') in entries:
            findings.append({'kind': 'duplicate-link-entry', 'id': e.get('id')})
        entries[e.get('id')] = dict(e, _id=e.get('id'))

    seen, rows = {}, []
    for key, label in KINDS:
        for item in matrix[key]:
            iid = item['id']
            if iid in seen:
                findings.append({'kind': 'duplicate-id', 'id': iid, 'kinds': [seen[iid], label]})
                continue
            seen[iid] = label
            scope = item.get('scope')
            if key in ('requirements', 'acceptance'):
                cls = scope if scope in KNOWN_SCOPES else 'UNCLASSIFIED'
            else:
                cls = 'N/A'
            rows.append({
                'id': iid, 'kind': label, 'source': item['source'], 'scope': cls,
                'specificationPath': spec_moves.get(item['source']['path'], item['source']['path']),
                'designEvidence': designs.get(iid, []),
                'sourceScope': scope, 'stage': item.get('stage'),
                'state': item_state(entries.get(iid), root, problems, paths),
                'implementationFiles': [paths.get(p, p) for p in (entries.get(iid, {}).get('implementation') or {}).get('files', [])],
                'testEvidence': [dict(t, resolvedPath=paths.get(t.get('path', ''), t.get('path', '')))
                                 for t in entries.get(iid, {}).get('tests', [])],
                'refs': {r: sorted(item.get(r) or []) for r in ('acceptanceRefs', 'devRefs', 'remRefs')},
                'sourceStatus': item.get('sourceStatus'),
                'issues': (entries.get(iid) or {}).get('issues', []),
                'prs': (entries.get(iid) or {}).get('prs', []),
            })
    for iid in entries:
        if iid not in seen:
            findings.append({'kind': 'link-entry-for-unknown-id', 'id': iid})
    for r in rows:
        # Related records provide navigation only. Their evidence never promotes
        # this row's state or becomes a direct issue/PR assignment.
        related = sorted({ref for refs in r['refs'].values() for ref in refs if ref in entries and ref != r['id']})
        r['relatedEvidence'] = [{'id': ref, 'issues': entries[ref].get('issues', []),
                                 'prs': entries[ref].get('prs', [])} for ref in related]
        for ref_key in ('acceptanceRefs', 'devRefs', 'remRefs'):
            for ref in r['refs'][ref_key]:
                if ref not in seen:
                    findings.append({'kind': 'dangling-ref', 'id': r['id'], 'ref': ref})
        if r['sourceScope'] and r['scope'] == 'UNCLASSIFIED':
            findings.append({'kind': 'unclassified-scope', 'id': r['id'], 'sourceScope': r['sourceScope']})

    summary = {'matrixVersion': matrix['version'], 'matrixStatus': matrix['status'], 'states': STATES, 'kinds': {}}
    for key, label in KINDS:
        sub = [r for r in rows if r['kind'] == label]
        by_scope = defaultdict(Counter)
        for r in sub:
            by_scope[r['scope']][r['state']] += 1
        summary['kinds'][label] = {
            'denominator': len(sub),
            'byState': {s: sum(1 for r in sub if r['state'] == s) for s in STATES},
            'byScope': {sc: {'total': sum(c.values()), **{s: c.get(s, 0) for s in STATES}}
                        for sc, c in sorted(by_scope.items())},
            'unclassified': sorted(r['id'] for r in sub if r['scope'] == 'UNCLASSIFIED'),
        }
    for label, data in summary['kinds'].items():
        assert sum(data['byState'].values()) == data['denominator'], label
    summary['totalUniqueIds'] = len(seen)

    stages = defaultdict(list)
    for r in rows:
        if r['kind'] == 'REM':
            stages[r['stage']].append(r)
    milestones = {st: {'total': len(v), 'byState': {s: sum(1 for r in v if r['state'] == s) for s in STATES},
                       'ids': sorted(r['id'] for r in v)} for st, v in sorted(stages.items())}

    backlog = sorted((r for r in rows if r['kind'] == 'REM' and r['state'] != '受入完了'),
                     key=lambda r: (r['stage'] or '', r['id']))
    backlog = [{'id': r['id'], 'stage': r['stage'], 'state': r['state']} for r in backlog]

    summary['designCoverage'] = {'linkedIds': sum(bool(r['designEvidence']) for r in rows),
                                 'note': 'Scenario design references only; execution is tracked separately.'}
    audit = {'findings': findings, 'evidenceProblems': problems,
             'unmatchedDesignRefs': [{'id': iid, 'scenarios': [d['scenarioId'] for d in refs]}
                                     for iid, refs in sorted(designs.items()) if iid not in seen],
             'note': '証跡の無い項目は未着手。試験合格は成功した実行コマンド付き試験記録、受入完了は実装者と別のレビュー承認が必要。'}
    ledger = {'source': MATRIX, 'links': LINKS, 'rows': rows}
    return {'ledger': ledger, 'milestones': milestones, 'summary': summary, 'backlog': backlog,
            'audit': audit}, problems, findings


def render_md(summary, audit):
    lines = ['# 進捗台帳サマリ (自動生成)', '',
             f"基準台帳: {summary['matrixVersion']} / {summary['matrixStatus']}。一意ID総数 {summary['totalUniqueIds']}。",
             '手編集禁止。`python tools/build_progress_ledger.py` で再生成する。', '',
             '|種別|分母|' + '|'.join(STATES) + '|未分類|', '|---|---:|' + '---:|' * (len(STATES) + 1)]
    for label, d in summary['kinds'].items():
        lines.append(f"|{label}|{d['denominator']}|" + '|'.join(str(d['byState'][s]) for s in STATES)
                     + f"|{len(d['unclassified'])}|")
    lines += ['', f"シナリオ設計参照 {summary['designCoverage']['linkedIds']} ID。実行結果は別管理。",
              f"監査所見 {len(audit['findings'])} 件、証跡問題 {len(audit['evidenceProblems'])} 件。", '']
    return '\n'.join(lines)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default='.')
    ap.add_argument('--check', action='store_true', help='生成物が最新か検査し、書込まない')
    args = ap.parse_args(argv)
    root = Path(args.root)
    out, problems, findings = build(root)
    out['markdown'] = render_md(out['summary'], out['audit'])
    stale = []
    for rel, key in OUTPUTS.items():
        text = out[key] if key == 'markdown' else dump(out[key])
        path = root / rel
        if args.check:
            if not path.is_file() or path.read_bytes().decode('utf8').replace('\r\n', '\n') != text:
                stale.append(rel)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf8', newline='\n')
    if stale:
        print('stale:', *stale)
    bad = [f for f in findings if f['kind'] != 'unclassified-scope']
    if bad or problems:
        print(json.dumps({'findings': bad, 'problems': problems}, ensure_ascii=False, indent=2))
    return 1 if (stale or bad or problems) else 0


if __name__ == '__main__':
    sys.exit(main())
