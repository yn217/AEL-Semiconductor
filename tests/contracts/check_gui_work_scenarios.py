# Structural check of the GUI-002 scenario contract (design data only; no browser is run).
import json, sys, pathlib
p = pathlib.Path(__file__).with_name('gui-work-scenarios.json')
d = json.loads(p.read_text(encoding='utf-8'))
errs = []
ids = [s['id'] for s in d['scenarios']]
if ids != [f'SC-{i:02d}' for i in range(1, 21)]:
    errs.append('scenario ids must be SC-01..SC-20 in order')
need = ['name', 'start', 'steps', 'panes', 'roles', 'exceptions', 'end', 'acceptance', 'preserved']
for s in d['scenarios']:
    for k in need:
        if not s.get(k):
            errs.append(f"{s['id']}: missing {k}")
    if s['acceptance'] != 'SC-T' + s['id'][3:]:
        errs.append(f"{s['id']}: acceptance id mismatch")
    if 'AI:' not in s['roles'] or '人間:' not in s['roles']:
        errs.append(f"{s['id']}: roles must separate AI and human")
    if len(s['steps']) < 3:
        errs.append(f"{s['id']}: too few steps")
    if not s.get('requiresRealData'):
        errs.append(f"{s['id']}: requiresRealData must be true")
if len(d['common']) != 9:
    errs.append('common acceptance must have 9 items')
if d['status'] != 'test-design-not-executed':
    errs.append('status must stay test-design-not-executed')
for e in errs:
    print('FAIL', e)
if errs:
    sys.exit(1)
print(f"{len(ids)} scenarios structurally valid; browser E2E not executed.")
