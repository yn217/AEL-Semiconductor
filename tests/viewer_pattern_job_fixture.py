"""Manual real-browser fixture for pattern-job cancel / restart / resume in the AI dialog (#184).

No Playwright is needed. Steps (verified in the in-app browser, see the PR):
  1. python tests/viewer_pattern_job_fixture.py <repo> <workdir> <port> hold     # provider blocks on synthetic batches
  2. open http://127.0.0.1:<port>/#project=DEMO-FIFO&profile=default&req=REQ-FIFO-001, AI候補 -> 検証パタン候補 ->
     plan -> 明示確認して実行; wait for "1/3 batches" (2 batches are held)
  3. kill the server process by PID, then start it again with mode "resume" (same <workdir>, same port)
  4. reload the page, open AI候補: the dialog shows "前回のcheckpointを復元しました（1/3 割当完了）" and the
     button "再起動後に残りの割当を再開"; click it -> only the unfinished batches run -> "処理完了: 候補 3 件"
Write the data under <workdir> on the F: drive; never under a C: temp folder.
"""
import json, shutil, sys, time
from pathlib import Path
from types import SimpleNamespace
from http.server import ThreadingHTTPServer
ROOT = Path(sys.argv[1]); sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
work = Path(sys.argv[2]); port = int(sys.argv[3]); hold = sys.argv[4] == 'hold'
def main():
    import serve, model_loader
    from task_router import ProviderSpec
    from test_pattern_task import LocalPatternProvider, approved_offline_policy
    project = work / 'project'
    if not project.exists():
        shutil.copytree(ROOT / 'examples/sync_fifo', project, ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        d = project / '.sael/obligations'
        tpl = json.loads((d / 'OB-001-01-01.json').read_text(encoding='utf8'))
        for i in range(120):
            item = dict(tpl, id=f'OB-SYN-{i:03}', condition=f'Synthetic recovery case {i}')
            (d / (item['id'] + '.json')).write_text(json.dumps(item, ensure_ascii=False), encoding='utf8')
    release = work / 'release.flag'
    class P(LocalPatternProvider):
        def generate(self, task, assignment):
            ctx = json.loads(assignment.contexts[0][1]); first = ctx['requirements'][0]['obligations'][0]['obligationId']
            if hold and first.startswith('OB-SYN-'):
                while not release.exists(): time.sleep(.2)
            return super().generate(task, assignment)
    class H(serve.Handler):
        def log_message(self, *a): pass
    p = P()
    srv = ThreadingHTTPServer(('127.0.0.1', port), H)
    srv.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=port, task_cache=work / 'jobs.sqlite',
        task_providers=(ProviderSpec('MODEL-B', p.model_id, frozenset({'propose_pattern'}), 500_000, frozenset({'internal'}), is_local=True),),
        task_adapters={'MODEL-B': p}, external_send_enabled=False, ai_work_policy=approved_offline_policy()))
    srv.project = srv.state.project
    srv.state.publish(model_loader.load(project))
    print('READY', port, flush=True)
    srv.serve_forever()


if __name__=='__main__':
    main()
