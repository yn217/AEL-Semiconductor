"""#66 / PRD-015: change-impact execute also needs both external-send keys at execute time; nothing is sent otherwise."""
import dataclasses
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve
from task_router import ProviderSpec

REMOTE = ProviderSpec("REMOTE-MODEL", "Remote", frozenset({"review_change_impact"}), 600_000, frozenset({"internal"}), is_local=False)


class Spy:
    provider_id, model_id, is_local = "REMOTE-MODEL", "Remote", False

    def __init__(self):
        self.calls = 0

    def generate(self, *args, **kwargs):
        self.calls += 1
        raise AssertionError("source text must not reach a remote provider")


class ImpactGate(unittest.TestCase):
    def planned(self, tmp):
        project = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(tmp) / "fixture", ignore=shutil.ignore_patterns(".sael-cache"))
        baseline = model_loader.load(project)
        rtl = project / "rtl" / "sync_fifo.sv"
        rtl.write_text(rtl.read_text(encoding="utf8") + "\n// changed for impact review\n", encoding="utf8")
        current = model_loader.load(project, full=True)
        self.spy = Spy()
        server = SimpleNamespace(project=project, profile=None, task_providers=(REMOTE,),
                                 task_adapters={"REMOTE-MODEL": self.spy}, external_send_enabled=True)
        state = serve.State(server)
        state.versions = (current, baseline)
        plan = state.plan_change_impact({"snapshotId": current.snapshot_id, "externalAllowed": True})
        self.assertEqual((plan["status"], plan["assignments"][0]["providerId"]), ("queued", "REMOTE-MODEL"))
        return state, plan

    def test_execute_is_refused_when_the_server_key_or_the_task_key_is_gone(self):
        for revoke in ("server", "task"):
            with self.subTest(revoke=revoke), tempfile.TemporaryDirectory(dir=tempfile.gettempdir()) as tmp:
                state, plan = self.planned(tmp)
                if revoke == "server":
                    state.external_send_enabled = False
                else:
                    with state.task_lock:
                        model, task, stored, contexts = state.task_plans[plan["taskId"]]
                        state.task_plans[plan["taskId"]] = (model, dataclasses.replace(task, external_allowed=False), stored, contexts)
                jobs_before = set(state.task_jobs)
                with self.assertRaises(PermissionError):
                    state.execute_change_impact({"taskId": plan["taskId"], "snapshotId": plan["snapshotId"]})
                self.assertEqual((self.spy.calls, set(state.task_jobs)), (0, jobs_before))
                self.assertIn(plan["taskId"], state.task_plans)


if __name__ == "__main__":
    unittest.main()
